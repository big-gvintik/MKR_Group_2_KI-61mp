// Презентація МКР: node slides/make_slides.js  (потрібен pptxgenjs; числа беруться з results/*.json)
const path = require("path");
const fs = require("fs");
const pptxgen = require(process.env.PPTXGEN || "pptxgenjs");
const { applyTheme } = require(process.env.APPLY_THEME);

const ROOT = path.resolve(__dirname, "..");
const J = (f) => JSON.parse(fs.readFileSync(path.join(ROOT, "results", f), "utf8").replace(/NaN/g, "null"));
const D1 = J("01_data.json"), D2 = J("02_train.json"), D3 = J("03_streaming.json"), D4 = J("04_graph_anomaly.json");
const TEAM = JSON.parse(fs.readFileSync(path.join(ROOT, "docs", "team.json"), "utf8"));
const IMG = (f) => path.join(ROOT, "img", f);
const OUT = path.join(ROOT, "slides", "MKR_Group_2_KI-61mp_Презентація.pptx");

const nf = (x, d = 0) => Number(x).toLocaleString("uk-UA", { minimumFractionDigits: d, maximumFractionDigits: d }).replace(/ /g, " ");
const pc = (x, d = 1) => nf(100 * x, d) + " %";

const THEME = {
  name: "IDS Stream",
  headFontFace: "Cambria",
  bodyFontFace: "Calibri",
  colors: {
    dk1: "1B2333", lt1: "FFFFFF", dk2: "13213C", lt2: "EEF2F7",
    accent1: "D1495B", accent2: "2A9D8F", accent3: "E9A23B", accent4: "3D5A80", accent5: "8E44AD", accent6: "6C7A89",
    hlink: "3D5A80", folHlink: "6C7A89",
  },
};

const pres = new pptxgen();
pres.layout = "LAYOUT_WIDE"; // 13.33 x 7.5
pres.theme = { headFontFace: THEME.headFontFace, bodyFontFace: THEME.bodyFontFace };
pres.title = "Виявлення мережевих атак у потоці з'єднань";
pres.author = "КІ-61мп";
const C = pres.SchemeColor;
const W = 13.333, H = 7.5, M = 0.6;

pres.defineSlideMaster({
  title: "TITLE_DARK",
  background: { color: THEME.colors.dk2 },
  objects: [
    { placeholder: { options: { name: "title", type: "title", x: M, y: 2.0, w: W - 2 * M, h: 1.6, fontSize: 40, bold: true, color: C.background1, valign: "bottom", margin: 0 }, text: "" } },
    { placeholder: { options: { name: "body", type: "body", x: M, y: 3.8, w: W - 2 * M, h: 2.6, fontSize: 18, color: C.background2, valign: "top", margin: 0 }, text: "" } },
  ],
});
pres.defineSlideMaster({
  title: "CONTENT",
  background: { color: THEME.colors.lt1 },
  margin: [0.5, 0.6, 0.6, 0.6],
  objects: [
    { placeholder: { options: { name: "title", type: "title", x: M, y: 0.35, w: W - 2 * M, h: 0.85, fontSize: 30, bold: true, color: C.text2, valign: "middle", margin: 0 }, text: "" } },
    { text: { text: "МКР ОНМД · Виявлення мережевих атак у потоці з'єднань · КІ-61мп", options: { x: M, y: H - 0.42, w: 9, h: 0.3, fontSize: 10, color: C.accent6, margin: 0 } } },
  ],
  slideNumber: { x: W - M - 0.6, y: H - 0.42, w: 0.6, h: 0.3, fontSize: 10, color: C.accent6, align: "right" },
});

let sec = "";
function slide(master, section, title) {
  if (section !== sec) { pres.addSection({ title: section }); sec = section; }
  const s = pres.addSlide({ masterName: master, sectionTitle: section });
  if (title) s.addText(title, { placeholder: "title" });
  return s;
}
// картка з тонованим тлом
function card(s, x, y, w, h, head, body, color, name) {
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y, w, h, fill: { color: C.background2 }, line: { color: C.background2 }, rectRadius: 0.08, objectName: name + "_bg" });
  s.addShape(pres.shapes.OVAL, { x: x + 0.25, y: y + 0.28, w: 0.32, h: 0.32, fill: { color }, line: { color }, objectName: name + "_dot" });
  s.addText(head, { x: x + 0.7, y: y + 0.18, w: w - 0.9, h: 0.5, fontSize: 17, bold: true, color: C.text2, margin: 0, isTextBox: true, valign: "middle", objectName: name + "_head" });
  s.addText(body, { x: x + 0.25, y: y + 0.8, w: w - 0.5, h: h - 0.95, fontSize: 14, color: C.text1, margin: 0, isTextBox: true, valign: "top", paraSpaceAfter: 4, objectName: name + "_body" });
}
function stat(s, x, y, w, value, label, color, name) {
  s.addText(value, { x, y, w, h: 0.85, fontSize: 40, bold: true, color, margin: 0, isTextBox: true, fontFace: THEME.headFontFace, objectName: name + "_v" });
  s.addText(label, { x, y: y + 0.85, w, h: 0.6, fontSize: 13, color: C.text1, margin: 0, isTextBox: true, valign: "top", objectName: name + "_l" });
}
function bullets(items) {
  return items.map((t, i) => ({ text: t, options: { bullet: true, breakLine: i < items.length - 1 } }));
}
function picture(s, file, x, y, w, h, name) {
  // зберігаємо пропорції рисунка в межах рамки
  const sz = require("image-size")(fs.readFileSync(file));
  const r = Math.min(w / sz.width, h / sz.height);
  const pw = sz.width * r, ph = sz.height * r;
  s.addImage({ path: file, x: x + (w - pw) / 2, y: y + (h - ph) / 2, w: pw, h: ph, objectName: name, altText: name });
}

const sum = D2.summary; // [модель, acc, macroF1, wF1, recall, FPR, AUC, t]
const rf = D2.m_rf, gbt = D2.m_gbt;
const bench = D3.bench;
const bestBench = bench.reduce((a, b) => (b.rows_per_s > a.rows_per_s ? b : a));

// 1. Титул
{
  const s = slide("TITLE_DARK", "Вступ");
  s.addText("Виявлення мережевих атак у потоці з'єднань", { placeholder: "title" });
  s.addText([
    { text: "Міні-проєкт (МКР) з дисципліни «Обробка надвеликих масивів даних»", options: { breakLine: true } },
    { text: "Apache Spark · Structured Streaming · Kafka · Spark ML · GraphFrames", options: { breakLine: true, color: C.accent3 } },
    { text: " ", options: { breakLine: true } },
    { text: "Група КІ-61мп: " + TEAM.members.join(", "), options: { fontSize: 15 } },
  ], { placeholder: "body" });
  s.addNotes("Доповідач 1. Представити команду і тему: класифікація мережевих з'єднань як нормальних чи атакувальних у реальному часі на Spark.");
}

// 2. Постановка задачі
{
  const s = slide("CONTENT", "1. Постановка задачі", "Задача: розпізнати атаку, поки з'єднання ще в потоці");
  s.addText(bullets([
    "Вхід – потік мережевих з'єднань (flows): тривалість, кількість і розміри пакетів, TCP-прапорці, інтервали між пакетами",
    "Вихід – клас кожного з'єднання за кілька секунд після його появи: норма чи атака і тип атаки",
    "Бінарна задача: BENIGN / атака; багатокласова: 8 класів (DoS, DDoS, PortScan, BruteForce, WebAttack, Bot, Other)",
    "Метрики: macro-F1, recall атак, частка хибних тривог (FPR), затримка та пропускна здатність потоку",
  ]), { x: M, y: 1.45, w: 7.4, h: 4.6, fontSize: 16, color: C.text1, paraSpaceAfter: 10, valign: "top", isTextBox: true, margin: 0 });
  s.addText("Аспекти великих даних", { x: 8.5, y: 1.45, w: 4.2, h: 0.45, fontSize: 18, bold: true, color: C.text2, margin: 0, isTextBox: true });
  stat(s, 8.5, 2.0, 4.2, nf(D1.n_clean / 1e6, 2) + " млн", "з'єднань після очищення (" + nf(D1.csv_gb, 2) + " ГБ CSV)", C.accent1, "st1");
  stat(s, 8.5, 3.55, 4.2, "потік", "Kafka → Spark Structured Streaming, мікробатчі по 2 с", C.accent2, "st2");
  stat(s, 8.5, 5.1, 4.2, "Parquet", "колонкове зберігання, партиції за днями", C.accent4, "st3");
  s.addNotes("Доповідач 1. Пояснити, чому потік: атаку треба виявити під час неї, а не в нічному звіті. Аспекти великих даних: обсяг, потік, інфраструктура.");
}

// 3. Огляд існуючих рішень
{
  const s = slide("CONTENT", "2. Огляд існуючих рішень", "Огляд існуючих рішень");
  const cw = (W - 2 * M - 0.9) / 4;
  card(s, M, 1.45, cw, 3.6, "Сигнатурні IDS", "Snort, Suricata: правила-шаблони для пакетів.\n\n+ точні для відомих атак, працюють у реальному часі\n− не бачать нових атак, правила пишуть вручну", C.accent1, "c1");
  card(s, M + (cw + 0.3), 1.45, cw, 3.6, "Аналіз потоків + ML", "Zeek, CICFlowMeter рахують ознаки з'єднань, далі класифікатор.\n\n+ узагальнює на варіації атак\n− потребує розмічених даних", C.accent2, "c2");
  card(s, M + 2 * (cw + 0.3), 1.45, cw, 3.6, "Дослідження CIC-IDS2017", "Sharafaldin et al. [1]: 7 алгоритмів, найкращі ID3 і RF, зважений F1 ≈ 0,97–0,98.\n\n− зважені метрики ховають рідкісні класи; Engelen et al. [3]: помилки побудови flow і розмітки", C.accent3, "c3");
  card(s, M + 3 * (cw + 0.3), 1.45, cw, 3.6, "Потокові платформи", "Kafka – транспорт; Spark Structured Streaming, Flink – обробка.\n\nОбрали Spark: та сама модель Spark ML працює і в пакеті, і в потоці", C.accent4, "c4");
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: M, y: 5.35, w: W - 2 * M, h: 1.15, fill: { color: C.text2 }, line: { color: C.text2 }, rectRadius: 0.08, objectName: "niche_bg" });
  s.addText([{ text: "Наша ніша: ", options: { bold: true, color: C.accent3 } }, { text: "ML-класифікатор на ознаках з'єднань + Spark Structured Streaming, чесні метрики на незбалансованих даних, графовий аналіз і пошук аномалій як доповнення", options: { color: C.background1 } }],
    { x: M + 0.3, y: 5.35, w: W - 2 * M - 0.6, h: 1.15, fontSize: 16, valign: "middle", margin: 0, isTextBox: true, objectName: "niche_txt" });
  s.addNotes("Доповідач 1. Пройти чотири групи рішень і показати нашу нішу: ML на ознаках з'єднань + потокова обробка Spark, чесні метрики на незбалансованих даних.");
}

// 4. Дані
{
  const s = slide("CONTENT", "3. Дані", "CIC-IDS2017: 5 днів реального трафіку з атаками");
  picture(s, IMG("01_class_distribution.png"), M, 1.35, 8.6, 3.2, "pic_classes");
  s.addText(bullets([
    "Canadian Institute for Cybersecurity, 03–07.07.2017; " + nf(D1.n_raw) + " рядків, 84 ознаки CICFlowMeter + IP, порти, час",
    "Норма – " + pc(D1.class_counts.BENIGN / D1.n_clean) + ", найрідкісніші класи – десятки записів: сильний дисбаланс",
    "Атаки мають «розклад»: DoS у середу, Web-атаки в четвер, PortScan і DDoS у п'ятницю",
  ]), { x: M, y: 4.75, w: 8.6, h: 2.0, fontSize: 15, color: C.text1, paraSpaceAfter: 6, valign: "top", isTextBox: true, margin: 0 });
  const rows = [["Клас", "З'єднань"]].concat(Object.entries(D1.class_counts).map(([k, v]) => [k, nf(v)]));
  s.addTable(rows.map((r, i) => r.map((c) => ({ text: c, options: { bold: i === 0, color: i === 0 ? C.background1 : C.text1, fill: { color: i === 0 ? C.text2 : (i % 2 ? C.background1 : C.background2) } } }))),
    { x: 9.6, y: 1.45, w: 3.1, colW: [1.6, 1.5], fontSize: 13, rowH: 0.42, border: { type: "none" }, align: "left", margin: 0.06, objectName: "tbl_classes" });
  s.addNotes("Доповідач 2. Пояснити графік: ліворуч – кількість з'єднань кожного класу в логарифмічній шкалі, праворуч – склад трафіку за днями.");
}

// 5. Підготовка даних
{
  const s = slide("CONTENT", "3. Дані", "Підготовка: CSV 1,1 ГБ → Parquet із партиціями");
  const steps = [
    ["Читання", nf(D1.n_files) + " CSV, усе як рядки, snake_case-назви"],
    ["Очищення", "−" + nf(D1.n_raw - D1.n_nonempty) + " порожніх, −" + nf(D1.n_bad) + " з Inf/NaN, −" + nf(D1.n_dup) + " дублікатів"],
    ["Ознаки", "−" + D1.n_const + " константних → " + D1.n_features + " числових ознак"],
    ["Мітки", "15 міток → 8 класів, виправлено кодування «–» у Web Attack"],
    ["Parquet", "partitionBy(day): " + nf(D1.pq_mb) + " МБ замість " + nf(D1.csv_mb) + " МБ"],
  ];
  steps.forEach(([h, t], i) => {
    const y = 1.45 + i * 1.0;
    s.addShape(pres.shapes.OVAL, { x: M, y: y + 0.08, w: 0.6, h: 0.6, fill: { color: C.accent4 }, line: { color: C.accent4 }, objectName: "n" + i });
    s.addText(String(i + 1), { x: M, y: y + 0.08, w: 0.6, h: 0.6, fontSize: 18, bold: true, color: C.background1, align: "center", valign: "middle", margin: 0, isTextBox: true, objectName: "nt" + i });
    s.addText([{ text: h + "  ", options: { bold: true, color: C.text2 } }, { text: t, options: { color: C.text1 } }],
      { x: M + 0.8, y, w: 5.6, h: 0.76, fontSize: 15, valign: "middle", margin: 0, isTextBox: true, objectName: "st" + i });
  });
  picture(s, IMG("01_csv_vs_parquet.png"), 7.2, 1.5, 5.5, 3.4, "pic_pq");
  s.addText("Агрегація за міткою: CSV " + nf(D1.t_csv_group, 1) + " с → Parquet " + nf(D1.t_pq_group, 1) + " с. Фільтр по дню читає лише одну партицію.",
    { x: 7.2, y: 5.1, w: 5.5, h: 1.0, fontSize: 14, italic: true, color: C.text1, margin: 0, isTextBox: true });
  s.addNotes("Доповідач 2. Кроки очищення і чому Parquet: колонкове стиснення, статистики блоків, partition pruning.");
}

// 6. Архітектура
{
  const s = slide("CONTENT", "4. Методи", "Архітектура: модель вчиться офлайн, працює в потоці");
  picture(s, IMG("00_architecture.png"), M, 1.3, W - 2 * M, 4.9, "pic_arch");
  s.addText("Одна й та сама PipelineModel (VectorAssembler + Random Forest) застосовується і до тестової вибірки, і до потоку з Kafka – без переписування коду.",
    { x: M, y: 6.3, w: W - 2 * M, h: 0.55, fontSize: 14, italic: true, color: C.text1, margin: 0, isTextBox: true });
  s.addNotes("Доповідач 2. Верхній ряд – пакетне навчання, нижній – потік. Модель зберігається на диск і завантажується потоковим застосунком.");
}

// 7. Методи ML
{
  const s = slide("CONTENT", "4. Методи", "Моделі та боротьба з дисбалансом");
  const cw = (W - 2 * M - 0.6) / 3;
  card(s, M, 1.45, cw, 2.1, "Logistic Regression", "Базова лінійна модель, multinomial;\nознаки масштабує StandardScaler", C.accent6, "m1");
  card(s, M + cw + 0.3, 1.45, cw, 2.1, "Random Forest", "Основна модель, 8 класів.\nCrossValidator K=3: numTrees × maxDepth, критерій – macro-F1", C.accent2, "m2");
  card(s, M + 2 * (cw + 0.3), 1.45, cw, 2.1, "GBT", "Бустинг дерев для бінарної задачі «норма / атака», порівняння ROC AUC", C.accent3, "m3");
  s.addText("Дисбаланс", { x: M, y: 3.95, w: 5, h: 0.45, fontSize: 18, bold: true, color: C.text2, margin: 0, isTextBox: true });
  s.addText(bullets([
    "Випадковий поділ 70/30 за rand(seed=17), пропорції класів – приблизно; test «програється» як потік",
    "Undersampling: у train лише 20 % BENIGN → " + nf(D2.n_train) + " з'єднань замість " + nf(D2.n_train_full),
    "Ваги класів w = √(N / K·n_c) у межах [0,5; 50]; macro-F1 замість accuracy",
  ]), { x: M, y: 4.5, w: W - 2 * M, h: 2.2, fontSize: 16, color: C.text1, paraSpaceAfter: 8, valign: "top", isTextBox: true, margin: 0 });
  s.addNotes("Доповідач 2. Чому три моделі і як боремося з дисбалансом. Macro-F1 рахуємо власним Evaluator, бо в Spark його немає.");
}

// 8. Результати моделей
{
  const s = slide("CONTENT", "5. Результати", "Random Forest – найкраща модель: macro-F1 " + nf(rf.macro_f1, 3));
  const hdr = ["Модель", "Accuracy", "Macro-F1", "Recall атак", "FPR", "ROC AUC"];
  const rows = [hdr].concat(sum.map((r) => [r[0], nf(r[1], 4), r[2] === null || isNaN(r[2]) ? "–" : nf(r[2], 3), nf(r[4], 4), pc(r[5], 2), nf(r[6], 4)]));
  s.addTable(rows.map((r, i) => r.map((c, j) => ({ text: String(c), options: { bold: i === 0 || (i === 2 && j > 0), color: i === 0 ? C.background1 : C.text1, fill: { color: i === 0 ? C.text2 : (i === 2 ? "E3F2EF" : C.background1) }, align: j ? "center" : "left" } }))),
    { x: M, y: 1.45, w: 6.6, colW: [2.2, 0.85, 0.85, 0.95, 0.85, 0.9], fontSize: 12, rowH: 0.5, border: { type: "solid", color: "D5DCE6", pt: 0.5 }, margin: 0.05, objectName: "tbl_models" });
  picture(s, IMG("02_f1_per_class.png"), 7.4, 1.4, 5.3, 2.4, "pic_f1");
  s.addText(bullets([
    "Тест: " + nf(D2.n_test) + " з'єднань; RF виявляє " + pc(rf.attack_recall, 2) + " атак при " + pc(rf.fpr, 2) + " хибних тривог",
    "CV обрав numTrees = " + D2.cv_best[0] + ", maxDepth = " + D2.cv_best[1],
    "Найважчі класи – рідкісні: WebAttack, Bot, Other (десятки–сотні прикладів)",
    "Train і test – з тих самих 5 днів: оцінка може бути оптимістичною",
  ]), { x: M, y: 4.0, w: 6.6, h: 2.6, fontSize: 15, color: C.text1, paraSpaceAfter: 6, valign: "top", isTextBox: true, margin: 0 });
  picture(s, IMG("02_feature_importance.png"), 7.4, 3.95, 5.3, 2.9, "pic_imp");
  s.addNotes("Доповідач 3. Таблиця: RF – найкраща багатокласова модель. Accuracy висока у всіх через 80 % норми, тому дивимось macro-F1 і FPR. Графік F1 по класах і важливість ознак.");
}

// 9. Матриця + ROC
{
  const s = slide("CONTENT", "5. Результати", "Де модель помиляється");
  picture(s, IMG("02_confusion_rf.png"), M, 1.3, 6.2, 5.4, "pic_cm");
  picture(s, IMG("02_roc.png"), 7.0, 1.3, 5.7, 4.3, "pic_roc");
  s.addText("ROC в логарифмічній шкалі FPR: на рівні 0,1 % хибних тривог RF і GBT уже ловлять майже всі атаки. AUC: RF " + nf(D2.auc.rf, 4) + ", GBT " + nf(D2.auc.gbt, 4) + ", LR " + nf(D2.auc.lr, 4) + ".",
    { x: 7.0, y: 5.7, w: 5.7, h: 1.1, fontSize: 14, italic: true, color: C.text1, margin: 0, isTextBox: true });
  s.addNotes("Доповідач 3. Матриця нормована по рядках: діагональ – recall кожного класу. Пояснити основні плутанини (WebAttack-підтипи, Bot з нормою).");
}

// 10. Потік наживо
{
  const s = slide("CONTENT", "5. Результати", "Повний потік Kafka → Spark → тривоги: ≈ " + nf(D3.lat_median / 1000, 1) + " с");
  picture(s, IMG("03_stream_live.png"), M, 1.3, 7.6, 5.6, "pic_live");
  stat(s, 8.6, 1.5, 4.1, nf(D3.live_sent), "з'єднань надіслано producer'ом (" + nf(D3.live_rate) + "/с)", C.accent4, "l1");
  stat(s, 8.6, 3.05, 4.1, nf(D3.lat_median / 1000, 1) + " с", "медіана середніх затримок мікробатчів (95-й перцентиль – " + nf(D3.lat_p95 / 1000, 1) + " с), від відправлення готового flow", C.accent1, "l2");
  stat(s, 8.6, 4.6, 4.1, pc(D3.live_acc, 2), "збіг класу з міткою в потоці; тривог: " + nf(D3.live_alerts), C.accent2, "l3");
  s.addText("Вікна 10 с за event_time, watermark 20 с; foreachBatch – at-least-once", { x: 8.6, y: 6.2, w: 4.1, h: 0.5, fontSize: 13, italic: true, color: C.text1, margin: 0, isTextBox: true });
  s.addNotes("Доповідач 3. Верхній графік – тривоги за типами у вікнах 10 с: видно сплески атак у хронології тижня. Середній – накопичено надіслано/оброблено: обробка встигає. Нижній – середня затримка мікробатчів (не окремих повідомлень); час формування flow у CICFlowMeter не входить.");
}

// 11. Швидкодія
{
  const s = slide("CONTENT", "5. Результати", "Тест класифікації: кеш мікробатчу дає більше за ядра");
  s.addChart(pres.charts.BAR, [{ name: "тис. з'єднань/с", labels: bench.map((b) => "local[" + b.cores + "]"), values: bench.map((b) => +(b.rows_per_s / 1000).toFixed(1)) }], {
    x: M, y: 1.4, w: 6.8, h: 5.2, barDir: "col", chartColors: [THEME.colors.accent4], showValue: true, dataLabelPosition: "outEnd", dataLabelFontSize: 14, dataLabelFormatCode: "0.0",
    dataLabelFontFace: "+mn-lt", catAxisLabelFontFace: "+mn-lt", valAxisLabelFontFace: "+mn-lt", catAxisLabelFontSize: 14, valAxisLabelFontSize: 12,
    catAxisLabelColor: THEME.colors.dk1, valAxisLabelColor: THEME.colors.accent6, valGridLine: { color: "E2E8F0", size: 0.5 }, catGridLine: { style: "none" },
    showLegend: false, showTitle: true, title: "Тест Kafka → класифікація без збереження (noop), тис. з'єднань/с", titleFontSize: 14, titleFontFace: "+mn-lt", titleColor: THEME.colors.dk2,
    valAxisTitle: "тис./с", showValAxisTitle: false, objectName: "chart_bench",
  });
  stat(s, 8.0, 1.6, 4.7, "×" + nf(bestBench.speedup, 1), "прискорення local[" + bestBench.cores + "] відносно local[1]", C.accent2, "b1");
  stat(s, 8.0, 3.2, 4.7, nf(bestBench.rows_per_s) + "/с", "з'єднань/с при " + bestBench.cores + " ядрах – лише етап класифікації; повний конвеєр перевірено на ≈ " + nf(D3.live_rate) + "/с", C.accent4, "b2");
  stat(s, 8.0, 4.8, 4.7, "×" + nf(bench.find((b) => b.cores === 4).rows_per_s / D3.bench_naive, 1), "швидше, ніж модель прямо на потоці без кешування мікробатчу (4 ядра)", C.accent1, "b3");
  s.addNotes("Доповідач 4. Прискорення слабке: топік має 4 партиції (не більше 4 паралельних задач читання) і кожен мікробатч має фіксовані накладні витрати. Сірий стовпчик – модель прямо на потоці без кешування мікробатчу.");
}

// 12. Графовий аналіз
{
  const s = slide("CONTENT", "5. Результати", "Граф IP-адрес (GraphFrames): хто сканує і кого атакують");
  picture(s, IMG("04_graph.png"), M, 1.3, 6.9, 2.6, "pic_graph");
  picture(s, IMG("04_portscan_timeline.png"), M, 4.0, 6.9, 2.6, "pic_tl");
  s.addText(bullets([
    "П'ятниця: " + nf(D4.n_vertices) + " IP-вершин, " + nf(D4.n_edges) + " ребер src→dst",
    "192.168.10.50 – жертва: " + nf(D4.top_in[0][2]) + " вхідних з'єднань лише від " + D4.top_in[0][1] + " джерел",
    "172.16.0.1 (NAT атакувальника): " + nf(D4.top_out[0][2]) + " вихідних з'єднань лише до " + D4.top_out[0][1] + " вузлів",
    "Робочі станції мають тисячі сусідів, але помірну інтенсивність",
    "Правило «≥ " + D4.rule_th + " різних портів призначення/хв від одного IP»: recall PortScan " + pc(D4.rule_recall, 1) + ", precision " + pc(D4.rule_precision, 1),
  ]), { x: 7.8, y: 1.45, w: 4.9, h: 5.2, fontSize: 14, color: C.text1, paraSpaceAfter: 8, valign: "top", isTextBox: true, margin: 0 });
  s.addNotes("Доповідач 4. Граф будуємо як у ЛР2. Пояснити, чому правило на графі доповнює ML: воно бачить поведінку вузла за хвилину, а не окреме з'єднання.");
}

// 13. KMeans
{
  const s = slide("CONTENT", "5. Результати", "KMeans: детектор аномалій без міток атак");
  picture(s, IMG("04_kmeans_anomaly.png"), M, 1.3, W - 2 * M, 3.4, "pic_km");
  const det = D4.km_detect;
  s.addText(bullets([
    "Навчання лише на нормальному трафіку (k = " + D4.km_k + "), log1p + StandardScaler; оцінка – відстань до найближчого центроїда",
    "ROC AUC відстані = " + nf(D4.km_auc, 2) + ", але при порозі p99 норми позначено лише " + pc(det.DoS[1], 0) + " DoS і " + pc(det.Other[1], 0) + " рідкісного класу Other",
    "PortScan, DDoS, BruteForce – короткі з'єднання, схожі на норму: цей детектор з цими ознаками й порогами їх майже не виявляє",
    "Висновок: KMeans виявляє незвичні з'єднання й доповнює класифікатор, але не замінює його",
  ]), { x: M, y: 4.9, w: W - 2 * M, h: 1.9, fontSize: 15, color: C.text1, paraSpaceAfter: 5, valign: "top", isTextBox: true, margin: 0 });
  s.addNotes("Доповідач 4. Як у ЛР3: кластеризація як пошук аномалій. Ліворуч метод ліктя, посередині розподіли відстаней, праворуч частка виявлених по класах.");
}

// 14. Висновки
{
  const s = slide("TITLE_DARK", "Висновки", null);
  s.addText("Висновки", { placeholder: "title" });
  s.addText(bullets([
    "Побудовано повний конвеєр: CSV → Parquet → Spark ML → Kafka → Structured Streaming → тривоги",
    "Random Forest: macro-F1 " + nf(rf.macro_f1, 3) + ", recall атак " + pc(rf.attack_recall, 1) + ", FPR " + pc(rf.fpr, 2),
    "Повний потік (≈ " + nf(D3.live_rate) + "/с): медіана серед. затримок мікробатчів " + nf(D3.lat_median / 1000, 1) + " с; етап класифікації – до " + nf(bestBench.rows_per_s) + "/с",
    "Графовий аналіз виявляє жертву, джерело та сканування; KMeans – лише незвичні з'єднання",
    "Обмеження: train/test з тих самих днів, локальний Spark; далі – UNSW-NB15, кластер, тест запізнілих подій",
  ]), { placeholder: "body", fontSize: 17, paraSpaceAfter: 8 });
  s.addNotes("Доповідач 4. Підсумувати і запросити запитання.");
}

(async () => {
  await pres.writeFile({ fileName: OUT });
  await applyTheme(OUT, THEME);
  console.log("OK", OUT);
})();
