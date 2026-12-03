"""Spark Structured Streaming: класифікація з'єднань «на льоту» збереженою PipelineModel (Random Forest).

Дві стадії:
  1) producer -> Kafka (топік flows) | каталог JSON -> readStream -> from_json -> foreachBatch:
       мікробатч кешується, до нього застосовується PipelineModel; усі класифіковані з'єднання -> Parquet `scored/`,
       тривоги (клас != BENIGN) -> Parquet `alerts/`, статистика мікробатчу -> журнал (затримка, кількість)
  2) readStream Parquet `scored/` -> watermark 20 с -> кількість з'єднань за класами у вікнах 10 с (memory sink)

Чому модель застосовується всередині foreachBatch: якщо застосувати PipelineModel прямо до потоку після from_json,
Spark обчислює розбір JSON повторно для кожного звернення до ознак (≈ 1,5 тис. з'єднань/с на 4 ядрах); після
кешування розібраного мікробатчу – ≈ 10 тис. з'єднань/с.

Запуск для демо (у контейнері mkr-spark, з кореня проєкту; в іншому терміналі – src/producer.py):
    python src/stream_app.py --source kafka --console
    python src/stream_app.py --source files --console
"""
import argparse, json, os, sys, time
sys.path.insert(0, os.path.dirname(__file__))
from common import (ROOT, MODEL_RF, RESULTS, CLASSES, KAFKA_BOOTSTRAP, KAFKA_TOPIC, spark_session)
from pyspark.sql import functions as F, types as T
from pyspark.ml import PipelineModel
from pyspark.ml.functions import vector_to_array

FEATURES = json.load(open(os.path.join(RESULTS, "features.json")))["features"]
SCORED_SCHEMA = T.StructType([T.StructField("event_ts", T.TimestampType()), T.StructField("pred_label", T.StringType()),
                              T.StructField("label", T.StringType()), T.StructField("p_attack", T.DoubleType())])


def flow_schema():
    """Схема JSON-повідомлення: ідентифікатори з'єднання, ознаки, справжня мітка (для оцінки) і час відправки."""
    fields = [T.StructField("flow_id", T.StringType()), T.StructField("src_ip", T.StringType()),
              T.StructField("src_port", T.IntegerType()), T.StructField("dst_ip", T.StringType()),
              T.StructField("dst_port", T.IntegerType()), T.StructField("protocol", T.IntegerType()),
              T.StructField("ts", T.StringType())]
    fields += [T.StructField(c, T.DoubleType()) for c in FEATURES]
    fields += [T.StructField("label", T.StringType()), T.StructField("event_time", T.LongType())]
    return T.StructType(fields)


def read_kafka(spark, starting="latest", max_offsets=None, bootstrap=KAFKA_BOOTSTRAP, topic=KAFKA_TOPIC):
    r = (spark.readStream.format("kafka").option("kafka.bootstrap.servers", bootstrap).option("subscribe", topic)
         .option("startingOffsets", starting).option("failOnDataLoss", "false"))
    if max_offsets:
        r = r.option("maxOffsetsPerTrigger", max_offsets)
    return r.load().select(F.from_json(F.col("value").cast("string"), flow_schema()).alias("j")).select("j.*")


def read_files(spark, path, max_files=1):
    return spark.readStream.schema(flow_schema()).option("maxFilesPerTrigger", max_files).json(path)


def score(df, model):
    """Застосовує PipelineModel до (статичного) DataFrame і додає читабельні поля: клас, ймовірність атаки, час події."""
    cls = F.array(*[F.lit(c) for c in CLASSES])
    return (model.transform(df)
            .withColumn("pred_label", F.element_at(cls, F.col("prediction").cast("int") + 1))
            .withColumn("p_attack", F.round(1 - vector_to_array("probability")[0], 4))
            .withColumn("event_ts", (F.col("event_time") / 1000).cast("timestamp"))
            .select("event_ts", "event_time", "src_ip", "dst_ip", "dst_port", "label", "pred_label", "p_attack"))


def start_queries(stream, model, out_dir, ckpt_dir, trigger="2 seconds", console=False, window="10 seconds",
                  watermark="20 seconds", batch_log=None):
    """Стадія 1 (foreachBatch: модель -> Parquet) і стадія 2 (вікна з watermark над Parquet)."""
    scored_dir, alerts_dir = os.path.join(out_dir, "scored"), os.path.join(out_dir, "alerts")
    os.makedirs(scored_dir, exist_ok=True)
    spark = stream.sparkSession

    def on_batch(df, batch_id):
        df = df.persist()
        sc = score(df, model).persist()
        st = sc.agg(F.count("*").alias("n"), F.sum((F.col("pred_label") != "BENIGN").cast("int")).alias("alerts"),
                    F.sum((F.col("pred_label") == F.col("label")).cast("int")).alias("correct"),
                    F.avg("event_time").alias("avg_event")).first()
        if not st.n:
            sc.unpersist(); df.unpersist(); return
        sc.select("event_ts", "pred_label", "label", "p_attack").write.mode("append").parquet(scored_dir)
        alerts = sc.filter("pred_label != 'BENIGN'")
        alerts.write.mode("append").parquet(alerts_dir)
        lat = time.time() * 1000 - st.avg_event
        if batch_log is not None:
            batch_log.append(dict(batch=batch_id, t=time.time(), n=st.n, alerts=st.alerts, correct=st.correct, latency_ms=lat))
        if console:
            print(f"[batch {batch_id}] з'єднань {st.n}, тривог {st.alerts}, затримка {lat:.0f} мс")
            (alerts.groupBy("pred_label", "src_ip", "dst_ip").agg(F.count("*").alias("n"), F.round(F.avg("p_attack"), 3).alias("p"))
             .orderBy(F.desc("n")).show(5, truncate=False))
        sc.unpersist(); df.unpersist()

    q1 = (stream.writeStream.foreachBatch(on_batch).trigger(processingTime=trigger)
          .option("checkpointLocation", os.path.join(ckpt_dir, "scoring")).queryName("scoring").start())
    agg = (spark.readStream.schema(SCORED_SCHEMA).parquet(scored_dir)
           .withWatermark("event_ts", watermark)
           .groupBy(F.window("event_ts", window).alias("w"), "pred_label").count()
           .select(F.col("w.start").alias("window_start"), "pred_label", "count"))
    q2 = (agg.writeStream.outputMode("update").format("memory").queryName("window_counts")
          .trigger(processingTime=trigger).option("checkpointLocation", os.path.join(ckpt_dir, "windows")).start())
    return q1, q2


def bench_query(stream, model, ckpt_dir):
    """Навантажувальний тест: та сама обробка мікробатчу (кеш + модель), вихід у noop."""
    def on_batch(df, batch_id):
        df = df.persist()
        score(df, model).write.format("noop").mode("overwrite").save()
        df.unpersist()
    return (stream.writeStream.foreachBatch(on_batch).trigger(processingTime="0 seconds")
            .option("checkpointLocation", ckpt_dir).start())


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", choices=["kafka", "files"], default="kafka")
    ap.add_argument("--path", default=os.path.join(ROOT, "data", "stream_in"))
    ap.add_argument("--cores", default="4")
    ap.add_argument("--console", action="store_true")
    ap.add_argument("--seconds", type=int, default=0, help="0 – працювати до Ctrl+C")
    a = ap.parse_args()
    spark = spark_session("MKR_stream_app", cores=a.cores, memory="3g")
    model = PipelineModel.load(MODEL_RF)
    if a.source == "kafka":
        from producer import ensure_topic
        ensure_topic()
        src = read_kafka(spark)
    else:
        src = read_files(spark, a.path)
    run = os.path.join(os.environ.get("STREAM_OUT", os.path.join(ROOT, "data", "stream_out")), time.strftime("%Y%m%d_%H%M%S"))
    q1, q2 = start_queries(src, model, run, os.path.join(run, "_ckpt"), console=a.console)
    print("Потік запущено. Вихід:", run)
    try:
        t0 = time.time()
        while not a.seconds or time.time() - t0 < a.seconds:
            time.sleep(10)
            p = q1.lastProgress
            if p:
                print(f"  input {p.get('inputRowsPerSecond', 0):.0f} rows/s, processed "
                      f"{p.get('processedRowsPerSecond', 0):.0f} rows/s")
    except KeyboardInterrupt:
        pass
    q1.stop(); q2.stop()
