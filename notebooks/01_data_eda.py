# %% [markdown]
# # МКР. Виявлення мережевих атак у потоці з'єднань
# ## Ноутбук 1. Дані: завантаження, очищення, EDA, Parquet
#
# **Команда:** КІ-61мп, seed = 17. **Набір даних:** CIC-IDS2017 (Canadian Institute for Cybersecurity, UNB),
# версія *GeneratedLabelledFlows* (TrafficLabelling) – 8 CSV-файлів, 5 робочих днів (03–07.07.2017), кожен рядок –
# одне мережеве з'єднання (flow), описане CICFlowMeter 84 ознаками + мітка. На відміну від версії MachineLearningCSV,
# ця версія містить IP-адреси, порти та час, які потрібні для графового аналізу й емуляції потоку.
#
# Аспект великих даних: ≈ 2,8 млн записів / 1,2 ГБ CSV, Spark (колонкове зберігання Parquet з партиціюванням,
# далі – Structured Streaming).

# %%
import os, sys, time, json, glob
sys.path.insert(0, os.path.abspath(os.path.join(os.getcwd(), "..", "src")))
import pandas as pd, numpy as np
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from pyspark.sql import functions as F, types as T
from pyspark.sql.window import Window
from common import *

os.makedirs(IMG, exist_ok=True); os.makedirs(RESULTS, exist_ok=True)
spark = spark_session("MKR_01_data", memory="4g")
print("Spark", spark.version, "| cores:", spark.sparkContext.defaultParallelism, "| seed =", SEED)
R = {}  # результати для звіту

# %% [markdown]
# ### 1. Читання сирих CSV
# Особливості файлів: у заголовках є пробіли на початку, колонка `Fwd Header Length` повторюється двічі,
# мітки Web-атак містять символ «–» у кодуванні cp1252, у файлі четверга є ~288 тис. повністю порожніх рядків,
# у полях `Flow Bytes/s`, `Flow Packets/s` трапляються `Infinity` та `NaN`. Тому читаємо все як рядки (без inferSchema),
# перейменовуємо колонки у snake_case, а типи приводимо явно.

# %%
files = sorted(glob.glob(os.path.join(RAW_CSV, "*.csv")))
csv_bytes = sum(os.path.getsize(f) for f in files)
for f in files: print(f"{os.path.basename(f):60s} {os.path.getsize(f)/2**20:8.1f} МБ")
print(f"Разом: {len(files)} файлів, {csv_bytes/2**30:.2f} ГБ")

t0 = time.time()
raw = (spark.read.option("header", True).option("encoding", "windows-1252").csv(RAW_CSV)
       .withColumn("source_file", F.element_at(F.split(F.input_file_name(), "/"), -1)))
header = [c for c in raw.columns if c != "source_file"]
names, seen = [], set()
for c in header:
    n = snake(c)
    if n in seen: n += "_dup"
    seen.add(n); names.append(n)
names = [{"flow_id": "flow_id", "source_ip": "src_ip", "source_port": "src_port", "destination_ip": "dst_ip",
          "destination_port": "dst_port"}.get(n, n) for n in names]
raw = raw.toDF(*names, "source_file")
n_raw = raw.count(); t_csv = time.time() - t0
print(f"Сирих рядків: {n_raw:,}, колонок: {len(raw.columns)}; повний прохід CSV: {t_csv:.1f} с")
R.update(n_files=len(files), csv_gb=csv_bytes / 2**30, n_raw=n_raw, n_cols_raw=len(header), t_csv=t_csv)

# %% [markdown]
# ### 2. Очищення та типізація
# * видаляємо порожні рядки (немає мітки). Примітка: Spark сам перейменовує дві однакові колонки `Fwd Header Length`
#   на `fwd_header_length40` і `fwd_header_length61`, тож обидві копії (з однаковими значеннями) лишаються серед
#   ознак: 69 ознак = 68 унікальних + дубль; на дерева рішень це практично не впливає;
# * всі числові ознаки -> double; `Infinity`/`NaN` -> видаляємо такі рядки (їх < 0,1 %);
# * нормалізуємо мітки (`Web Attack – XSS` -> `Web Attack - XSS`) і укрупнюємо їх до 8 класів (`LABEL_GROUPS`);
# * час: формат `d/M/yyyy H:mm[:ss]`, а години після полудня записані без AM/PM (3:30 = 15:30) – виправляємо;
# * день тижня беремо з імені файлу – він стане ключем партиціювання Parquet;
# * видаляємо точні дублікати з'єднань.

# %%
feat_raw = [c for c in names if c not in ID_COLS + ["label", "fwd_header_length_dup"]]
day_of = F.regexp_extract("source_file", r"^(Monday|Tuesday|Wednesday|Thursday|Friday)", 1)
lbl = F.trim(F.regexp_replace(F.col("label"), r"\s*[\u2013\u0096\ufffd]\s*", " - "))  # dash in Web Attack
mapping = F.create_map(*[F.lit(x) for kv in LABEL_GROUPS.items() for x in kv])
ts_raw = F.trim("timestamp")
ts = F.coalesce(F.to_timestamp(ts_raw, "d/M/yyyy H:mm:ss"), F.to_timestamp(ts_raw, "d/M/yyyy H:mm"))
ts = F.when(F.hour(ts) < 8, ts + F.expr("INTERVAL 12 HOURS")).otherwise(ts)

df = (raw.filter(F.col("label").isNotNull() & (F.trim("label") != ""))
      .select(F.trim("flow_id").alias("flow_id"), F.trim("src_ip").alias("src_ip"), F.col("src_port").cast("int"),
              F.trim("dst_ip").alias("dst_ip"), F.col("dst_port").cast("int"), F.col("protocol").cast("int"),
              ts.alias("ts"), *[F.col(c).cast("double").alias(c) for c in feat_raw],
              lbl.alias("label_raw"), day_of.alias("day"))
      .withColumn("label", mapping[F.col("label_raw")]))
n_nonempty = df.count()
bad = F.lit(False)
for c in feat_raw:
    bad = bad | F.col(c).isNull() | F.isnan(c) | (F.abs(F.col(c)) == float("inf"))
n_bad = df.filter(bad).count()
df = df.filter(~bad)
print("Невідомі мітки:", df.filter(F.col("label").isNull()).select("label_raw").distinct().collect())
n_before_dedup = df.count()
df = df.dropDuplicates(["flow_id", "ts", "src_port"] + feat_raw)
n_clean = df.count()
print(f"Непорожніх: {n_nonempty:,}; з Inf/NaN видалено: {n_bad:,}; дублікатів: {n_before_dedup - n_clean:,}; "
      f"залишилось: {n_clean:,}")
R.update(n_nonempty=n_nonempty, n_bad=n_bad, n_dup=n_before_dedup - n_clean, n_clean=n_clean)

# %% [markdown]
# Константні ознаки (однакове значення в усіх рядках) не несуть інформації – знаходимо їх одним проходом
# (`min == max`) і не використовуємо в моделях.

# %%
agg = df.agg(*[F.min(c).alias("mn_" + c) for c in feat_raw], *[F.max(c).alias("mx_" + c) for c in feat_raw]).first()
const = [c for c in feat_raw if agg["mn_" + c] == agg["mx_" + c]]
features = [c for c in feat_raw if c not in const]
print(f"Константних ознак: {len(const)} -> {const}")
print(f"Ознак для моделей: {len(features)}")
json.dump({"features": features, "constant": const}, open(os.path.join(RESULTS, "features.json"), "w"), indent=1)
R.update(n_const=len(const), const=const, n_features=len(features))

# %% [markdown]
# ### 3. Збереження у Parquet з партиціюванням за днем (як у ЛР1 з Hive)
# Parquet – колонковий формат зі стисненням і статистиками по блоках: читання підмножини колонок і фільтр за
# днем (partition pruning) не торкаються решти даних.

# %%
t0 = time.time()
df.repartition("day").write.mode("overwrite").partitionBy("day").parquet(PARQUET_FLOWS)
t_write = time.time() - t0
pq_bytes = sum(os.path.getsize(p) for p in glob.glob(os.path.join(PARQUET_FLOWS, "**", "*.parquet"), recursive=True))
flows = spark.read.parquet(PARQUET_FLOWS)
t0 = time.time(); flows.count(); t_pq_count = time.time() - t0
t0 = time.time(); flows.groupBy("label").count().collect(); t_pq = time.time() - t0
t0 = time.time(); flows.filter("day = 'Friday'").agg(F.avg("flow_duration")).collect(); t_pq_fri = time.time() - t0
t0 = time.time(); raw.groupBy("label").count().collect(); t_csv_g = time.time() - t0
print(f"Запис Parquet: {t_write:.1f} с; розмір {pq_bytes/2**20:.0f} МБ (CSV {csv_bytes/2**20:.0f} МБ, "
      f"стиснення ×{csv_bytes/pq_bytes:.1f})")
print(f"groupBy(label): CSV {t_csv_g:.1f} с vs Parquet {t_pq:.1f} с; фільтр day=Friday + avg: {t_pq_fri:.1f} с")
for d in sorted(os.listdir(PARQUET_FLOWS)):
    if d.startswith("day="): print("  ", d)
R.update(t_write=t_write, pq_mb=pq_bytes / 2**20, csv_mb=csv_bytes / 2**20, t_csv_group=t_csv_g, t_pq_group=t_pq,
         t_pq_friday=t_pq_fri)

fig, ax = plt.subplots(1, 2, figsize=(10, 3.6))
ax[0].bar(["CSV", "Parquet"], [csv_bytes / 2**20, pq_bytes / 2**20], color=["#9aa5b1", "#2f6db5"])
ax[0].set_ylabel("МБ"); ax[0].set_title("Розмір на диску")
ax[1].bar(["CSV", "Parquet", "Parquet\n(day=Friday)"], [t_csv_g, t_pq, t_pq_fri], color=["#9aa5b1", "#2f6db5", "#5b9bd5"])
ax[1].set_ylabel("с"); ax[1].set_title("Час агрегації (groupBy / avg)")
for a in ax:
    for p in a.patches: a.annotate(f"{p.get_height():.1f}", (p.get_x() + p.get_width() / 2, p.get_height()), ha="center", va="bottom")
plt.tight_layout(); plt.savefig(os.path.join(IMG, "01_csv_vs_parquet.png"), dpi=150); plt.close()

# %% [markdown]
# ### 4. EDA: розподіл класів
# Різкий дисбаланс: нормального трафіку ~80 %, а деяких атак – десятки записів. Через це accuracy не підходить як
# головна метрика – використовуємо macro-F1 та recall по класах.

# %%
cnt_raw = flows.groupBy("label_raw", "label").count().orderBy(F.desc("count")).toPandas()
cnt = flows.groupBy("label").count().toPandas().set_index("label").reindex(CLASSES)["count"]
cnt_pct = (cnt / cnt.sum() * 100).round(3)
print(cnt_raw.to_string(index=False))
print(pd.DataFrame({"count": cnt, "%": cnt_pct}).to_string())
R["class_counts"] = {k: int(v) for k, v in cnt.items()}
R["raw_counts"] = [[r.label_raw, r.label, int(r["count"])] for _, r in cnt_raw.iterrows()]

by_day = flows.groupBy("day", "label").count().toPandas().pivot(index="day", columns="label", values="count").fillna(0)
by_day = by_day.reindex(["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"])[[c for c in CLASSES if c in by_day]]
print(by_day.astype(int).to_string())
R["by_day"] = {d: {k: int(v) for k, v in row.items()} for d, row in by_day.iterrows()}

colors = dict(zip(CLASSES, ["#4c9a2a", "#d1495b", "#8e44ad", "#edae49", "#00798c", "#30638e", "#a05195", "#7f7f7f"]))
fig, ax = plt.subplots(1, 2, figsize=(12, 4.2))
ax[0].barh(CLASSES[::-1], cnt[CLASSES[::-1]], color=[colors[c] for c in CLASSES[::-1]])
ax[0].set_xscale("log"); ax[0].set_xlabel("кількість з'єднань (лог. шкала)"); ax[0].set_title("Розподіл класів")
for i, c in enumerate(CLASSES[::-1]):
    ax[0].text(cnt[c] * 1.1, i, f"{cnt[c]:,} ({cnt_pct[c]:.2f}%)".replace(",", " "), va="center", fontsize=8)
ax[0].set_xlim(10, cnt.max() * 30)
bottom = np.zeros(len(by_day))
for c in by_day.columns:
    ax[1].bar(by_day.index, by_day[c] / 1e3, bottom=bottom, label=c, color=colors[c]); bottom += by_day[c].values / 1e3
ax[1].set_ylim(0, bottom.max() * 1.1); ax[1].set_ylabel("тис. з'єднань"); ax[1].set_title("Склад трафіку за днями"); ax[1].legend(fontsize=8, ncol=2)
plt.tight_layout(); plt.savefig(os.path.join(IMG, "01_class_distribution.png"), dpi=150); plt.close()

# %% [markdown]
# ### 5. EDA: ознаки
# Порівнюємо медіани кількох інтуїтивних ознак по класах (лог. шкала) та кореляції між ознаками – багато ознак
# CICFlowMeter сильно корельовані (наприклад, середній/максимальний розмір пакета), що не заважає деревам, але
# робить логістичну регресію менш стабільною.

# %%
show = ["flow_duration", "total_fwd_packets", "total_backward_packets", "flow_bytes_s", "flow_packets_s",
        "fwd_packet_length_max", "bwd_packet_length_mean", "init_win_bytes_forward"]
show = [c for c in show if c in features]
med = (flows.groupBy("label").agg(*[F.percentile_approx(c, 0.5, 1000).alias(c) for c in show]).toPandas()
       .set_index("label").reindex(CLASSES))
print(med.round(1).to_string())
fig, axs = plt.subplots(2, 4, figsize=(14, 6))
for a, c in zip(axs.ravel(), show):
    a.bar(range(len(CLASSES)), med[c].clip(lower=0.1), color=[colors[k] for k in CLASSES]); a.set_yscale("log")
    a.set_title(c, fontsize=9); a.set_xticks(range(len(CLASSES))); a.set_xticklabels(CLASSES, rotation=60, fontsize=7)
plt.suptitle("Медіани ознак за класами (лог. шкала)"); plt.tight_layout()
plt.savefig(os.path.join(IMG, "01_feature_medians.png"), dpi=150); plt.close()

sample = flows.sample(fraction=0.03, seed=SEED).select(features).toPandas()
corr = sample.corr().fillna(0)
top = corr.abs().sum().sort_values(ascending=False).index[:25]
fig, ax = plt.subplots(figsize=(9, 7.5))
im = ax.imshow(corr.loc[top, top], cmap="RdBu_r", vmin=-1, vmax=1)
ax.set_xticks(range(len(top))); ax.set_xticklabels(top, rotation=90, fontsize=6)
ax.set_yticks(range(len(top))); ax.set_yticklabels(top, fontsize=6); plt.colorbar(im, fraction=0.04)
ax.set_title("Кореляції 25 найзв'язаніших ознак (вибірка 3 %)"); plt.tight_layout()
plt.savefig(os.path.join(IMG, "01_correlation.png"), dpi=150); plt.close()
high = int(((corr.abs() > 0.95).sum().sum() - len(corr)) / 2)
print(f"Пар ознак з |r| > 0.95: {high}")
R["n_high_corr_pairs"] = high

# %% [markdown]
# ### 6. Хто атакує: IP-адреси у мітках атак
# Атаки в CIC-IDS2017 виконувались з окремої мережі атакувальника (зовнішня 205.174.165.73, всередині – NAT
# 172.16.0.1) проти серверів жертви (192.168.10.50 – веб-сервер Ubuntu та ін.). Це знадобиться у графовому аналізі.

# %%
att = (flows.filter("label != 'BENIGN'").groupBy("label", "src_ip", "dst_ip").count()
       .withColumn("rk", F.row_number().over(Window.partitionBy("label").orderBy(F.desc("count"))))
       .filter("rk <= 2").drop("rk").orderBy("label", F.desc("count")).toPandas())
print(att.to_string(index=False))
R["top_attack_pairs"] = att.values.tolist()
json.dump(R, open(os.path.join(RESULTS, "01_data.json"), "w"), indent=1, ensure_ascii=False, default=str)
print("Збережено results/01_data.json")
