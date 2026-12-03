# МКР ОНМД: Виявлення мережевих атак у потоці з'єднань

Міні-проєкт з дисципліни «Обробка надвеликих масивів даних», Group 2, група КІ-61мп, 4 учасники (роботу виконано спільно, без поділу на ролі), seed = 17.

**Задача.** Класифікувати мережеві з'єднання (норма / атака і тип атаки) у потоці в реальному часі.
**Аспекти великих даних:** обсяг (CIC-IDS2017, ≈ 2,8 млн з'єднань, 1,2 ГБ CSV), колонкове зберігання з
партиціюванням (Parquet), **потокові дані** (Kafka + Spark Structured Streaming), локальне паралельне виконання Spark
(local-режим, один контейнер Docker; багатовузловий кластер не розгортався).

## Структура
| Шлях | Що це |
|---|---|
| `notebooks/01_data_eda.ipynb` | очищення CSV → Parquet (partitionBy day), EDA |
| `notebooks/02_train.ipynb` | Spark ML Pipeline: LR, Random Forest (+CrossValidator), GBT; метрики; збереження моделі |
| `notebooks/03_streaming.ipynb` | Structured Streaming: файлове джерело, Kafka наживо, вікна + watermark, навантажувальний тест |
| `notebooks/04_graph_anomaly.ipynb` | GraphFrames (ступені, PageRank, правило сканування портів), KMeans-детектор аномалій |
| `src/common.py` | шляхи, укрупнення міток, SparkSession |
| `src/producer.py` | «програвання» тестових з'єднань у Kafka або у каталог JSON |
| `src/stream_app.py` | потоковий застосунок (тривоги → Parquet, вікна 10 с) |
| `demo/stream_sample.parquet` | 30 181 з'єднань (кожне 8-ме з потокової вибірки) для швидкого демо без повних даних |
| `img/`, `results/` | графіки та числові результати всіх ноутбуків |
| `slides/` | презентація |
| `MKR_Group_2_KI-61mp.docx/.pdf` | звіт (ДСТУ 3008:2015) |

Дані (`data/`) у Git не зберігаються (їх створює ноутбук 01); навчена модель `models/ids_rf_pipeline` (2,6 МБ) є в
репозиторії, а разом з `demo/stream_sample.parquet` потокове демо запускається без завантаження датасету й перенавчання.

## Основні результати
| Що | Результат |
|---|---|
| Дані | 2 827 677 з'єднань після очищення, 8 класів, Parquet 353 МБ замість 1,15 ГБ CSV |
| Random Forest (80 дерев, глибина 16) | macro-F1 0.931, recall атак 99.89 %, FPR 0.34 %, ROC AUC 0.9998 (випадковий поділ 70/30 у межах тих самих 5 днів – оцінка може бути оптимістичною) |
| Повний потоковий конвеєр (Kafka → модель → Parquet + вікна) | перевірено на потоці ≈ 2 332 з'єднань/с; медіана середніх затримок мікробатчів 3.23 с, 95-й перцентиль 4.97 с (від відправлення готового flow) |
| Навантажувальний тест Kafka → класифікація (без збереження результатів, noop) | до 13 599 з'єднань/с на 4 ядрах; кешування мікробатчу у foreachBatch дає ×4,0 |
| GraphFrames | правило «≥ 100 портів/хв» – recall PortScan 99.8 %, precision 83.1 % |
| KMeans (без міток) | ROC AUC 0.89; виявляє лише нетипові з'єднання |


## Запуск
1. Завантажити CIC-IDS2017 *GeneratedLabelledFlows* (TrafficLabelling, 8 CSV) з https://www.unb.ca/cic/datasets/ids-2017.html
   (дзеркало: Hugging Face `bencorn/CICIDS2017`, файл `csvs/GeneratedLabelledFlows.zip`) і розпакувати у `data/raw/csv/`.
2. `docker compose up -d --build` – піднімає Kafka (KRaft, один брокер) і Jupyter з PySpark 3.5 (Java 17).
   Jupyter: http://localhost:8888, токен – у `docker logs mkr-spark`.
3. Виконати ноутбуки по черзі (01 → 02 → 03/04), наприклад:
   `docker exec -w /home/jovyan/work/notebooks mkr-spark jupyter nbconvert --to notebook --execute --inplace 01_data_eda.ipynb`

## Швидке демо (без датасету, ≈ 2 хв)
1. `docker compose up -d --build`
2. Термінал 1 – обробник: `docker exec -it mkr-spark python src/stream_app.py --source kafka --console`
   (дочекатися рядка «Потік запущено»).
3. Термінал 2 – producer: `docker exec -it mkr-spark python src/producer.py --mode kafka --rate 1000`
   (без `data/parquet/stream_sample` бере `demo/stream_sample.parquet`, 30 181 з'єднань ≈ 30 с).
4. Що показати: кожні ~2 с у терміналі 1 з'являється рядок `[batch N] з'єднань …, тривог …, затримка … мс` і таблиця
   найчастіших тривог. Оскільки вибірка впорядкована за часом, типи атак змінюються як у тижні CIC-IDS2017:
   BruteForce → DoS → WebAttack → PortScan/DDoS/Bot, майже всі від 172.16.0.1 до 192.168.10.50; Bot – від робочих
   станцій 192.168.10.x до 205.174.165.73. Затримка – кілька секунд.
5. Резерв: файлове джерело без Kafka – `stream_app.py --source files --console` і `producer.py --mode files`.

Обмеження демо: `foreachBatch` має гарантію at-least-once – після збою мікробатч може бути записаний у Parquet повторно
(дублікати тривог), втрати повідомлень немає, бо офсети Kafka фіксуються в checkpoint.

Ноутбуки зберігаються також як percent-скрипти (`notebooks/*.py`); `src/py2nb.py` перетворює їх на `.ipynb`.
