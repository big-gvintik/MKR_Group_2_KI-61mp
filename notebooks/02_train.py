# %% [markdown]
# # МКР. Ноутбук 2. Моделі класифікації з'єднань
#
# Задачі: (1) **бінарна** – норма чи атака; (2) **багатокласова** – тип атаки (8 класів).
# Підхід з ЛР3: Spark ML `Pipeline` (VectorAssembler → StandardScaler → класифікатор), підбір гіперпараметрів
# `ParamGridBuilder` + `CrossValidator` (K = 3), метрики macro-F1, recall/FPR, ROC AUC, матриця плутанини.
# Збережена `PipelineModel` далі застосовується до потоку без змін (ноутбук 3).

# %%
import os, sys, time, json
sys.path.insert(0, os.path.abspath(os.path.join(os.getcwd(), "..", "src")))
import numpy as np, pandas as pd
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from pyspark.sql import functions as F
from pyspark import StorageLevel
from pyspark.ml import Pipeline, PipelineModel
from pyspark.ml.feature import VectorAssembler, StandardScaler
from pyspark.ml.classification import LogisticRegression, RandomForestClassifier, GBTClassifier
from pyspark.ml.evaluation import Evaluator, BinaryClassificationEvaluator
from pyspark.ml.tuning import ParamGridBuilder, CrossValidator
from pyspark.ml.functions import vector_to_array
from sklearn.metrics import roc_curve, auc
from common import *

spark = spark_session("MKR_02_train", cores=6, memory="4g")
FEATURES = json.load(open(os.path.join(RESULTS, "features.json")))["features"]
R = {}
print("Spark", spark.version, "| ознак:", len(FEATURES))

# %% [markdown]
# ### 1. Індекс класу та розбиття 70/30
# Індекс класу задаємо фіксованим порядком `CLASSES` (BENIGN = 0), щоб він був однаковим у навчанні та в потоці.
# Розбиття випадкове: кожен рядок отримує `rand(seed=17)` і з ймовірністю 0,7 потрапляє в train, інакше – у test;
# пропорції класів зберігаються лише приблизно (це не строга стратифікація). Train і test узяті з тих самих днів і
# сценаріїв атак, тому оцінка характеризує розпізнавання відкладених записів цього набору і може бути оптимістичною.
# Test зберігаємо окремо: саме його `producer` пізніше «програє» як потік, тобто модель у демо бачить лише нові дані.

# %%
flows = spark.read.parquet(PARQUET_FLOWS)
cls_arr = "array(" + ", ".join(f"'{c}'" for c in CLASSES) + ")"
data = (flows.withColumn("label_idx", F.expr(f"array_position({cls_arr}, label) - 1").cast("double"))
        .withColumn("is_attack", (F.col("label") != "BENIGN").cast("double"))
        .withColumn("_r", F.rand(SEED)))
train_full = data.filter("_r < 0.7").drop("_r")
test = data.filter("_r >= 0.7").drop("_r")
test.write.mode("overwrite").parquet(PARQUET_TEST)
test = spark.read.parquet(PARQUET_TEST).select(*FEATURES, "label", "label_idx", "is_attack")
n_test = test.count()

# %% [markdown]
# ### 2. Боротьба з дисбалансом
# * **undersampling** нормального трафіку в train: беремо 20 % BENIGN (атаки – повністю). Це в 3 рази зменшує обсяг
#   навчання й робить класи менш перекошеними; test **не** змінюємо – оцінка на реальному розподілі;
# * **ваги класів** `weightCol`: w_c = sqrt(N / (K · n_c)), обрізані до [0.5, 50] – рідкісні атаки важать більше,
#   але без вибуху ваг для класу Other (~30 записів).

# %%
frac = {c: (0.2 if c == "BENIGN" else 1.0) for c in CLASSES}
train = train_full.sampleBy("label", frac, seed=SEED)
cnt = dict(train.groupBy("label").count().collect())
N, K = sum(cnt.values()), len(CLASSES)
w = {c: float(min(50, max(0.5, np.sqrt(N / (K * cnt[c]))))) for c in CLASSES}
wmap = F.create_map(*[F.lit(x) for kv in w.items() for x in kv])
train = (train.withColumn("w", wmap[F.col("label")]).select(*FEATURES, "label", "label_idx", "is_attack", "w")
         .repartition(32).persist(StorageLevel.DISK_ONLY))
n_train = train.count(); n_train_full = train_full.count()
tab = pd.DataFrame({"train (після undersampling)": pd.Series(cnt), "вага": pd.Series(w)}).reindex(CLASSES)
tab["test"] = pd.Series(dict(test.groupBy("label").count().collect()))
print(f"train_full = {n_train_full:,}; train після undersampling = {n_train:,}; test = {n_test:,}")
print(tab.round(2).to_string())
R.update(n_train_full=n_train_full, n_train=n_train, n_test=n_test, weights=w,
         split_table={c: [int(tab.loc[c].iloc[0]), round(w[c], 2), int(tab.loc[c, "test"])] for c in CLASSES})

# %% [markdown]
# ### 3. Метрики
# Spark не має macro-F1 серед стандартних метрик `MulticlassClassificationEvaluator`, тому пишемо власний
# `Evaluator` (його приймає і CrossValidator). Macro-F1 – середнє F1 по класах без зважування: рідкісний клас важить
# стільки ж, скільки BENIGN. Бінарні метрики: recall атак (частка виявлених атак) та FPR (частка нормальних
# з'єднань, хибно позначених як атака).

# %%
def confusion(pred, label="label_idx", p="prediction"):
    rows = pred.groupBy(label, p).count().collect()
    cm = np.zeros((K, K), dtype=np.int64)
    for r in rows: cm[int(r[label]), int(r[p])] = r["count"]
    return cm

def metrics_from_cm(cm):
    tp = np.diag(cm).astype(float)
    prec = np.divide(tp, cm.sum(0), out=np.zeros(K), where=cm.sum(0) > 0)
    rec = np.divide(tp, cm.sum(1), out=np.zeros(K), where=cm.sum(1) > 0)
    f1 = np.divide(2 * prec * rec, prec + rec, out=np.zeros(K), where=(prec + rec) > 0)
    present = cm.sum(1) > 0
    att_true = cm[1:, :].sum(); att_found = cm[1:, 1:].sum()
    fpr = cm[0, 1:].sum() / cm[0].sum()
    return dict(accuracy=tp.sum() / cm.sum(), macro_f1=f1[present].mean(),
                weighted_f1=(f1 * cm.sum(1)).sum() / cm.sum(), attack_recall=att_found / att_true, fpr=fpr,
                precision=prec.tolist(), recall=rec.tolist(), f1=f1.tolist())

class MacroF1Evaluator(Evaluator):
    def _evaluate(self, dataset):
        return float(metrics_from_cm(confusion(dataset))["macro_f1"])
    def isLargerBetter(self):
        return True

assembler = VectorAssembler(inputCols=FEATURES, outputCol="raw_features", handleInvalid="skip")
scaler = StandardScaler(inputCol="raw_features", outputCol="features", withMean=False, withStd=True)

# %% [markdown]
# ### 4. Базова модель – логістична регресія (multinomial)
# Лінійна модель потребує масштабування ознак (StandardScaler), бо ознаки мають масштаби від 0–1 (прапорці) до 10^8
# (тривалість у мкс).

# %%
lr = LogisticRegression(featuresCol="features", labelCol="label_idx", weightCol="w", family="multinomial",
                        maxIter=100, regParam=1e-4, elasticNetParam=0.0)
t0 = time.time(); lr_model = Pipeline(stages=[assembler, scaler, lr]).fit(train); t_lr = time.time() - t0
t0 = time.time(); pred_lr = lr_model.transform(test).select("label_idx", "is_attack", "prediction", "probability").persist(StorageLevel.DISK_ONLY)
cm_lr = confusion(pred_lr); t_lr_pred = time.time() - t0
m_lr = metrics_from_cm(cm_lr)
print(f"LR: навчання {t_lr:.0f} с, прогноз test {t_lr_pred:.0f} с | accuracy={m_lr['accuracy']:.4f} "
      f"macro-F1={m_lr['macro_f1']:.4f} recall атак={m_lr['attack_recall']:.4f} FPR={m_lr['fpr']:.4f}")

# %% [markdown]
# ### 5. Random Forest + CrossValidator (K = 3)
# Сітка: `numTrees` ∈ {40, 80} × `maxDepth` ∈ {10, 16}; `featureSubsetStrategy = sqrt`, `maxBins = 64`.
# Щоб CV (4 комбінації × 3 фолди = 12 навчань) вклався у розумний час локально, підбираємо параметри на 25 %
# train, а фінальну модель з найкращими параметрами навчаємо на всьому train. Дерева не потребують масштабування,
# тому в pipeline RF StandardScaler відсутній. Результати CV зберігаються в `results/02_cv.json`: повний підбір займає
# ≈ 20 хв, тому при повторному запуску ноутбука вони читаються з файлу (щоб перерахувати – видаліть файл).

# %%
rf = RandomForestClassifier(featuresCol="raw_features", labelCol="label_idx", weightCol="w", seed=SEED,
                            featureSubsetStrategy="sqrt", maxBins=64, subsamplingRate=0.8)
grid = ParamGridBuilder().addGrid(rf.numTrees, [40, 80]).addGrid(rf.maxDepth, [10, 16]).build()
cv = CrossValidator(estimator=Pipeline(stages=[assembler, rf]), estimatorParamMaps=grid,
                    evaluator=MacroF1Evaluator(), numFolds=3, seed=SEED, parallelism=1)
CV_CACHE = os.path.join(RESULTS, "02_cv.json")
if os.path.exists(CV_CACHE):
    cvr = json.load(open(CV_CACHE)); cv_rows, t_cv, cv_n = cvr["cv_rows"], cvr["t_cv"], cvr["cv_n"]
    print("Результати CrossValidator прочитано з", CV_CACHE)
    cv_n = cv_n or train.sample(fraction=0.25, seed=SEED).count()
else:
    cv_sample = train.sample(fraction=0.25, seed=SEED).persist(StorageLevel.DISK_ONLY)
    t0 = time.time(); cv_model = cv.fit(cv_sample); t_cv = time.time() - t0
    cv_rows = []
    for pm, score in zip(grid, cv_model.avgMetrics):
        d = {p.name: v for p, v in pm.items()}
        cv_rows.append([d["numTrees"], d["maxDepth"], round(score, 4)])
    cv_n = cv_sample.count(); cv_sample.unpersist(); del cv_model
    json.dump(dict(cv_rows=cv_rows, t_cv=t_cv, cv_n=cv_n), open(CV_CACHE, "w"), indent=1)
for nt, md, score in cv_rows:
    print(f"numTrees={nt:3d} maxDepth={md:2d} -> macro-F1 (CV, {cv_n:,} з'єднань) = {score:.4f}")
best = max(cv_rows, key=lambda r: r[2])
print(f"CV ({len(cv_rows)} комбінації × 3 фолди) зайняв {t_cv/60:.1f} хв; найкраще: numTrees={best[0]}, maxDepth={best[1]}")
R.update(cv_rows=cv_rows, cv_best=best, t_cv=t_cv, cv_n=cv_n)

# %%
rf_best = rf.copy().setNumTrees(best[0]).setMaxDepth(best[1])
t0 = time.time(); rf_model = Pipeline(stages=[assembler, rf_best]).fit(train); t_rf = time.time() - t0
t0 = time.time(); pred_rf = rf_model.transform(test).select("label_idx", "is_attack", "prediction", "probability").persist(StorageLevel.DISK_ONLY)
cm_rf = confusion(pred_rf); t_rf_pred = time.time() - t0
m_rf = metrics_from_cm(cm_rf)
print(f"RF: навчання {t_rf:.0f} с, прогноз test {t_rf_pred:.0f} с | accuracy={m_rf['accuracy']:.4f} "
      f"macro-F1={m_rf['macro_f1']:.4f} recall атак={m_rf['attack_recall']:.4f} FPR={m_rf['fpr']:.4f}")
rf_model.write().overwrite().save(MODEL_RF)
print("PipelineModel збережено:", MODEL_RF)

# %% [markdown]
# ### 6. GBT для бінарної задачі (норма / атака)
# Gradient-Boosted Trees у Spark підтримує лише бінарну класифікацію – використовуємо його як окремий детектор
# «атака чи ні» та порівнюємо ROC AUC з RF (для RF ймовірність атаки = 1 − P(BENIGN)).

# %%
gbt = GBTClassifier(featuresCol="raw_features", labelCol="is_attack", weightCol="w", maxIter=60, maxDepth=6,
                    stepSize=0.2, seed=SEED, maxBins=64)
t0 = time.time(); gbt_model = Pipeline(stages=[assembler, gbt]).fit(train); t_gbt = time.time() - t0
pred_gbt = gbt_model.transform(test).select("is_attack", "prediction", "probability").persist(StorageLevel.DISK_ONLY)
cmb = pred_gbt.groupBy("is_attack", "prediction").count().toPandas().pivot(index="is_attack", columns="prediction",
                                                                             values="count").fillna(0)
tn, fp, fn, tp = cmb.loc[0.0, 0.0], cmb.loc[0.0, 1.0], cmb.loc[1.0, 0.0], cmb.loc[1.0, 1.0]
bin_eval = BinaryClassificationEvaluator(labelCol="is_attack", rawPredictionCol="p_att", metricName="areaUnderROC")
auc_gbt = bin_eval.evaluate(pred_gbt.withColumn("p_att", vector_to_array("probability")[1]))
auc_rf = bin_eval.evaluate(pred_rf.withColumn("p_att", 1 - vector_to_array("probability")[0]))
auc_lr = bin_eval.evaluate(pred_lr.withColumn("p_att", 1 - vector_to_array("probability")[0]))
m_gbt = dict(accuracy=(tp + tn) / (tp + tn + fp + fn), attack_recall=tp / (tp + fn), fpr=fp / (fp + tn),
             precision=tp / (tp + fp), f1=2 * tp / (2 * tp + fp + fn))
print(f"GBT (бінарна): навчання {t_gbt:.0f} с | accuracy={m_gbt['accuracy']:.4f} recall атак={m_gbt['attack_recall']:.4f} "
      f"FPR={m_gbt['fpr']:.5f} F1={m_gbt['f1']:.4f}")
print(f"ROC AUC: LR={auc_lr:.5f}  RF={auc_rf:.5f}  GBT={auc_gbt:.5f}")

# %% [markdown]
# ### 7. Порівняння моделей

# %%
summary = pd.DataFrame([
    ["LogisticRegression (8 класів)", m_lr["accuracy"], m_lr["macro_f1"], m_lr["weighted_f1"], m_lr["attack_recall"], m_lr["fpr"], auc_lr, t_lr],
    [f"RandomForest {best[0]}×{best[1]} (8 класів)", m_rf["accuracy"], m_rf["macro_f1"], m_rf["weighted_f1"], m_rf["attack_recall"], m_rf["fpr"], auc_rf, t_rf],
    ["GBT (бінарна)", m_gbt["accuracy"], np.nan, m_gbt["f1"], m_gbt["attack_recall"], m_gbt["fpr"], auc_gbt, t_gbt],
], columns=["модель", "accuracy", "macro_F1", "weighted_F1", "recall_атак", "FPR", "ROC_AUC", "навчання_с"])
print(summary.round(4).to_string(index=False))
per_class = pd.DataFrame({"precision_RF": m_rf["precision"], "recall_RF": m_rf["recall"], "F1_RF": m_rf["f1"],
                          "F1_LR": m_lr["f1"], "test_n": cm_rf.sum(1)}, index=CLASSES)
print(per_class.round(4).to_string())
R.update(summary=summary.round(5).values.tolist(), per_class=per_class.round(5).reset_index().values.tolist(),
         cm_rf=cm_rf.tolist(), cm_lr=cm_lr.tolist(), m_rf=m_rf, m_lr=m_lr, m_gbt={k: float(v) for k, v in m_gbt.items()},
         auc=dict(lr=auc_lr, rf=auc_rf, gbt=auc_gbt), t_pred_rf=t_rf_pred)

# %% [markdown]
# ### 8. Візуалізація: матриця плутанини, F1 по класах, ROC, важливість ознак

# %%
cmn = cm_rf / cm_rf.sum(1, keepdims=True)
fig, ax = plt.subplots(figsize=(7.5, 6.3))
im = ax.imshow(cmn, cmap="Blues", vmin=0, vmax=1)
for i in range(K):
    for j in range(K):
        if cm_rf[i, j]:
            ax.text(j, i, f"{cmn[i, j]:.3f}\n({cm_rf[i, j]:,})".replace(",", " "), ha="center", va="center", fontsize=6.5,
                    color="white" if cmn[i, j] > 0.6 else "black")
ax.set_xticks(range(K)); ax.set_xticklabels(CLASSES, rotation=45); ax.set_yticks(range(K)); ax.set_yticklabels(CLASSES)
ax.set_xlabel("прогноз"); ax.set_ylabel("істинний клас"); ax.set_title("Random Forest: нормована матриця плутанини (test)")
plt.colorbar(im, fraction=0.04); plt.tight_layout(); plt.savefig(os.path.join(IMG, "02_confusion_rf.png"), dpi=150); plt.close()

fig, ax = plt.subplots(figsize=(9, 3.8)); x = np.arange(K)
ax.bar(x - 0.2, m_lr["f1"], 0.4, label=f"LR (macro-F1 {m_lr['macro_f1']:.3f})", color="#9aa5b1")
ax.bar(x + 0.2, m_rf["f1"], 0.4, label=f"RF (macro-F1 {m_rf['macro_f1']:.3f})", color="#2f6db5")
ax.set_xticks(x); ax.set_xticklabels(CLASSES); ax.set_ylabel("F1"); ax.set_ylim(0, 1.05); ax.legend()
ax.set_title("F1 по класах на test"); plt.tight_layout(); plt.savefig(os.path.join(IMG, "02_f1_per_class.png"), dpi=150); plt.close()

fig, ax = plt.subplots(figsize=(5.6, 4.8))
for name, pdf, col in [("LR", pred_lr, "p0"), ("RF", pred_rf, "p0"), ("GBT", pred_gbt, "p1")]:
    s = pdf.sample(fraction=min(1.0, 200000 / n_test), seed=SEED)
    s = s.select("is_attack", vector_to_array("probability")[0 if col == "p0" else 1].alias("p")).toPandas()
    score = 1 - s.p if col == "p0" else s.p
    fpr_, tpr_, _ = roc_curve(s.is_attack, score)
    ax.plot(fpr_, tpr_, label=f"{name} (AUC = {auc(fpr_, tpr_):.4f})")
ax.set_xscale("log"); ax.set_xlim(1e-5, 1); ax.set_xlabel("FPR (лог. шкала)"); ax.set_ylabel("TPR (recall атак)")
ax.set_title("ROC: норма vs атака"); ax.legend(); ax.grid(alpha=0.3)
plt.tight_layout(); plt.savefig(os.path.join(IMG, "02_roc.png"), dpi=150); plt.close()

imp = pd.Series(rf_model.stages[-1].featureImportances.toArray(), index=FEATURES).sort_values(ascending=False)
print(imp.head(15).round(4).to_string())
fig, ax = plt.subplots(figsize=(7, 5))
imp.head(20)[::-1].plot.barh(ax=ax, color="#2f6db5"); ax.set_title("Random Forest: 20 найважливіших ознак")
ax.set_xlabel("feature importance (зменшення неоднорідності Джині)")
plt.tight_layout(); plt.savefig(os.path.join(IMG, "02_feature_importance.png"), dpi=150); plt.close()
R["importance_top15"] = [[k, float(v)] for k, v in imp.head(15).items()]

fig, ax = plt.subplots(figsize=(6.5, 3.6))
cvd = pd.DataFrame(cv_rows, columns=["numTrees", "maxDepth", "f1"]).pivot(index="maxDepth", columns="numTrees", values="f1")
for nt in cvd.columns: ax.plot(cvd.index, cvd[nt], "o-", label=f"numTrees = {nt}")
ax.set_xlabel("maxDepth"); ax.set_ylabel("macro-F1 (3-fold CV)"); ax.set_xticks(cvd.index); ax.legend(); ax.grid(alpha=0.3)
ax.set_title("CrossValidator: підбір гіперпараметрів RF"); plt.tight_layout()
plt.savefig(os.path.join(IMG, "02_cv.png"), dpi=150); plt.close()
json.dump(R, open(os.path.join(RESULTS, "02_train.json"), "w"), indent=1, ensure_ascii=False, default=float)
print("Збережено results/02_train.json")
