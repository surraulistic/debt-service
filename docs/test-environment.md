# Тестовый стенд Ladno

[Веб-клиент](https://ladno.apsny.dev/) и [Swagger UI](https://ladno.apsny.dev/docs) доступны с разрешённых IP. В мобильном клиенте укажите базовый URL `https://ladno.apsny.dev/api/v1`. При смене сети проверьте, разрешён ли доступ с нового внешнего IP.

Для проверки зарегистрируйте отдельного пользователя. Учётные записи из моков и локального `db.seed` на стенде не создаются автоматически.

## Как устроен стенд

| Компонент | Конфигурация |
| --- | --- |
| Nginx | HTTP перенаправляется на HTTPS для домена стенда. Статика из `/opt/ladno/current/frontend`, для маршрутов React используется `index.html` |
| API | Nginx передаёт `/api/v1/`, `/health`, `/docs`, `/redoc` и `/openapi.json` в Uvicorn на `127.0.0.1:8000`, сохраняя путь |
| PostgreSQL | PostgreSQL 16, отдельная база и роль приложения |
| systemd | Обе службы работают от пользователя `ladno` из `/opt/ladno/current/backend` |

`ladno-api.service` запускает `.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000`.
Каждые пять минут cron запускает `ladno-reminders.service`. Служба выполняет один проход `.venv/bin/python -m background.reminders` от пользователя `ladno`. Таймер `ladno-reminders.timer` должен оставаться отключённым.

Расписание хранится в `/etc/cron.d/ladno-reminders` (владелец `root:root`, права `0644`).

```cron
*/5 * * * * root /usr/bin/systemctl start ladno-reminders.service
```

## Подготовка сборки

Соберите веб-клиент из корня [ladno-web](https://github.com/ApsuaHatsa/ladno-web) на машине сборки.

```sh
npm ci
VITE_USE_MOCKS=false VITE_API_BASE_URL=/api/v1 npm run build
```

В каталог `frontend` переносите только содержимое `dist/`. Все значения `VITE_*` доступны в браузере.

Для бэкенда нужны Python 3.12+, uv и PostgreSQL 16. На целевой машине разместите бэкенд в каталоге новой версии и установите зависимости командой `uv sync --locked --no-dev`. Сохраняйте путь к каталогу после создания `.venv`, чтобы пути в исполняемых файлах оставались рабочими.

Для API, Alembic и планировщика задайте одинаковые параметры через окружение или закрытый файл `.env` в рабочем каталоге бэкенда. Имена переменных есть в [образце конфигурации](../.env.example).

- Укажите `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_DB`, `POSTGRES_USER` и `POSTGRES_PASSWORD` для базы стенда. Порт 5433 в примере относится к локальному Docker Compose.
- Задайте отдельный случайный `JWT_SECRET` длиной не менее 32 байт. Сохраните ключ при обновлении приложения.
- Храните секреты вне Git и каталога статики. Ограничьте чтение файла пользователем службы. Не копируйте локальный файл `.env` на сервер.

## Запуск на подготовленном сервере

Перед сменой версии проверьте свободное место, сохраните предыдущую сборку и убедитесь, что есть резервная копия БД. Согласуйте окно обновления, если миграции несовместимы с работающей версией.

В каталоге подготовленного бэкенда с настройками стенда проверьте целевую БД. Затем выполните миграции от пользователя приложения.

```sh
.venv/bin/python -m alembic upgrade head
.venv/bin/python -m alembic current
```

После успешной миграции убедитесь, что новая версия доступна по путям из таблицы. На сервере с установленными службами systemd перезапустите API и дождитесь ответа.

```sh
sudo systemctl restart ladno-api.service
curl --retry 5 --retry-connrefused --retry-delay 1 -fsS http://127.0.0.1:8000/health
```

После ответа `{"status":"ok"}` проверьте cron и дождитесь ближайшей минуты, кратной пяти. В журнале службы проверьте число созданных напоминаний и `errors=0`. Если срок отправки ещё не наступил, `created=0` допустимо.

```sh
systemctl is-active cron
sudo cat /etc/cron.d/ladno-reminders
sudo journalctl -u cron --since '10 minutes ago' | grep -F ladno-reminders.service
sudo journalctl -u ladno-reminders.service --since '10 minutes ago'
```

Сертификат Let’s Encrypt продлевается вручную через DNS-01. После изменения настроек Nginx или замены сертификата выполните `sudo nginx -t && sudo systemctl reload nginx`.

## Проверка с клиентского устройства

```sh
base=https://ladno.apsny.dev
curl -fsS "$base/health"
curl -fsS "$base/docs" -o /dev/null -w '%{http_code}\n'
curl -sS "$base/api/v1/debts" -o /dev/null -w '%{http_code}\n'
```

Ожидаются `{"status":"ok"}`, 200 и 401 без токена. Проверка `/health` подтверждает только запуск API. Для проверки БД войдите через веб-клиент, создайте тестовый долг, обновите страницу и удалите созданную запись.

Если API не отвечает, проверьте `systemctl status ladno-api.service` и `sudo journalctl -u ladno-api.service -n 50`. Результаты проходов планировщика доступны через `sudo journalctl -u ladno-reminders.service -n 50`.

При сбое проверьте совместимость предыдущей версии со схемой БД перед возвратом сборки. Откат миграций согласуйте отдельно.
