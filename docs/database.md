# Модель данных (PostgreSQL)

СУБД: **PostgreSQL 16+**.
Схема в SQL: [schema.sql](schema.sql) | DBML: [schema.dbml](schema.dbml)

![ER-диаграмма](er-diagram.png)

## Основные сущности

### `users` (Пользователь)
- **Назначение:** хранит аккаунт и данные для входа.
- **PK:** `id` (`BIGINT GENERATED ALWAYS AS IDENTITY`).
- **Обязательные поля:** `name`, `email`, `password_hash` (Argon2id), `created_at`, `updated_at`.
- **Уникальность:** функциональный индекс по `LOWER(email)`, чтобы адреса в разном регистре считались одним аккаунтом.

### `user_settings` (Настройки пользователя)
- **Назначение:** тема оформления (`light`, `dark`, `system`), правила напоминаний по умолчанию, каналы доставки (`push_enabled`, `email_enabled`), тихие часы и часовой пояс (`Europe/Moscow` по умолчанию).
- **PK / FK:** `user_id` (`REFERENCES users(id) ON DELETE CASCADE`). Использование `user_id` одновременно как PK и FK гарантирует связь строго **1:1**.
- **Жизненный цикл:** создается вместе с пользователем при регистрации, удаляется каскадно с аккаунтом.

### `debts` (Долг)
- **Назначение:** запись личного долга пользователя.
- **PK:** `id`.
- **Обязательные поля:** `user_id` (владелец), `direction` (`i_owe` / `owed_to_me`), `counterparty_name`, `initial_amount` (`NUMERIC(12,2) > 0`), `remaining_amount` (`NUMERIC(12,2)`, `0 <= remaining_amount <= initial_amount`), `status` (`active` / `closed`), `created_at`, `updated_at`.
- **Необязательные поля:** `due_date` (`NULL` для бессрочного долга), `comment`, `remind_enabled`, `remind_days_before`, `remind_time`, `closed_at`.
- **Целостность:**
  - `CHECK`: при `status = 'closed'` обязательно `remaining_amount = 0` и `closed_at IS NOT NULL`; при `status = 'active'` обязательно `remaining_amount > 0` и `closed_at IS NULL`.
  - Состояние `overdue` в колонке `status` не хранится, а вычисляется при выборке (`status = 'active' AND due_date < current_date` в часовом поясе пользователя), чтобы статус не разъезжался в полночь и при редактировании даты.
  - `UNIQUE (id, user_id)` позволяет проверять принадлежность долга пользователю составным внешним ключом из дочерних таблиц.

### `repayments` (Возврат)
- **Назначение:** история частичных и полных возвратов по долгу.
- **PK:** `id`.
- **Внешний ключ:** `debt_id` (`REFERENCES debts(id) ON DELETE CASCADE`). Отдельная колонка `user_id` не дублируется - владелец однозначно определяется через `JOIN debts`.
- **Обязательные поля:** `debt_id`, `amount` (`NUMERIC(12,2) > 0`), `repayment_date` (`DATE`), `created_at`. Необязательное поле: `note`.
- **Согласованность при возврате:** запись возврата, пересчет `remaining_amount` и перевод долга в `closed` при нулевом остатке выполняются в одной транзакции с блокировкой строки долга (`SELECT ... FOR UPDATE`), чтобы конкурентные запросы не увели остаток в минус.

### `notifications` (Уведомления и события)
- **Назначение:** лента событий пользователя (напоминания о сроках, просрочки, записи о возвратах).
- **PK:** `id`.
- **Обязательные поля:** `user_id`, `debt_id`, `event_type` (`reminder_before`, `reminder_due`, `overdue`, `repayment_recorded`), `title`, `body`, `is_read`, `dedup_key`, `created_at`.
- **Проверка владельца:** составной `FOREIGN KEY (debt_id, user_id) REFERENCES debts (id, user_id) ON DELETE CASCADE` гарантирует на уровне БД, что уведомление создается только владельцу связанного долга.
- **Защита от дублей:** уникальный индекс `UNIQUE (user_id, dedup_key)` (ключ вида `debt:12:due_before_1d:2026-12-24`) + `INSERT ... ON CONFLICT DO NOTHING` при работе планировщика.

## Служебные таблицы

- `scheduled_reminders`: очередь напоминаний по долгу. Для `before_due` поле `days_before` задает число дней до срока (1, 2, 3, 7, 14 или 30), для `on_due` и `overdue_first_day` равно 0.
  - Частичный уникальный индекс по `(debt_id, trigger_type, target_due_date, days_before) WHERE status IN ('pending', 'sent')` позволяет запланировать несколько интервалов на один срок. Отмененное напоминание не мешает создать новое.
  - При изменении срока или настроек расписание пересчитывается. При закрытии долга или снятии срока будущие напоминания отменяются.
- `refresh_tokens`: хранение хешей refresh-токенов для обновления сессии и отзыва при `logout` / смене пароля.
- `password_reset_tokens`: одноразовые хеши токенов сброса пароля (срок жизни 5 минут, контроль cooldown на повторную отправку).

## Кратности связей и жизненный цикл

- `users` <-> `user_settings`: **1:1**
- `users` -> `debts`: **1:N**
- `debts` -> `repayments`: **1:N**
- `users` -> `notifications` и `debts` -> `notifications`: **1:N**
- `debts` -> `scheduled_reminders`: **1:N**
- Связь **M:N** не используется: учет личный, контрагент задается строкой `counterparty_name`, общих долгов между несколькими пользователями в ТЗ нет.
- **Закрытие долга:** история возвратов (`repayments`) сохраняется, будущие `scheduled_reminders` переводятся в `cancelled`.
- **Удаление долга:** связанные записи в `repayments`, `scheduled_reminders` и `notifications` удаляются каскадно (`ON DELETE CASCADE`).
- **Права доступа:** доступ к долгу, возвратам и истории есть только у владельца (`debts.user_id = current_user.id`).
