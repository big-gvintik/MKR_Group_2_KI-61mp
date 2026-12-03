# %% [markdown]
# # МКР. Ноутбук 4. Графовий аналіз IP-взаємодій та пошук аномалій
#
# 1. **GraphFrames** (як у ЛР2): вершини – IP-адреси, ребра – агреговані з'єднання src → dst. Ступені вершин,
#    PageRank і кількість унікальних портів виявляють сканування портів (один src → сотні портів) та DoS/DDoS
#    (вузол з аномально великою кількістю вхідних з'єднань).
# 2. **KMeans як детектор аномалій** (як у ЛР3): кластеризуємо лише нормальний трафік; з'єднання, далеке від усіх
#    центроїдів «норми», вважаємо підозрілим. Такий детектор не потребує міток атак і теоретично ловить нові атаки.

# %%
import os, sys, json, time
sys.path.insert(0, os.path.abspath(os.path.join(os.getcwd(), "..", "src")))
import numpy as np, pandas as pd, networkx as nx
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from pyspark.sql import functions as F
from pyspark.sql.window import Window
from pyspark.ml import Pipeline
from pyspark.ml.feature import VectorAssembler, StandardScaler, SQLTransformer
from pyspark.ml.clustering import KMeans
from pyspark.ml.functions import vector_to_array
from pyspark.ml.evaluation import BinaryClassificationEvaluator
from sklearn.metrics import roc_curve
from common import *

spark = spark_session("MKR_04_graph", memory="4g", extra={"spark.jars": GRAPHFRAMES_JAR})
spark.sparkContext.addPyFile(GRAPHFRAMES_JAR)
spark.sparkContext.setCheckpointDir("/tmp/mkr_ckpt")
from graphframes import GraphFrame
FEATURES = json.load(open(os.path.join(RESULTS, "features.json")))["features"]
flows = spark.read.parquet(PARQUET_FLOWS)
R = {}

# %% [markdown]
# ## Частина 1. Граф взаємодій IP-адрес
# Беремо п'ятницю (07.07.2017): вранці – Bot, після обіду – PortScan і DDoS. Кожне ребро – пара (src_ip, dst_ip)
# з кількістю з'єднань, кількістю унікальних портів призначення та часткою атакувальних з'єднань.

# %%
fri = flows.filter("day = 'Friday'").cache()
edges = (fri.groupBy(F.col("src_ip").alias("src"), F.col("dst_ip").alias("dst"))
         .agg(F.count("*").alias("flows"), F.countDistinct("dst_port").alias("ports"),
              F.avg((F.col("label") != "BENIGN").cast("double")).alias("attack_share"),
              F.first(F.when(F.col("label") != "BENIGN", F.col("label")), ignorenulls=True).alias("attack")))
verts = edges.select(F.col("src").alias("id")).union(edges.select(F.col("dst").alias("id"))).distinct()
g = GraphFrame(verts, edges).cache()
nv, ne = g.vertices.count(), g.edges.count()
print(f"Граф п'ятниці: {nv:,} вершин (IP), {ne:,} ребер (пар src→dst), {fri.count():,} з'єднань")

wout = edges.groupBy(F.col("src").alias("id")).agg(F.sum("flows").alias("out_flows"), F.sum("ports").alias("out_ports"))
win = edges.groupBy(F.col("dst").alias("id")).agg(F.sum("flows").alias("in_flows"))
pr = g.pageRank(resetProbability=0.15, maxIter=10).vertices.select("id", "pagerank")
deg = (g.vertices.join(g.outDegrees, "id", "left").join(g.inDegrees, "id", "left").join(wout, "id", "left")
       .join(win, "id", "left").join(pr, "id", "left").fillna(0).cache())
top_out = deg.orderBy(F.desc("out_flows")).limit(8).toPandas()
top_in = deg.orderBy(F.desc("in_flows")).limit(8).toPandas()
print("Топ за кількістю вихідних з'єднань (кандидати на джерело атаки):")
print(top_out[["id", "outDegree", "out_flows", "out_ports", "pagerank"]].to_string(index=False))
print("Топ за кількістю вхідних з'єднань (кандидати на жертву DoS/DDoS):")
print(top_in[["id", "inDegree", "in_flows", "pagerank"]].to_string(index=False))
top_ports = deg.orderBy(F.desc("out_ports")).limit(5).toPandas()
print("Топ за out_ports – кількістю пар «ціль–порт» (сума унікальних портів по кожній цілі):")
print(top_ports[["id", "outDegree", "out_flows", "out_ports"]].to_string(index=False))
R.update(n_vertices=nv, n_edges=ne, top_out=top_out[["id", "outDegree", "out_flows", "out_ports"]].values.tolist(),
         top_ports=top_ports[["id", "outDegree", "out_flows", "out_ports"]].values.tolist(),
         top_in=top_in[["id", "inDegree", "in_flows", "pagerank"]].values.tolist())

# %% [markdown]
# Дві вершини різко виділяються. **192.168.10.50** (веб-сервер жертви) має найбільше вхідних з'єднань від лише
# кількох джерел – ціль DDoS і сканування; він же має найбільше пар «ціль–порт» у вихідних з'єднаннях, бо CICFlowMeter
# частину відповідей жертви сканеру записує як окремі з'єднання на випадкові порти сканера. **172.16.0.1** – NAT-адреса
# мережі атакувальника: у неї лише кілька сусідів (малий outDegree), але сотні тисяч з'єднань. Через NAT «розподілена»
# атака DDoS виглядає як один джерельний вузол, тому ознакою є інтенсивність (з'єднань/портів за хвилину), а не
# кількість різних джерел. Звичайні робочі станції (192.168.10.x) мають великий outDegree (тисячі сайтів), але
# помірну інтенсивність.
#
# ### Розподіл ступенів і візуалізація підграфа

# %%
dd = deg.select("outDegree", "inDegree", "out_flows", "in_flows").toPandas()
fig, ax = plt.subplots(1, 2, figsize=(11, 4))
for col, c in [("outDegree", "#2f6db5"), ("inDegree", "#d1495b")]:
    vc = dd[col][dd[col] > 0].value_counts().sort_index()
    ax[0].loglog(vc.index, vc.values, "o", ms=3, color=c, label=col)
ax[0].set_xlabel("ступінь (кількість різних сусідів)"); ax[0].set_ylabel("кількість вершин"); ax[0].legend()
ax[0].set_title("Розподіл ступенів (log-log)")
pd_edges = edges.orderBy(F.desc("flows")).limit(60).toPandas()
G = nx.DiGraph()
for _, e in pd_edges.iterrows(): G.add_edge(e.src, e.dst, w=e.flows, a=e.attack_share)
pos = nx.spring_layout(G, seed=SEED, k=0.6)
sizes = [30 + 900 * (dict(G.in_degree(weight="w"))[n] + dict(G.out_degree(weight="w"))[n]) /
         max(1, max(e.flows for _, e in pd_edges.iterrows())) for n in G.nodes]
ecol = ["#d1495b" if G[u][v]["a"] > 0.5 else "#9aa5b1" for u, v in G.edges]
widths = [0.5 + 2.5 * np.log10(G[u][v]["w"]) / np.log10(pd_edges.flows.max()) for u, v in G.edges]
nx.draw_networkx(G, pos, ax=ax[1], node_size=sizes, node_color="#2f6db5", edge_color=ecol, width=widths, arrowsize=6,
                 with_labels=False, alpha=0.85)
wdeg = {k: dict(G.in_degree(weight="w"))[k] + dict(G.out_degree(weight="w"))[k] for k in G.nodes}
for n in sorted(wdeg, key=wdeg.get, reverse=True)[:5]:
    ax[1].annotate(n, pos[n], xytext=(4, 4), textcoords="offset points", fontsize=8, fontweight="bold")
ax[1].set_title("60 найважчих ребер п'ятниці (червоні – >50 % атак)"); ax[1].axis("off")
plt.tight_layout(); plt.savefig(os.path.join(IMG, "04_graph.png"), dpi=150); plt.close()

# %% [markdown]
# ### Правило «сканування портів» у вікні 1 хв
# Для кожної пари (src_ip, хвилина) рахуємо кількість різних портів призначення. Поріг 100 портів/хв – нормальний
# клієнт звертається до кількох сервісів, сканер – до сотень. Перевіряємо правило на мітках PortScan п'ятниці.

# %%
per_min = (fri.groupBy("src_ip", F.window("ts", "1 minute").alias("w"))
           .agg(F.countDistinct("dst_port").alias("ports"), F.count("*").alias("n"),
                F.sum((F.col("label") == "PortScan").cast("int")).alias("n_scan")))
TH = 100
flag = per_min.withColumn("flag", F.col("ports") >= TH)
s = flag.agg(F.sum(F.when(F.col("flag"), F.col("n_scan"))).alias("tp_flows"), F.sum("n_scan").alias("scan_flows"),
             F.sum(F.when(F.col("flag"), F.col("n") - F.col("n_scan"))).alias("fp_flows")).first()
rule_recall = s.tp_flows / s.scan_flows; rule_prec = s.tp_flows / (s.tp_flows + s.fp_flows)
print(f"Правило ports/хв >= {TH}: recall PortScan = {rule_recall:.3f}, precision = {rule_prec:.3f} (за з'єднаннями)")
print(flag.filter("flag").groupBy("src_ip").agg(F.count("*").alias("хвилин"), F.max("ports").alias("max_портів/хв"))
      .orderBy(F.desc("хвилин")).toPandas().to_string(index=False))
R.update(rule_th=TH, rule_recall=rule_recall, rule_precision=rule_prec)

tl = (fri.filter("src_ip = '172.16.0.1'").groupBy(F.window("ts", "1 minute").alias("w"))
      .agg(F.countDistinct("dst_port").alias("ports"), F.count("*").alias("flows"),
           F.first(F.when(F.col("label") != "BENIGN", F.col("label")), ignorenulls=True).alias("attack"))
      .select(F.col("w.start").alias("t"), "ports", "flows", "attack").orderBy("t").toPandas())
fig, ax = plt.subplots(figsize=(11, 3.6))
ax.plot(tl.t, tl.flows, color="#9aa5b1", label="з'єднань/хв"); ax.plot(tl.t, tl.ports, color="#d1495b", label="різних портів/хв")
ax.axhline(TH, ls="--", color="k", lw=0.8, label=f"поріг {TH} портів/хв"); ax.set_yscale("log")
for name, col in [("PortScan", "#edae49"), ("DDoS", "#8e44ad"), ("Bot", "#a05195")]:
    t = tl[tl.attack == name].t
    if len(t): ax.axvspan(t.min(), t.max(), color=col, alpha=0.15, label=f"мітка {name}")
ax.set_title("Активність 172.16.0.1 у п'ятницю (вікна по 1 хв)"); ax.legend(fontsize=8, ncol=3); ax.set_xlabel("час (UTC, як у датасеті)")
plt.tight_layout(); plt.savefig(os.path.join(IMG, "04_portscan_timeline.png"), dpi=150); plt.close()

# %% [markdown]
# ## Частина 2. KMeans як детектор аномалій (без міток атак)
# * Навчання **лише на BENIGN** з train-частини (вибірка 200 тис.);
# * ознаки мають важкі хвости (байти/с до 10^9), тому застосовуємо `log1p(|x|)` (SQLTransformer) + StandardScaler;
# * оцінка аномальності – евклідова відстань до найближчого центроїда; пороги – 95-й і 99-й перцентилі відстаней на
#   нормальному трафіку (очікуваний FPR ≈ 5 % і 1 %);
# * k = 12: WSSSE спадає плавно, без чіткого «ліктя», тому обрано компроміс між деталізацією норми і стабільністю.

# %%
train = spark.read.parquet(PARQUET_FLOWS).join(spark.read.parquet(PARQUET_TEST).select("flow_id", "ts", "src_port"),
                                               ["flow_id", "ts", "src_port"], "left_anti")
benign = train.filter("label = 'BENIGN'").sample(fraction=200000 / 1.6e6, seed=SEED).cache()
logcols = ", ".join(f"log1p(abs(`{c}`)) AS `{c}`" for c in FEATURES)
log_tf = SQLTransformer(statement=f"SELECT label, {logcols} FROM __THIS__")
asm = VectorAssembler(inputCols=FEATURES, outputCol="raw")
scl = StandardScaler(inputCol="raw", outputCol="features", withMean=True, withStd=True)
prep = Pipeline(stages=[log_tf, asm, scl]).fit(benign)
bx = prep.transform(benign).select("features").cache()
costs = {}
for k in [2, 4, 8, 12, 16, 24]:
    costs[k] = KMeans(k=k, seed=SEED, maxIter=30).fit(bx).summary.trainingCost
    print(f"k={k:2d}: WSSSE = {costs[k]:,.0f}")
K_BEST = 12
km = KMeans(k=K_BEST, seed=SEED, maxIter=50).fit(bx)
centers = km.clusterCenters()
R.update(km_costs=costs, km_k=K_BEST, n_benign_km=bx.count())

def with_distance(df):
    cen = F.array(*[F.array(*[F.lit(float(x)) for x in c]) for c in centers])
    x = km.transform(prep.transform(df)).withColumn("f", vector_to_array("features"))
    c = F.element_at(cen, F.col("prediction") + 1)
    return x.withColumn("dist", F.sqrt(F.aggregate(F.zip_with("f", c, lambda a, b: (a - b) * (a - b)), F.lit(0.0),
                                                   lambda acc, v: acc + v)))

thr95, thr = with_distance(benign).approxQuantile("dist", [0.95, 0.99], 0.001)
test = spark.read.parquet(PARQUET_TEST)
scored = with_distance(test).select("label", "dist").withColumn("is_attack", (F.col("label") != "BENIGN").cast("double")).cache()
det = (scored.groupBy("label").agg(F.count("*").alias("n"), F.avg((F.col("dist") > thr95).cast("double")).alias("p95"),
                                   F.avg((F.col("dist") > thr).cast("double")).alias("detected"))
       .toPandas().set_index("label").reindex(CLASSES))
auc_km = BinaryClassificationEvaluator(labelCol="is_attack", rawPredictionCol="dist").evaluate(scored)
print(f"Пороги: p95 норми = {thr95:.2f}, p99 норми = {thr:.2f}; ROC AUC відстані = {auc_km:.4f}")
print(det.round(4).to_string())
R.update(km_threshold=thr, km_threshold95=thr95, km_auc=auc_km,
         km_detect={k: [int(r.n), float(r.detected), float(r.p95)] for k, r in det.iterrows()})

# %%
sp = scored.sample(fraction=min(1.0, 150000 / scored.count()), seed=SEED).toPandas()
fig, ax = plt.subplots(1, 3, figsize=(15, 3.8), gridspec_kw={"width_ratios": [1, 1.3, 1]})
ax[0].plot(list(costs), list(costs.values()), "o-"); ax[0].axvline(K_BEST, ls="--", color="gray")
ax[0].set_xlabel("k"); ax[0].set_ylabel("WSSSE"); ax[0].set_title("Метод ліктя (лише BENIGN)")
bins = np.logspace(np.log10(max(sp.dist.min(), 1e-2)), np.log10(sp.dist.max()), 60)
ax[1].hist(sp.dist[sp.is_attack == 0], bins=bins, alpha=0.6, density=True, label="BENIGN", color="#4c9a2a")
ax[1].hist(sp.dist[sp.is_attack == 1], bins=bins, alpha=0.6, density=True, label="атаки", color="#d1495b")
ax[1].axvline(thr95, color="gray", ls=":", label="поріг p95 норми"); ax[1].axvline(thr, color="k", ls="--", label="поріг p99 норми")
ax[1].set_xscale("log"); ax[1].legend(fontsize=8)
ax[1].set_xlabel("відстань до найближчого центроїда"); ax[1].set_title("Розподіл оцінки аномальності (test)")
yy = np.arange(len(CLASSES))
ax[2].barh(yy + 0.2, det.p95[CLASSES[::-1]], 0.4, color="#9aa5b1", label="поріг p95")
ax[2].barh(yy - 0.2, det.detected[CLASSES[::-1]], 0.4, color="#2f6db5", label="поріг p99")
ax[2].set_yticks(yy); ax[2].set_yticklabels(CLASSES[::-1]); ax[2].set_xlim(0, 1.15); ax[2].legend(fontsize=8, loc="center right")
for i, c in enumerate(CLASSES[::-1]):
    ax[2].text(det.p95[c] + 0.01, i + 0.2, f"{det.p95[c]:.2f}", va="center", fontsize=7)
    ax[2].text(det.detected[c] + 0.01, i - 0.2, f"{det.detected[c]:.2f}", va="center", fontsize=7)
ax[2].set_title("Частка позначених як аномалія"); plt.tight_layout()
plt.savefig(os.path.join(IMG, "04_kmeans_anomaly.png"), dpi=150); plt.close()
json.dump(R, open(os.path.join(RESULTS, "04_graph_anomaly.json"), "w"), indent=1, ensure_ascii=False, default=float)
print("Збережено results/04_graph_anomaly.json")

# %% [markdown]
# **Висновок щодо KMeans.** Ранжування за відстанню має ROC AUC ≈ 0,89, але при жорсткому порозі (1–5 % хибних
# тривог) детектор позначає лише частину DoS і рідкісні атаки класу Other (Infiltration, Heartbleed – найбільш
# «нетипові» з'єднання), тоді як PortScan, DDoS і BruteForce складаються з коротких з'єднань, статистично схожих на
# звичайні, і потрапляють у кластери норми. Отже, використаний KMeans-детектор з цими ознаками й порогами виявляє
# лише незвичні з'єднання (це не доводить, що інші методи без міток не впораються), а масові атаки
# краще ловлять класифікатор і графові правила інтенсивності.
