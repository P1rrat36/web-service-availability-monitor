# Web Service Availability Monitor

![CI](https://github.com/P1rrat36/web-service-availability-monitor/actions/workflows/ci.yml/badge.svg)

Система моніторингу доступності вебсервісів: періодичні HTTP-перевірки, автоматичне відкриття та закриття інцидентів недоступності, REST API з ролями користувачів, консольний інтерфейс і звіти. Курсовий проєкт з дисципліни «Python-програмування», тема 6.

## Архітектура

Код організовано шарами, напрямок залежностей контролюється інструментом import-linter у CI. Домен (`domain`) містить моделі та чисте правило відкриття інциденту і не залежить від жодного фреймворку. Над ним розташовані джерела даних (`sources`: асинхронні HTTP-перевірки з обмеженням паралелізму та повторними спробами) і сховище (`storage`: SQLAlchemy, Alembic, PostgreSQL). Сервісний шар (`services`) поєднує їх у транзакційні операції, а `api` (FastAPI) і `cli` (Typer) надають доступ до системи. Ключова операція, обробка результату перевірки з відкриттям або закриттям інциденту, виконується в одній транзакції з блокуванням рядка сервісу та є ідемпотентною. Обґрунтування рішень наведено в `docs/adr`, результати вимірювань продуктивності в `docs/perf.md`.

## Швидкий старт

Потрібні Docker та Docker Compose.

```bash
cp .env.example .env        # задати SECRET_KEY (openssl rand -hex 32)
docker compose up --build -d
docker compose run --rm api uptime-monitor create-user owner@example.com --role owner
```

API доступне на `http://127.0.0.1:8000`, інтерактивна документація на `/docs`. Міграції виконуються автоматично окремим сервісом, перевірки виконує сервіс `collector`.

## Локальна розробка

Потрібні Python 3.12 та uv.

```bash
uv sync
docker compose up -d db db-test
uv run uptime-monitor migrate
uv run uptime-monitor seed          # демо-дані: owner@example.com / demo-password
uv run uptime-monitor serve
uv run uptime-monitor collect --loop
```

Перевірки якості виконуються командою нижче, ті самі кроки запускає CI.

```bash
uv run ruff check . && uv run mypy && uv run lint-imports && uv run pytest
```

## Консольні команди

`migrate` застосовує міграції, `seed` наповнює порожню БД демонстраційними даними, `create-user` створює користувача, `collect` виконує один цикл перевірок (з ключем `--loop` працює безперервно), `report` виводить зведення доступності за період (з ключем `--json` у машиночитному форматі), `serve` запускає API.

## API

Автентифікація виконується через JWT-токен (`POST /auth/login`). Роль `viewer` має доступ до читання сервісів, перевірок та інцидентів і може підписуватися на сервіси. Роль `owner` додатково створює, змінює та видаляє власні сервіси та керує ролями користувачів. Списки використовують курсорну пагінацію та фільтри на сервері, помилки повертаються у форматі `application/problem+json`, кожен запит має заголовок `X-Correlation-ID`. Службові точки `/healthz` та `/readyz`.

## Резервні копії

```bash
./scripts/backup.sh
./scripts/verify_backup.sh backups/monitor-<мітка часу>.dump
```

## Розгортання

Для публічного розгортання з HTTPS у `.env` на сервері задаються `DOMAIN` і `COMPOSE_FILE=compose.yaml:compose.prod.yaml`, після чого достатньо `docker compose up -d --build`. Сертифікат отримує та оновлює Caddy автоматично, порти бази даних та API назовні не публікуються.