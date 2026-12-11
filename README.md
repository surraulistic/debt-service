# debt-service

Бэкенд сервиса личного учета долгов "Ladno".

## Стек

- Python 3.12+
- FastAPI
- PostgreSQL 16+
- SQLAlchemy 2.0 + Alembic

## Локальный запуск

Понадобятся Python 3.12+, `uv` и Docker с Compose. Команды выполняются из корня репозитория.

```bash
cp .env.example .env
docker compose up -d --wait db
uv sync --locked
uv run --locked uvicorn app.main:app --reload
```

Проверка приложения после запуска:

```bash
curl -fsS http://127.0.0.1:8000/health
```

Ожидаемый ответ — `{"status":"ok"}`. Swagger UI запускаемого приложения доступен по адресу `http://127.0.0.1:8000/docs`.

| Переменная | Значение в `.env.example` | Назначение |
| --- | --- | --- |
| `POSTGRES_HOST` | `127.0.0.1` | Хост базы для приложения |
| `POSTGRES_PORT` | `5433` | Порт базы на локальной машине |
| `POSTGRES_USER` | `ladno` | Пользователь PostgreSQL |
| `POSTGRES_PASSWORD` | `ladno_local` | Пароль для локальной разработки |
| `POSTGRES_DB` | `ladno` | Имя базы |

`GET /health` проверяет, что приложение отвечает. Compose запускает пустую PostgreSQL, а описание будущей схемы лежит в `docs/schema.sql`.

## Текущая структура

- `app/main.py` — точка входа FastAPI.
- `config.py` — конфигурация из переменных окружения и `.env`.
- `db/connector.py` — подключение к PostgreSQL и сессии SQLAlchemy.
- [docs/database.md](docs/database.md) - описание модели данных, связей и ограничений целостности
- [docs/er-diagram.png](docs/er-diagram.png) - ER-диаграмма БД
- [docs/schema.dbml](docs/schema.dbml) - исходник схемы в формате DBML
- [docs/schema.sql](docs/schema.sql) - SQL DDL для PostgreSQL
- [docs/openapi.yaml](docs/openapi.yaml) - черновик контракта REST API (на согласование)
