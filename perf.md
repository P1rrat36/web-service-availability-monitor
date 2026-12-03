# Базові виміри продуктивності (до оптимізацій)

## Середовище та тестові дані
* СУБД: PostgreSQL 16.16 (`aarch64-unknown-linux-musl`), база `monitor_bench`.
* Генерація виконана через `scripts/perf_data.py` за `12.7s`:
  * `services`: `1000` рядків (`304 kB`)
  * `checks`: `1000000` рядків (`135 MB`)
  * `incidents`: `20020` рядків (`1520 kB`)

## Плани запитів (`docs/perf/explain_before.txt`)
* `Q1a` last_checked_at (`GROUP BY` over all checks): `62.557 ms`
* `Q1b` last_checked_at (per-service index probe): `3.282 ms`
* `Q2` recent checks of one service: `0.025 ms`
* `Q3` open incident of one service: `0.014 ms`
* `Q4` incident list, first page: `2.191 ms`
* `Q5` incident list of one service: `0.979 ms`
* `Q6` report aggregate, last 15 minutes: `20.324 ms`

## Запис перевірки (`docs/perf/record_check_before.txt`)
* SQL statements per `record_check`: `4.0`
* `warm-up`: `261 ops/s` (`p50=3.55 ms`, `p95=5.50 ms`, `max=15.11 ms`)
* `sequential, distinct services`: `290 ops/s` (`p50=3.14 ms`, `p95=5.30 ms`, `max=23.97 ms`)
* `8 threads, distinct services`: `724 ops/s` (`p50=10.06 ms`, `p95=14.10 ms`, `max=141.78 ms`)
* `8 threads, one service (row lock)`: `381 ops/s` (`p50=18.26 ms`, `p95=36.42 ms`, `max=96.63 ms`)

## Профілювання та пам'ять
* Профілювання (`docs/perf/profile.txt`): `499` викликів `record_check` за `2.334 s` (`1306941` викликів функцій); ключові витрати часу припадають на очікування відповіді/з'єднання (`connection.py:479(wait)`) та методи репозиторіїв (`get_for_update`, `add_if_absent`, `recent`, `get_open`).
* Пам'ять (`docs/perf/memory.txt`):
  * `n=1000`: eager `1.53 MiB` (`0.03 s`) vs lazy `0.16 MiB` (`0.03 s`)
  * `n=10000`: eager `15.54 MiB` (`0.31 s`) vs lazy `0.16 MiB` (`0.28 s`)
  * `n=50000`: eager `76.74 MiB` (`1.74 s`) vs lazy `0.16 MiB` (`1.39 s`)

## Обмеження вимірювань
* PostgreSQL (`monitor_bench`) працює локально на macOS у Docker Desktop (у віртуальній машині), тому абсолютні показники затримки та пропускної здатності відрізняються від продакшн-середовища.
* Під час прогону не запускалися важкі фонові чи паралельні задачі для коректності порівняння «до / після».