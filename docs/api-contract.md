# Контракт REST API «Ladno» (`ID=64`)

Машиночитаемая спецификация: [openapi.yaml](openapi.yaml)
Модель данных: [database.md](database.md)

## 1. Базовые правила и авторизация

- **Базовый префикс:** все бизнес-методы публикуются под `/api/v1` (например, `http://127.0.0.1:8000/api/v1/debts`). Исключение: технический healthcheck `GET /health`.
- **Авторизация:** заголовок `Authorization: Bearer <access_token>`.
  - `access_token`: JWT (`sub = str(user_id)`), срок жизни `15` минут.
  - `refresh_token`: срок жизни `30` дней, отзывается при обновлении пары, выходе и смене пароля. Access-токен связан с действующей сессией и тоже отклоняется после её отзыва.
  - Клиент при получении `401` на защищенном запросе вызывает `POST /auth/refresh` один раз и повторяет исходный запрос с новой парой токенов.
- **Сброс пароля:** токен одноразовый, время жизни `5` минут (`300` секунд). Повторный запрос письма допускается раз в `60` секунд (`retry_after_seconds: 60`, при превышении возвращается `429 rate_limited`).
- **Права доступа:** любой запрос к `/debts*` и `/notifications*` ограничен записями владельца (`user_id == current_user.id`). При обращении к чужому `debt_id` сервер возвращает `404 debt_not_found`.
- **Единый формат ошибок:** все ошибки (`400`, `401`, `404`, `409`, `422`, `429`, `5xx`) возвращаются в единой структуре (включая ошибки валидации Pydantic 422 вместо стандартного `{"detail": ...}` FastAPI):

```json
{
  "code": "validation_error",
  "message": "Некорректные данные долга",
  "details": [
    {
      "field": "amount",
      "reason": "Сумма должна быть больше 0"
    }
  ]
}
```

## 2. Денежный формат, даты, часовой пояс и статусы

### Деньги
- Валюта: российский рубль (RUB), в базе хранится как `NUMERIC(12, 2)`.
- **В ответах API** суммы (`initial_amount`, `remaining_amount`, `repaid_amount`, `total_remaining`, `amount`) всегда возвращаются **строкой с 2 знаками после запятой**: `"3400.00"`, `"0.00"`.
- **На вход** (`POST /debts`, `PATCH /debts/{id}`, `POST /debts/{id}/repayments`) сервер принимает и строку (`"2500.50"`), и число (`2500.5`), округляя/проверяя до 2 знаков после запятой и отклоняя значения `<= 0`.
- Обратите внимание на именование: при создании `POST /debts` используется поле `amount`, при редактировании `PATCH /debts/{id}` передается `initial_amount` (новая начальная сумма, не меньше уже возвращенной `repaid_amount`).

### Даты, время и часовой пояс
- **Календарные даты** (`due_date`, `repayment_date`, `event_date`): строка ISO 8601 `YYYY-MM-DD` без времени и смещения (например, `"2026-12-19"`). Бессрочный долг имеет `due_date: null`.
- **Время дня** (`remind_time`, `quiet_hours_start`, `quiet_hours_end`): строка 24-часового формата `HH:MM` (например, `"09:00"`).
- **Метки времени** (`created_at`, `updated_at`, `closed_at`, `read_at`): UTC ISO 8601 с суффиксом `Z` (например, `"2026-12-11T10:15:00Z"`).
- **Часовой пояс пользователя:** задается в `user_settings.timezone` как IANA identifier (по умолчанию `"Europe/Moscow"`). Вычисление просрочки (`overdue`, `overdue_days`), окна `due_soon` и времени отправки напоминаний выполняется относительно текущей даты в `timezone` пользователя.

### Статусы долга
- В таблице `debts` хранятся только два состояния: `active` и `closed`.
- В ответах API поле `status` вычисляется динамически:
  - `closed`: `remaining_amount == 0` и `closed_at != null`;
  - `overdue`: `status == 'active'` и `due_date != null` и `today > due_date` (просрочка наступает на следующий календарный день, `overdue_days = (today - due_date).days`);
  - `active`: остальные открытые долги (`overdue_days = 0`).
- В фильтре `GET /debts?status=...` поддерживаются клиентские состояния срока:
  - `overdue`: `today > due_date`;
  - `due_soon`: `0 <= (due_date - today) <= 3`;
  - `in_time`: `(due_date - today) > 3`;
  - `no_due_date`: `due_date IS NULL`;
  - `active` / `closed`: по состоянию долга.

## 3. JSON-примеры для интерфейса

### `POST /auth/login` (вход) и `POST /auth/register` (регистрация)

Запрос `POST /api/v1/auth/login`:

```json
{
  "email": "alex@example.com",
  "password": "Password123"
}
```

Ответ `200 OK` (`201 Created` для `/auth/register`):

```json
{
  "access_token": "eyJhbGciOiJIUzI1NiIs...",
  "refresh_token": "eyJhbGciOiJIUzI1NiIs...",
  "token_type": "bearer",
  "user": {
    "id": 1,
    "name": "Алексей",
    "email": "alex@example.com",
    "created_at": "2026-12-01T09:00:00Z"
  }
}
```

Ошибка `401 Unauthorized`:

```json
{
  "code": "invalid_credentials",
  "message": "Неверная электронная почта или пароль",
  "details": []
}
```

### `POST /auth/password/reset-request` и `POST /auth/password/resets`

Запрос `POST /api/v1/auth/password/reset-request`:

```json
{
  "email": "alex@example.com"
}
```

Ответ `200 OK`:

```json
{
  "message": "Если аккаунт с такой почтой существует, ссылка для сброса отправлена",
  "retry_after_seconds": 60
}
```

Запрос `POST /api/v1/auth/password/resets`:

```json
{
  "token": "reset-token-from-email",
  "new_password": "NewPassword123"
}
```

Ответ `200 OK`: возвращает `AuthTokensResponse` (как при входе). При просроченном или использованном токене: `401` с `code: "invalid_or_expired_token"`.

### `GET /debts/summary?direction=i_owe` (сводка)

Ответ `200 OK`:

```json
{
  "direction": "i_owe",
  "total_remaining": "4500.00",
  "active_count": 3,
  "overdue_count": 1,
  "closed_count": 0
}
```

### `GET /debts?direction=i_owe&state=active&sort=due_date_asc` (список и поиск)

Ответ `200 OK`:

```json
{
  "total": 2,
  "items": [
    {
      "id": 1,
      "direction": "i_owe",
      "counterparty_name": "Артур",
      "initial_amount": "3400.00",
      "remaining_amount": "3400.00",
      "repaid_amount": "0.00",
      "due_date": "2026-12-06",
      "comment": "Взял на поездку",
      "status": "overdue",
      "overdue_days": 5,
      "remind_enabled": true,
      "remind_days_before": null,
      "remind_time": null,
      "created_at": "2026-11-12T10:00:00Z",
      "updated_at": "2026-11-12T10:00:00Z",
      "closed_at": null
    },
    {
      "id": 3,
      "direction": "i_owe",
      "counterparty_name": "Андрей Сафронов",
      "initial_amount": "900.00",
      "remaining_amount": "900.00",
      "repaid_amount": "0.00",
      "due_date": null,
      "comment": "Вернуть на карту за билеты",
      "status": "active",
      "overdue_days": 0,
      "remind_enabled": false,
      "remind_days_before": null,
      "remind_time": null,
      "created_at": "2026-11-18T12:00:00Z",
      "updated_at": "2026-11-18T12:00:00Z",
      "closed_at": null
    }
  ]
}
```

### `POST /debts` (создание) и `PATCH /debts/{debt_id}` (редактирование)

Срок `due_date` можно оставить пустым (`null`) или указать начиная со дня открытия долга в часовом поясе владельца. Для нового долга это сегодня, для существующего используется дата `created_at`. Более ранняя дата возвращает `422 validation_error` с полем `due_date`.

Запрос `POST /api/v1/debts`:

```json
{
  "direction": "i_owe",
  "counterparty_name": "Мария Волкова",
  "amount": "2500.00",
  "due_date": "2026-12-20",
  "comment": "За билеты на концерт",
  "remind_enabled": true
}
```

Ответ `201 Created`: объект `Debt` (формат как в элементах `items`).

Запрос `PATCH /api/v1/debts/1` (изменение суммы и снятие срока возврата):

```json
{
  "counterparty_name": "Артур",
  "initial_amount": "5500.00",
  "due_date": null,
  "comment": "Договорились без точной даты",
  "remind_enabled": false
}
```

Ответ `200 OK`: обновленный объект `Debt` (`status: "active"`, `overdue_days: 0`, `due_date: null`). При попытке редактировать закрытый долг: `409` с `code: "debt_closed"`.

### `POST /debts/{debt_id}/repayments` (возврат) и `GET /debts/{debt_id}/history`

В режиме `partial` сумма должна быть больше нуля и строго меньше остатка. Для возврата всего остатка используйте `full`. При каждом успешном возврате в ленте владельца появляется одно событие `repayment_recorded`. В истории долга возврат отображается один раз.

Запрос частичного возврата `POST /api/v1/debts/4/repayments`:

```json
{
  "mode": "partial",
  "amount": "2500.00",
  "repayment_date": "2026-12-11",
  "note": "Перевод на карту"
}
```

Запрос полного закрытия:

```json
{
  "mode": "full",
  "repayment_date": "2026-12-11",
  "note": "Закрыт полностью"
}
```

Ответ `201 Created`:

```json
{
  "repayment": {
    "id": 15,
    "debt_id": 4,
    "amount": "2500.00",
    "repayment_date": "2026-12-11",
    "note": "Перевод на карту",
    "created_at": "2026-12-11T14:20:00Z"
  },
  "debt": {
    "id": 4,
    "direction": "owed_to_me",
    "counterparty_name": "Денис",
    "initial_amount": "8000.00",
    "remaining_amount": "5500.00",
    "repaid_amount": "2500.00",
    "due_date": "2026-12-19",
    "comment": "Поездка в Казань",
    "status": "active",
    "overdue_days": 0,
    "remind_enabled": true,
    "remind_days_before": null,
    "remind_time": null,
    "created_at": "2026-11-20T09:30:00Z",
    "updated_at": "2026-12-11T14:20:00Z",
    "closed_at": null
  }
}
```

Ответ `GET /api/v1/debts/4/history` (`200 OK`):

```json
{
  "items": [
    {
      "id": "rep_15",
      "kind": "repayment",
      "title": "Записан возврат",
      "amount": "2500.00",
      "note": "Перевод на карту",
      "event_date": "2026-12-11",
      "created_at": "2026-12-11T14:20:00Z"
    },
    {
      "id": "created_4",
      "kind": "debt_created",
      "title": "Долг создан",
      "amount": "8000.00",
      "note": "Поездка в Казань",
      "event_date": "2026-11-20",
      "created_at": "2026-11-20T09:30:00Z"
    }
  ]
}
```

### `GET /me/settings`, `PATCH /me/settings` и `GET /notifications`, `PATCH /notifications/read`

Ответ `GET /api/v1/me/settings` (`200 OK`):

```json
{
  "theme": "system",
  "due_reminders_enabled": true,
  "remind_days_before": [1, 0],
  "remind_time": "09:00",
  "push_enabled": true,
  "email_enabled": false,
  "quiet_hours_enabled": true,
  "quiet_hours_start": "22:00",
  "quiet_hours_end": "09:00",
  "timezone": "Europe/Moscow"
}
```

Ответ `GET /api/v1/notifications?unread_only=false` (`200 OK`):

```json
{
  "unread_count": 2,
  "items": [
    {
      "id": 101,
      "debt_id": 1,
      "event_type": "overdue",
      "title": "Просрочен долг · Артур",
      "body": "Срок возврата 3 400 ₽ уже прошёл.",
      "is_read": false,
      "read_at": null,
      "created_at": "2026-12-11T09:00:00Z"
    }
  ]
}
```

Запрос `PATCH /api/v1/notifications/read`:

```json
{
  "mark_all": false,
  "notification_ids": [101]
}
```

Ответ `200 OK`:

```json
{
  "updated_count": 1,
  "unread_count": 1
}
```

## 4. Замена устаревших маршрутов из ранних черновиков

| Черновой вариант в карточках | Актуальный контракт API |
| --- | --- |
| `POST /auth/forgot` | `POST /auth/password/reset-request` |
| `GET /main`, `GET /debts/archive` | `GET /debts` с `state=active|closed` и `direction` |
| `PATCH /debts/{id}/close` | `POST /debts/{id}/repayments` с `{"mode": "full", ...}` |
| `POST /user/notification` | `GET /me/settings` и `PATCH /me/settings` |
