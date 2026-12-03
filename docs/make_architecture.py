"""Схема архітектури рішення (img/00_architecture.png) для звіту."""
import os, matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
fig, ax = plt.subplots(figsize=(13, 5.2)); ax.set_xlim(0, 13); ax.set_ylim(0, 5.2); ax.axis("off")
def box(x, y, w, h, title, sub, fc):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.12", fc=fc, ec="#1f2d3d", lw=1.2))
    ax.text(x + w / 2, y + h - 0.28, title, ha="center", va="top", fontsize=11, fontweight="bold", color="#1f2d3d")
    ax.text(x + w / 2, y + h - 0.68, sub, ha="center", va="top", fontsize=8.2, color="#1f2d3d", linespacing=1.35)
def arrow(x1, y1, x2, y2, t=""):
    ax.annotate("", (x2, y2), (x1, y1), arrowprops=dict(arrowstyle="-|>", lw=1.6, color="#1f2d3d"))
    if t: ax.text((x1 + x2) / 2, (y1 + y2) / 2 + 0.12, t, ha="center", fontsize=7.8, color="#444")
# офлайн-контур
ax.text(0.2, 5.0, "Офлайн (пакетна обробка)", fontsize=10, fontstyle="italic", color="#555")
box(0.2, 3.3, 2.3, 1.5, "CIC-IDS2017", "8 CSV, 1,12 ГБ\n3,1 млн рядків\n84 ознаки + мітка", "#e8eef6")
box(3.1, 3.3, 2.5, 1.5, "Очищення (Spark)", "Inf/NaN, дублікати,\n15 міток → 8 класів,\n69 ознак", "#e8eef6")
box(6.2, 3.3, 2.4, 1.5, "Parquet", "partitionBy(day)\n353 МБ (×3,2 стиснення)\ntrain 70 % / test 30 %", "#e8eef6")
box(9.2, 3.3, 3.6, 1.5, "Spark ML Pipeline", "VectorAssembler → (Scaler) →\nLR / Random Forest / GBT\nCrossValidator K=3, macro-F1", "#fde8cf")
arrow(2.5, 4.05, 3.1, 4.05); arrow(5.6, 4.05, 6.2, 4.05); arrow(8.6, 4.05, 9.2, 4.05, "train")
# онлайн-контур
ax.text(0.2, 2.75, "Онлайн (потокова обробка)", fontsize=10, fontstyle="italic", color="#555")
box(0.2, 0.6, 2.3, 1.8, "producer.py", "test 30 % як потік,\nJSON + event_time,\n3 000 з'єднань/с", "#e3f1e6")
box(3.1, 0.6, 2.5, 1.8, "Apache Kafka", "топік flows\n4 партиції\n(KRaft, Docker)", "#e3f1e6")
box(6.2, 0.6, 3.0, 1.8, "Structured Streaming", "readStream → from_json →\nforeachBatch: cache +\nPipelineModel, кожні 2 с", "#fde8cf")
box(9.8, 1.55, 3.0, 0.95, "Parquet: scored + alerts", "тривоги: клас ≠ BENIGN", "#f8dcdc")
box(9.8, 0.35, 3.0, 0.95, "Вікна 10 с + watermark", "readStream(scored) → count за класами", "#f8dcdc")
arrow(11.3, 1.55, 11.3, 1.3)
arrow(2.5, 1.5, 3.1, 1.5); arrow(5.6, 1.5, 6.2, 1.5, "subscribe")
arrow(9.2, 1.7, 9.8, 2.0)
arrow(11.0, 3.3, 7.7, 2.4); ax.text(9.55, 2.98, "збережена PipelineModel", fontsize=8.5, color="#444", fontstyle="italic")
plt.tight_layout(); plt.savefig(os.path.join(BASE, "img", "00_architecture.png"), dpi=160); plt.close()
