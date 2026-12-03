# NetVarta

Застосунок для Windows і macOS (Apple Silicon), який класифікує мережеві з'єднання моделлю Random Forest цього проєкту.
Tauri 2 (Rust) + Svelte 5; Docker, Kafka і Spark для роботи не потрібні.

| Шлях | Що це |
|---|---|
| `src-tauri/src/model.rs` | ліс Spark ML; матриця помилок на 847 683 тестових рядках збігається зі Spark |
| `src-tauri/src/flow.rs` | пакети → з'єднання → 69 ознак, як у CICFlowMeter 2017 |
| `src-tauri/src/pcap.rs`, `packet.rs` | захоплення через Npcap / libpcap, розбір заголовків |
| `src-tauri/src/demo.rs` | демо-сценарії з тестових з'єднань CIC-IDS2017 |
| `src-tauri/src/engine.rs` | сеанс: джерело → модель → події |
| `src/` | інтерфейс; `lib/logic.ts` – правила тривог |
| `tools/export_assets.py` | готує `src-tauri/assets` з моделі й тестових даних |

## Розробка
    npm ci
    npx tauri dev          # запуск
    npm test               # тести інтерфейсу
    cd src-tauri && cargo test --release
    npx tauri build        # інсталятор: src-tauri/target/release/bundle

Повна звірка зі Spark: `python app/tools/export_assets.py --dump-test test.bin`, далі
`NETVARTA_TEST_DUMP=test.bin cargo test --release -- --ignored`.

Інсталятори обох платформ збирає `.github/workflows/netvarta.yml`.

## Обмеження
Модель навчено на мережі 2017 року, тож на чужому трафіку можливі хибні тривоги й пропуски. Видно TCP і UDP цього
комп'ютера; вміст пакетів не читається. Застосунок попереджає, але не блокує.
