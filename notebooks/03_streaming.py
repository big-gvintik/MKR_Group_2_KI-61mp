# %% [markdown]
# # МКР. Ноутбук 3. Потокова класифікація з'єднань
#
# Архітектура: **producer → Kafka (топік `flows`) → Spark Structured Streaming → PipelineModel (RF) → тривоги
# (Parquet) + агрегати у вікнах 10 с з watermark**. Код потоку – у `src/stream_app.py`, producer – у
# `src/producer.py`; тут вони запускаються разом для вимірювань.
#
# Потік має дві стадії: (1) `foreachBatch` – мікробатч розбирається з JSON, кешується, до нього застосовується
# модель, результати дописуються в Parquet (`scored/` – усі з'єднання, `alerts/` – тривоги); (2) окремий потоковий
# запит читає `scored/` і рахує з'єднання за класами у вікнах 10 с з watermark 20 с. Модель застосовується саме в
# `foreachBatch`, бо без кешування Spark повторно розбирає JSON для кожного звернення до ознак (див. п. 4).
#
# Структура ноутбука:
# 1. підготовка «майбутнього» потоку з test-частини (модель цих записів не бачила);
# 2. варіант без Kafka – файлове джерело (`readStream.json`);
# 3. Kafka в реальному часі: тривоги, затримка, вікна;
# 4. навантажувальний тест: пропускна здатність при local[1], local[2], local[4].

# %%
import os, sys, json, time, threading, shutil, subprocess
sys.path.insert(0, os.path.abspath(os.path.join(os.getcwd(), "..", "src")))
import numpy as np, pandas as pd
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from pyspark.sql import functions as F
from pyspark.ml import PipelineModel
from common import *
import producer, stream_app

spark = spark_session("MKR_03_stream", cores=4, memory="3g")
model = PipelineModel.load(MODEL_RF)
# Вихід потоку (Parquet + checkpoint) – у файловій системі контейнера: запис у змонтований каталог Windows повільний
OUT = os.environ.get("STREAM_OUT", "/home/jovyan/stream_out"); shutil.rmtree(OUT, ignore_errors=True)
R = {}
print("Spark", spark.version, "| модель:", [type(s).__name__ for s in model.stages])

# %% [markdown]
# ### 1. Вибірка для відтворення потоку
# Беремо test-записи з вівторка по п'ятницю (35 %) і впорядковуємо за часом – потік відтворює хронологію тижня
# «у прискореному темпі», тому атаки з'являються сплесками, як у реальній мережі.

# %%
sample = (spark.read.parquet(PARQUET_TEST).filter("day != 'Monday'").sample(fraction=0.35, seed=SEED)
          .select(*[c for c in ID_COLS if c != "timestamp"], "ts", *stream_app.FEATURES, "label").orderBy("ts"))
sample.coalesce(1).write.mode("overwrite").parquet(producer.SAMPLE)
mix = spark.read.parquet(producer.SAMPLE).groupBy("label").count().toPandas().set_index("label")["count"].reindex(CLASSES).fillna(0)
print(f"Записів у вибірці потоку: {int(mix.sum()):,}"); print(mix.astype(int).to_string())
R["stream_mix"] = {k: int(v) for k, v in mix.items()}
rows = producer.load_rows()

# %% [markdown]
# ### 2. Варіант без Kafka: файлове джерело
# Producer кожні 2 с кладе у каталог JSON-файл на 5 000 з'єднань; Spark бере по одному файлу за мікробатч
# (`maxFilesPerTrigger = 1`). Цей варіант працює будь-де (Colab, Windows без Kafka) – запасний план демо.

# %%
rng = np.random.default_rng(SEED)
file_rows = [rows[i] for i in sorted(rng.choice(len(rows), 40000, replace=False))]
in_dir = os.path.join(ROOT, "data", "stream_in"); shutil.rmtree(in_dir, ignore_errors=True); os.makedirs(in_dir)
log_files = []
q1, q2 = stream_app.start_queries(stream_app.read_files(spark, in_dir), model,
                                  os.path.join(OUT, "files"), os.path.join(OUT, "files", "_ckpt"), batch_log=log_files)
th = threading.Thread(target=producer.produce_files, args=(file_rows, in_dir, 5000, 2.0), kwargs={"log": lambda *_: None})
th.start(); th.join(); time.sleep(6); q1.processAllAvailable(); q1.stop(); q2.stop()
fb = pd.DataFrame(log_files)
acc_files = fb.correct.sum() / fb.n.sum()
print(fb[["batch", "n", "alerts", "correct", "latency_ms"]].round(0).to_string(index=False))
print(f"Файлове джерело: {fb.n.sum():,} з'єднань у {len(fb)} мікробатчах, тривог {fb.alerts.sum():,}, "
      f"точність потоку {acc_files:.4f}")
R.update(files_n=int(fb.n.sum()), files_batches=len(fb), files_alerts=int(fb.alerts.sum()), files_acc=float(acc_files))

# %% [markdown]
# ### 3. Kafka в реальному часі
# Producer (окремий процес, як у реальній системі) надсилає з'єднання з інтенсивністю 3 000 з'єднань/с; кожне повідомлення має `event_time` – час
# відправки. Spark читає топік мікробатчами кожні 2 с. Затримка = момент обробки батча − event_time.
# Вікна по 10 с за event_time з **watermark 20 с**: watermark = максимальний уже побачений event_time − 20 с.
# Вікно, кінець якого старший за watermark, закривається, його стан видаляється, а записи, що запізнилися ще більше,
# відкидаються. Watermark просувається лише з новими подіями, тому останні вікна після зупинки producer лишаються
# відкритими; у режимі update у memory sink уже є їхні поточні (проміжні) значення.
# Затримка рахується для кожного мікробатчу як «час після запису результатів − середній event_time батчу»; медіана і
# p95 нижче – статистики цих середніх по мікробатчах, а не затримок окремих повідомлень. Час, за який CICFlowMeter
# накопичує пакети і формує з'єднання, сюди не входить – відлік іде від відправлення готового flow.

# %%
RATE = 3000
live_log = []
producer.ensure_topic("flows")  # Spark не може підписатися на топік, якого ще немає
kstream = stream_app.read_kafka(spark, starting="latest")
q1, q2 = stream_app.start_queries(kstream, model, os.path.join(OUT, "kafka"),
                                  os.path.join(OUT, "kafka", "_ckpt"), batch_log=live_log)
time.sleep(15)  # запити стартували й підписались на топік
t_start = time.time()
proc = subprocess.run([sys.executable, os.path.join(ROOT, "src", "producer.py"), "--mode", "kafka", "--rate", str(RATE)],
                      capture_output=True, text=True)
t_prod = time.time() - t_start
print(proc.stdout.strip().splitlines()[-1])
sent = len(rows)
deadline = time.time() + 120
while time.time() < deadline and sum(b["n"] for b in live_log) < sent:
    time.sleep(2)
time.sleep(25)  # даємо обом запитам обробити останні тригери
progress = [p for p in q1.recentProgress if p["numInputRows"] > 0]
q1.stop(); q2.stop()
lb = pd.DataFrame(live_log); lb["t_rel"] = lb.t - t_start
alerts = spark.read.parquet(os.path.join(OUT, "kafka", "alerts"))
acc_live = lb.correct.sum() / lb.n.sum()
print(f"Надіслано {sent:,} за {t_prod:.0f} с ({sent/t_prod:,.0f}/с); оброблено {lb.n.sum():,} у {len(lb)} мікробатчах")
print(f"Середня затримка мікробатчів: медіана {lb.latency_ms.median():.0f} мс, p95 {lb.latency_ms.quantile(0.95):.0f} мс; "
      f"точність класу в потоці {acc_live:.4f}; тривог {lb.alerts.sum():,}")
R.update(live_sent=sent, live_rate=sent / t_prod, live_batches=len(lb), live_processed=int(lb.n.sum()),
         lat_median=float(lb.latency_ms.median()), lat_p95=float(lb.latency_ms.quantile(0.95)), live_acc=float(acc_live),
         live_alerts=int(lb.alerts.sum()))

# %% [markdown]
# #### Тривоги та якість у потоці
# Матриця «справжній клас × виданий потоком клас» для всіх з'єднань, позначених як атака, а також приклад
# «консолі оператора» – найчастіші пари джерело → ціль серед тривог.

# %%
al = alerts.groupBy("label", "pred_label").count().toPandas().pivot(index="label", columns="pred_label", values="count").fillna(0).astype(int)
print("Тривоги (рядки – справжній клас, стовпці – клас, виданий моделлю):"); print(al.to_string())
top_alerts = (alerts.groupBy("pred_label", "src_ip", "dst_ip").agg(F.count("*").alias("тривог"),
              F.round(F.avg("p_attack"), 3).alias("сер_P_атаки")).orderBy(F.desc("тривог")).limit(10).toPandas())
print(top_alerts.to_string(index=False))
false_alarms = int(al.loc["BENIGN"].sum()) if "BENIGN" in al.index else 0
R.update(alert_matrix={i: r.to_dict() for i, r in al.iterrows()}, top_alerts=top_alerts.values.tolist(),
         false_alarms=false_alarms)

wc = spark.sql("SELECT * FROM window_counts").toPandas()
wc = wc.groupby(["window_start", "pred_label"])["count"].max().unstack(fill_value=0).sort_index()
wc.index = (wc.index - wc.index.min()).total_seconds()
print(f"Вікон по 10 с: {len(wc)}")
colors = dict(zip(CLASSES, ["#4c9a2a", "#d1495b", "#8e44ad", "#edae49", "#00798c", "#30638e", "#a05195", "#7f7f7f"]))
fig, ax = plt.subplots(3, 1, figsize=(11, 9), sharex=False)
cols = [c for c in CLASSES if c in wc.columns and c != "BENIGN"]
ax[0].stackplot(wc.index, *[wc[c] for c in cols], labels=cols, colors=[colors[c] for c in cols], step="post")
ax[0].set_ylabel("тривог у вікні 10 с"); ax[0].legend(fontsize=8, ncol=len(cols)); ax[0].set_xlabel("час потоку, с")
ax[0].set_title("Тривоги за типом атаки у вікнах 10 с (watermark 20 с)")
ax[1].plot([0, t_prod], [0, sent / 1000], "--", color="gray", label=f"надіслано producer'ом ({sent / t_prod:,.0f}/с)")
ax[1].step(np.r_[0, lb.t_rel], np.r_[0, lb.n.cumsum()] / 1000, where="post", color="#2f6db5", label="класифіковано Spark (кінець мікробатчу)")
ax[1].set_ylabel("тис. з'єднань (накопичено)"); ax[1].set_xlabel("час від старту producer, с"); ax[1].legend(fontsize=8)
ax[1].set_title("Надходження і обробка потоку")
ax[2].plot(lb.t_rel, lb.latency_ms / 1000, "o-", ms=3, color="#d1495b"); ax[2].set_ylabel("затримка, с")
ax[2].set_xlabel("час від старту producer, с"); ax[2].set_title("Середня затримка «надіслано → класифіковано» по мікробатчах")
for a in ax: a.grid(alpha=0.3)
plt.tight_layout(); plt.savefig(os.path.join(IMG, "03_stream_live.png"), dpi=150); plt.close()

# %% [markdown]
# ### 4. Навантажувальний тест: масштабування за кількістю ядер
# Попередньо завантажуємо в окремий топік усю вибірку, потім читаємо її з початку
# (`startingOffsets = earliest`, `maxOffsetsPerTrigger = 25 000`) з різною кількістю потоків виконання Spark.
# Метрика – кількість оброблених з'єднань / сумарний час мікробатчів з `query.recentProgress`.
# Додатково для 4 ядер вимірюємо «наївний» варіант – модель застосована прямо до потоку після `from_json`, без
# кешування мікробатчу.

# %%
BENCH_TOPIC = f"flows_bench_{int(time.time())}"
producer.ensure_topic(BENCH_TOPIC)
producer.produce_kafka(rows, rate=0, topic=BENCH_TOPIC, log=lambda *_: None)
bench = []
for cores, mode in [(1, "foreachBatch"), (2, "foreachBatch"), (4, "foreachBatch"), (8, "foreachBatch"), (4, "naive")]:
    spark.stop()
    spark = spark_session(f"MKR_bench_{cores}", cores=cores, memory="3g")
    m = PipelineModel.load(MODEL_RF)
    src = stream_app.read_kafka(spark, starting="earliest", max_offsets=25000, topic=BENCH_TOPIC)
    ck = os.path.join(OUT, f"bench{cores}_{mode}")
    if mode == "naive":
        q = (stream_app.score(src, m).writeStream.format("noop").option("checkpointLocation", ck)
             .trigger(processingTime="0 seconds").start())
    else:
        q = stream_app.bench_query(src, m, ck)
    q.processAllAvailable(); prog = [p for p in q.recentProgress if p["numInputRows"] > 0]; q.stop()
    rows_total = sum(p["numInputRows"] for p in prog)
    dur = sum(p["durationMs"]["triggerExecution"] for p in prog) / 1000
    prs = [p["processedRowsPerSecond"] for p in prog[1:]] or [prog[0]["processedRowsPerSecond"]]
    bench.append(dict(cores=cores, mode=mode, rows=rows_total, batches=len(prog), seconds=dur, rows_per_s=rows_total / dur,
                      median_batch_rps=float(np.median(prs))))
    print(bench[-1])
allb = pd.DataFrame(bench)
naive = allb[allb["mode"] == "naive"].iloc[0]
bd = allb[allb["mode"] == "foreachBatch"].reset_index(drop=True); bd["speedup"] = bd.rows_per_s / bd.rows_per_s.iloc[0]
print(bd.round(2).to_string(index=False))
print(f"Без кешування мікробатчу (4 ядра): {naive.rows_per_s:,.0f} з'єднань/с – у "
      f"{bd.loc[bd.cores == 4, 'rows_per_s'].iloc[0] / naive.rows_per_s:.1f} раза повільніше")
R["bench"] = bd.round(3).to_dict("records"); R["bench_naive"] = float(naive.rows_per_s)
fig, ax = plt.subplots(1, 2, figsize=(10, 3.6))
labels = [f"local[{c}]" for c in bd.cores] + ["local[4], без кешу"]
vals = list(bd.rows_per_s / 1000) + [naive.rows_per_s / 1000]
ax[0].bar(labels, vals, color=["#2f6db5"] * len(bd) + ["#9aa5b1"])
for i, v in enumerate(vals): ax[0].text(i, v, f"{v:.1f}k", ha="center", va="bottom")
ax[0].set_ylabel("тис. з'єднань/с"); ax[0].set_title("Пропускна здатність потоку (Kafka → RF)")
ax[1].plot(bd.cores, bd.speedup, "o-", label="фактичне"); ax[1].plot(bd.cores, bd.cores, "--", color="gray", label="ідеальне")
ax[1].set_xlabel("кількість ядер"); ax[1].set_ylabel("прискорення"); ax[1].set_xticks(bd.cores); ax[1].legend()
ax[1].set_title("Масштабування"); plt.tight_layout(); plt.savefig(os.path.join(IMG, "03_bench.png"), dpi=150); plt.close()
json.dump(R, open(os.path.join(RESULTS, "03_streaming.json"), "w"), indent=1, ensure_ascii=False, default=float)
print("Збережено results/03_streaming.json")
