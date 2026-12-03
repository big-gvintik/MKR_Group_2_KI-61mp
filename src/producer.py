"""Producer: «програє» тестові з'єднання CIC-IDS2017 як потік (Kafka або файли JSON).

Кожен запис – одне з'єднання (ознаки CICFlowMeter + ідентифікатори). Поле `event_time` (мс) – момент відправки,
за ним stream_app рахує затримку. Справжня мітка `label` передається лише для оцінки якості в демо, модель її не бачить.

Приклади (всередині контейнера mkr-spark, з кореня проєкту):
    python src/producer.py --mode kafka --rate 2000 --limit 120000
    python src/producer.py --mode files --out data/stream_in --chunk 5000 --interval 2 --limit 50000
"""
import argparse, json, os, sys, time
import pyarrow.parquet as pq

sys.path.insert(0, os.path.dirname(__file__))
from common import ROOT, KAFKA_BOOTSTRAP, KAFKA_TOPIC

SAMPLE = os.path.join(ROOT, "data", "parquet", "stream_sample")      # створює ноутбук 03 (≈ 241 тис. з'єднань)
DEMO_SAMPLE = os.path.join(ROOT, "demo", "stream_sample.parquet")   # кожне 8-ме з них (≈ 30 тис.), є в репозиторії


def load_rows(limit=None, path=SAMPLE):
    """Читає підготовлену вибірку (впорядковану за часом) як список dict."""
    if not os.path.exists(path):
        path = DEMO_SAMPLE  # швидке демо без повних даних
    table = pq.read_table(path)
    if limit:
        table = table.slice(0, limit)
    rows = table.to_pylist()
    for r in rows:
        r["ts"] = r["ts"].isoformat() if r.get("ts") is not None else None
    return rows


def ensure_topic(topic=KAFKA_TOPIC, partitions=4, bootstrap=KAFKA_BOOTSTRAP):
    """Створює топік заздалегідь: Spark не може підписатися на топік, якого ще немає."""
    from kafka.admin import KafkaAdminClient, NewTopic
    from kafka.errors import TopicAlreadyExistsError
    admin = KafkaAdminClient(bootstrap_servers=bootstrap)
    try:
        admin.create_topics([NewTopic(topic, num_partitions=partitions, replication_factor=1)])
    except TopicAlreadyExistsError:
        pass
    finally:
        admin.close()


def produce_kafka(rows, rate=2000, topic=KAFKA_TOPIC, bootstrap=KAFKA_BOOTSTRAP, stop=None, log=print):
    """Надсилає записи з заданою інтенсивністю (rows/s). rate=0 – максимально швидко (для навантажувального тесту)."""
    from kafka import KafkaProducer
    prod = KafkaProducer(bootstrap_servers=bootstrap, linger_ms=20, batch_size=256 * 1024,
                         value_serializer=lambda v: json.dumps(v).encode())
    t0, sent = time.time(), 0
    for r in rows:
        if stop is not None and stop.is_set():
            break
        r["event_time"] = int(time.time() * 1000)
        prod.send(topic, r)
        sent += 1
        if rate and sent % 200 == 0:
            ahead = sent / rate - (time.time() - t0)
            if ahead > 0:
                time.sleep(ahead)
        if sent % 50000 == 0:
            log(f"[producer] надіслано {sent:,} ({sent / (time.time() - t0):,.0f} rows/s)")
    prod.flush()
    log(f"[producer] готово: {sent:,} записів за {time.time() - t0:.1f} с")
    return sent


def produce_files(rows, out_dir, chunk=5000, interval=2.0, stop=None, log=print):
    """Без Kafka: кожні `interval` секунд кладе у каталог новий JSON-файл з `chunk` записами (атомарно, через rename)."""
    os.makedirs(out_dir, exist_ok=True)
    for i in range(0, len(rows), chunk):
        if stop is not None and stop.is_set():
            break
        now = int(time.time() * 1000)
        tmp = os.path.join(out_dir, f".part_{i // chunk:05d}.tmp")
        with open(tmp, "w") as f:
            for r in rows[i:i + chunk]:
                r["event_time"] = now
                f.write(json.dumps(r) + "\n")
        os.replace(tmp, os.path.join(out_dir, f"part_{i // chunk:05d}.json"))
        log(f"[producer] файл {i // chunk + 1}: {min(chunk, len(rows) - i)} записів")
        time.sleep(interval)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["kafka", "files"], default="kafka")
    ap.add_argument("--rate", type=int, default=2000, help="записів/с для kafka (0 – без обмеження)")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--out", default=os.path.join(ROOT, "data", "stream_in"))
    ap.add_argument("--chunk", type=int, default=5000)
    ap.add_argument("--interval", type=float, default=2.0)
    a = ap.parse_args()
    data = load_rows(a.limit)
    print(f"Завантажено {len(data):,} з'єднань для відтворення")
    if a.mode == "kafka":
        ensure_topic()
        produce_kafka(data, a.rate)
    else:
        produce_files(data, a.out, a.chunk, a.interval)
