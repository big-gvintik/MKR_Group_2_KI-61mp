"""Готує вбудовані ресурси застосунку з артефактів проєкту (запуск з кореня репозиторію):

    python app/tools/export_assets.py [--dump-test PATH]

model.bin  – дерева Spark Random Forest;  demo.bin – відкладені (test) з'єднання CIC-IDS2017 для демо;
model_info.json – ознаки, метрики, важливості. --dump-test зберігає весь test для звірки Rust-реалізації.
"""
import argparse, glob, json, os, struct
import numpy as np, pandas as pd, pyarrow.parquet as pq, pyarrow.dataset as ds

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
OUT = os.path.join(ROOT, "app", "src-tauri", "assets")
CLASSES = ["BENIGN", "DoS", "DDoS", "PortScan", "BruteForce", "WebAttack", "Bot", "Other"]
# скільки з'єднань кожного класу показує демо; рідкісні класи – всі, що є
DEMO_COUNTS = {"BENIGN": 1200, "DoS": 600, "DDoS": 600, "PortScan": 500, "BruteForce": 300, "WebAttack": 150, "Bot": 120, "Other": 15}


def export_model():
    meta = json.load(open(glob.glob(f"{ROOT}/models/ids_rf_pipeline/stages/0_*/metadata/part-00000")[0]))
    features = meta["paramMap"]["inputCols"]
    table = pq.read_table(glob.glob(f"{ROOT}/models/ids_rf_pipeline/stages/1_*/data/*.parquet")[0])
    trees = {}
    for row in table.to_pylist():
        trees.setdefault(row["treeID"], []).append(row["nodeData"])
    buf = bytearray(b"NVRF" + struct.pack("<III", len(features), len(CLASSES), len(trees)))
    for t in sorted(trees):
        nodes = sorted(trees[t], key=lambda n: n["id"])
        assert [n["id"] for n in nodes] == list(range(len(nodes)))
        buf += struct.pack("<I", len(nodes))
        for n in nodes:
            if n["leftChild"] < 0:
                s = np.array(n["impurityStats"])
                buf += struct.pack("<B8f", 0, *(s / s.sum()))
            else:
                sp = n["split"]
                assert sp["numCategories"] == -1
                buf += struct.pack("<BHdII", 1, sp["featureIndex"], sp["leftCategoriesOrThreshold"][0], n["leftChild"], n["rightChild"])
    open(f"{OUT}/model.bin", "wb").write(buf)
    return features, sum(map(len, trees.values())), len(trees)


def write_flows(df, features, path):
    """Формат: u32 кількість; рядок = src, dst (4+4 Б), порти (u16×2), протокол, клас (u8×2), ознаки f64."""
    with open(path, "wb") as f:
        f.write(struct.pack("<I", len(df)))
        X = df[features].to_numpy(dtype="<f8")
        for r, x in zip(df.itertuples(), X):
            ip = lambda a: bytes(map(int, a.split(".")))
            f.write(ip(r.src_ip) + ip(r.dst_ip) + struct.pack("<HHBB", r.src_port, r.dst_port, r.protocol, CLASSES.index(r.label)))
            f.write(x.tobytes())


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--dump-test"); a = ap.parse_args()
    features, n_nodes, n_trees = export_model()
    test = ds.dataset(f"{ROOT}/data/parquet/test", partitioning="hive").to_table().to_pandas()
    # випадкова вибірка з фіксованим seed (не відбір «вдалих» прикладів), у хронологічному порядку
    parts = [test[test.label == c].sample(n=min(n, (test.label == c).sum()), random_state=17) for c, n in DEMO_COUNTS.items()]
    demo = pd.concat(parts).sort_values("ts", kind="stable")
    write_flows(demo, features, f"{OUT}/demo.bin")
    tr = json.load(open(f"{ROOT}/results/02_train.json", encoding="utf-8"))
    m = tr["m_rf"]
    info = dict(features=features, classes=CLASSES, nodes=n_nodes, trees=n_trees, n_train=tr["n_train"], n_test=tr["n_test"],
                accuracy=m["accuracy"], macro_f1=m["macro_f1"], attack_recall=m["attack_recall"], fpr=m["fpr"],
                precision=m["precision"], recall=m["recall"], f1=m["f1"], confusion=tr["cm_rf"], importance=tr["importance_top15"])
    json.dump(info, open(f"{OUT}/model_info.json", "w", encoding="utf-8"), ensure_ascii=False)
    print(n_trees, n_nodes, demo.label.value_counts().to_dict())
    if a.dump_test:
        write_flows(test, features, a.dump_test)
