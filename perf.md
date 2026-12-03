# Базові виміри продуктивності (до оптимізацій)

## Обсяг тестових даних
Генерація виконана через `scripts/perf_data.py` на базі `monitor_bench` за `12.7s`:

* `services`: `1000` рядків, розмір `304 kB`
* `checks`: `1000000` рядків, розмір `135 MB`
* `incidents`: `20020` рядків, розмір `1520 kB`

## Файли базових вимірів
* План запитів: `docs/perf/explain_before.txt` (`scripts/perf_explain.py`)
* Запис перевірки: `docs/perf/record_check_before.txt` (`scripts/perf_record_check.py`)
* Профілювання: `docs/perf/profile.txt` (`scripts/perf_profile.py`)
* Споживання пам'яті: `docs/perf/memory.txt` (`scripts/perf_memory.py`)

## Обмеження вимірювань
* База даних PostgreSQL (`monitor_bench`) працює локально на macOS у Docker Desktop (у віртуальній машині), тому абсолютні показники затримки та пропускної здатності відрізняються від продакшн-середовища.
* Під час прогону не запускалися важкі фонові чи паралельні задачі для коректності порівняння «до / після».