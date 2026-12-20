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
uv run --locked alembic upgrade head
uv run --locked python -m db.seed
uv run --locked uvicorn app.main:app --reload
```

Проверка тестов (используют локальную БД из `.env`):

```bash
uv run --locked pytest -v
```

Проверка приложения после запуска:

```bash
curl -fsS http://127.0.0.1:8000/health
```

Ожидаемый ответ — `{"status":"ok"}`. Swagger UI запускаемого приложения доступен по адресу `http://127.0.0.1:8000/docs`.

Чтобы проверить регистрацию и вход через Swagger, сгенерируйте ключ подписи командой `uv run --locked python -c 'import secrets; print(secrets.token_urlsafe(32))'`. Укажите результат в `JWT_SECRET` в `.env` и перезапустите приложение.

- `POST /api/v1/auth/register` принимает `name`, `email` и `password` и возвращает `201` с данными пользователя и парой токенов.
- `POST /api/v1/auth/login` принимает `email` и `password` и возвращает `200` с данными пользователя и парой токенов. Если почта или пароль неверны, сервер возвращает `401` с кодом `invalid_credentials`.
- `POST /api/v1/auth/refresh` принимает `refresh_token` и возвращает `200` с новой парой токенов. Предыдущий refresh-токен отзывается. Просроченный, отозванный или неизвестный токен получает `401` с кодом `invalid_refresh_token`.
- `POST /api/v1/auth/logout` принимает действующий access-токен в заголовке `Authorization: Bearer ...` и `refresh_token` в теле запроса. Отзывает указанный refresh-токен пользователя, возвращает `204` без тела. После выхода оба токена указанной сессии перестают действовать. Клиент удаляет локальную пару токенов.

| Переменная | Значение в `.env.example` | Назначение |
| --- | --- | --- |
| `POSTGRES_HOST` | `127.0.0.1` | Хост базы для приложения |
| `POSTGRES_PORT` | `5433` | Порт базы на локальной машине |
| `POSTGRES_USER` | `ladno` | Пользователь PostgreSQL |
| `POSTGRES_PASSWORD` | `ladno_local` | Пароль для локальной разработки |
| `POSTGRES_DB` | `ladno` | Имя базы |
| `JWT_SECRET` | Пустое | Случайный ключ подписи access-токенов, минимум 32 байта |
| `CORS_ORIGINS` | `http://localhost:5173`, `http://127.0.0.1:5173` | Разрешённые адреса веб-клиента в виде JSON-массива |

`GET /health` проверяет, что приложение отвечает. Схема разворачивается миграциями Alembic, а `python -m db.seed` добавляет демо-пользователей (`alex@example.com` и `maria@example.com` с паролем `Password123`), долги во всех статусах, возвраты и уведомления.

## Текущая структура

- `app/main.py` - точка входа FastAPI.
- `config.py` - конфигурация из переменных окружения и `.env`.
- `db/connector.py` - подключение к PostgreSQL и сессии SQLAlchemy.
- `db/models/` - ORM-модели SQLAlchemy 2.0.
- `db/migrations/` - конфигурация Alembic и миграции схемы БД.
- `db/seed.py` - идемпотентный скрипт заполнения тестовых данных.
- `tests/` - тесты схемы, ограничений БД и сида.
- [docs/database.md](docs/database.md) - описание модели данных, связей и ограничений целостности
- [docs/er-diagram.png](docs/er-diagram.png) - ER-диаграмма БД
- [docs/schema.dbml](docs/schema.dbml) - исходник схемы в формате DBML
- [docs/schema.sql](docs/schema.sql) - SQL DDL для PostgreSQL
- [docs/openapi.yaml](docs/openapi.yaml) - черновик контракта REST API (на согласование)
