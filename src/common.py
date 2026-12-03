"""Спільні налаштування МКР «Виявлення мережевих атак у потоці з'єднань» (CIC-IDS2017).

Використовується ноутбуками notebooks/0*.ipynb та скриптами src/producer.py, src/stream_app.py.
"""
import os
import re

SEED = 17
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
RAW_CSV = os.path.join(ROOT, "data", "raw", "csv")
PARQUET_FLOWS = os.path.join(ROOT, "data", "parquet", "flows")        # усі очищені з'єднання, partitionBy(day)
PARQUET_TRAIN = os.path.join(ROOT, "data", "parquet", "train")
PARQUET_TEST = os.path.join(ROOT, "data", "parquet", "test")          # 30 % – «майбутній» потік для демо
MODEL_RF = os.path.join(ROOT, "models", "ids_rf_pipeline")
MODEL_KMEANS = os.path.join(ROOT, "models", "kmeans_anomaly")
IMG = os.path.join(ROOT, "img")
RESULTS = os.path.join(ROOT, "results")
GRAPHFRAMES_JAR = os.path.join(ROOT, "src", "graphframes-0.8.4-spark3.5-s_2.12.jar")
KAFKA_BOOTSTRAP = os.environ.get("KAFKA_BOOTSTRAP", "localhost:9092")
KAFKA_TOPIC = "flows"

ID_COLS = ["flow_id", "src_ip", "src_port", "dst_ip", "dst_port", "protocol", "timestamp"]

# Укрупнення 15 міток CIC-IDS2017 до 8 класів (Infiltration і Heartbleed – одиниці записів -> Other)
LABEL_GROUPS = {
    "BENIGN": "BENIGN",
    "DoS Hulk": "DoS", "DoS GoldenEye": "DoS", "DoS slowloris": "DoS", "DoS Slowhttptest": "DoS",
    "DDoS": "DDoS",
    "PortScan": "PortScan",
    "FTP-Patator": "BruteForce", "SSH-Patator": "BruteForce",
    "Web Attack - Brute Force": "WebAttack", "Web Attack - XSS": "WebAttack", "Web Attack - Sql Injection": "WebAttack",
    "Bot": "Bot",
    "Infiltration": "Other", "Heartbleed": "Other",
}
CLASSES = ["BENIGN", "DoS", "DDoS", "PortScan", "BruteForce", "WebAttack", "Bot", "Other"]


def snake(name: str) -> str:
    """' Total Length of Fwd Packets' -> 'total_length_of_fwd_packets', 'Flow Bytes/s' -> 'flow_bytes_s'."""
    s = re.sub(r"[^0-9a-zA-Z]+", "_", name.strip()).strip("_").lower()
    return s


def spark_session(app, cores="*", memory="4g", extra=None):
    from pyspark.sql import SparkSession
    b = (SparkSession.builder.master(f"local[{cores}]").appName(app)
         .config("spark.driver.memory", memory)
         .config("spark.sql.shuffle.partitions", "16")
         .config("spark.sql.session.timeZone", "UTC")
         .config("spark.ui.showConsoleProgress", "false"))
    for k, v in (extra or {}).items():
        b = b.config(k, v)
    spark = b.getOrCreate()
    spark.sparkContext.setLogLevel("ERROR")
    return spark
