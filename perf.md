# Виміри продуктивності та оптимізація запитів

## Середовище та тестові дані
* СУБД: PostgreSQL 16.16 (`aarch64-unknown-linux-musl`), база `monitor_bench`.
* Генерація виконана через `scripts/perf_data.py` за `12.7s`:
  * `services`: `1000` рядків (`304 kB`)
  * `checks`: `1000000` рядків (`135 MB`)
  * `incidents`: `20020` рядків (`1520 kB`)

## Впроваджені оптимізації
1. **Переписано `CheckRepository.last_checked_at`** (`src/uptime_monitor/storage/repositories.py`): замість повного групування `GROUP BY service_id` по всій таблиці `checks` виконується послідовний індексний пошук останньої перевірки для кожного активного сервісу (`Index Only Scan Backward using uq_checks_service_id_checked_at`).
2. **Додано індекси в БД** (`src/uptime_monitor/storage/models.py`, міграція `23504c1aa758`):
   * `ix_checks_checked_at` (`checks.checked_at`) — для швидкої вибірки за вузькими часовими вікнами у звітах.
   * `ix_incidents_opened_at_id` (`incidents.opened_at`, `incidents.id`) — для кейсет-пагінації списку всіх інцидентів (`ORDER BY opened_at DESC, id DESC`) без повного сортування таблиці.
   * `ix_incidents_service_id_opened_at` (`incidents.service_id`, `incidents.opened_at`, `incidents.id`) — для пагінації інцидентів конкретного сервісу.

## Порівняння планів запитів (`EXPLAIN ANALYZE`)
Артефакти: `docs/perf/explain_before.txt` та `docs/perf/explain_after.txt`.

| Запит | Опис | До (`ms`) | Після (`ms`) | Зміна / план виконання |
| :--- | :--- | ---: | ---: | :--- |
| `Q1a` | `last_checked_at`: `GROUP BY` по всіх `checks` (старий підхід) | `62.557` | `59.154` | ~1.06× (`Parallel Seq Scan` + `Sort`) |
| `Q1b` | `last_checked_at`: per-service index probe (новий підхід) | `3.282` | `3.529` | ~18× швидше за `Q1a` (`Index Only Scan Backward`, `Heap Fetches: 0`) |
| `Q2` | Останні 3 перевірки сервісу (`record_check` hot path) | `0.025` | `0.023` | ~1.09× (`Index Scan Backward using uq_checks_service_id_checked_at`) |
| `Q3` | Відкритий інцидент сервісу | `0.014` | `0.015` | Стабільно (`Index Scan using uq_incidents_one_open_per_service`) |
| `Q4` | Список інцидентів, перша сторінка (`LIMIT 51`) | `2.191` | `0.028` | **~78× швидше** (`Seq Scan` + `Sort` $\rightarrow$ `Index Scan Backward using ix_incidents_opened_at_id`) |
| `Q5` | Список інцидентів одного сервісу (`LIMIT 51`) | `0.979` | `0.017` | **~57× швидше** (`Seq Scan` + `Sort` $\rightarrow$ `Index Scan Backward using ix_incidents_service_id_opened_at`) |
| `Q6` | Агрегація звіту за останні 15 хвилин | `20.324` | `0.029` | **~700× швидше** (`Parallel Seq Scan` $\rightarrow$ `Index Scan using ix_checks_checked_at`) |

## Навантажувальний тест `record_check`
Артефакти: `docs/perf/record_check_before.txt` та `docs/perf/record_check_after.txt` (`4.0` SQL-запити на один виклик `record_check`).

| Режим прогону | До (`ops/s`) | До (`p50` / `p95` / `max`, ms) | Після (`ops/s`) | Після (`p50` / `p95` / `max`, ms) |
| :--- | ---: | :--- | ---: | :--- |
| `warm-up` | `261` | `3.55` / `5.50` / `15.11` | `277` | `3.48` / `4.77` / `16.11` |
| `sequential, distinct services` | `290` | `3.14` / `5.30` / `23.97` | `208` | `4.76` / `6.72` / `40.00` |
| `8 threads, distinct services` | `724` | `10.06` / `14.10` / `141.78` | `694` | `11.11` / `15.24` / `51.14` |
| `8 threads, one service (row lock)` | `381` | `18.26` / `36.42` / `96.63` | `403` | `18.98` / `24.19` / `70.72` |

## Профілювання та споживання пам'яті (базові виміри)
* **Профілювання (`docs/perf/profile.txt`):** `499` викликів `record_check` виконано за `2.334 s` (`1306941` викликів функцій). Основний час припадає на мережеве очікування драйвера (`connection.py:479(wait)` — `1.270 s` власного часу / `1.445 s` сукупного) та запити репозиторіїв (`get_for_update`, `add_if_absent`, `recent`, `get_open`).
* **Пам'ять (`docs/perf/memory.txt`, потокова вибірка `iter_active` проти повної матеріалізації):**
  * `n=1000`: eager `1.53 MiB` (`0.03 s`) vs lazy `0.16 MiB` (`0.03 s`)
  * `n=10000`: eager `15.54 MiB` (`0.31 s`) vs lazy `0.16 MiB` (`0.28 s`)
  * `n=50000`: eager `76.74 MiB` (`1.74 s`) vs lazy `0.16 MiB` (`1.39 s`)

## Обмеження вимірювань
* PostgreSQL (`monitor_bench`) працює локально на macOS у Docker Desktop (у віртуальній машині), тому абсолютні показники затримки та пропускної здатності відрізняються від продакшн-середовища, а між окремими прогонами можливі невеликі коливання I/O ВМ (помітно на однопотоковому тесті `record_check`, де додавання індексу `ix_checks_checked_at` також трохи збільшує вартість `INSERT`).
* Під час прогону не запускалися важкі фонові чи паралельні задачі для коректності порівняння «до / після».