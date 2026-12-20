BEGIN;

CREATE TABLE users (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name          VARCHAR(100) NOT NULL,
    email         VARCHAR(255) NOT NULL,
    password_hash TEXT         NOT NULL,
    created_at    TIMESTAMPTZ  NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ  NOT NULL DEFAULT now(),

    CONSTRAINT chk_users_name_nonempty CHECK (char_length(trim(name)) > 0),
    CONSTRAINT chk_users_email_nonempty CHECK (char_length(trim(email)) > 0)
);

CREATE UNIQUE INDEX uq_users_email_lower ON users (LOWER(email));

CREATE TABLE user_settings (
    user_id               BIGINT      PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    theme                 VARCHAR(16) NOT NULL DEFAULT 'system',
    due_reminders_enabled BOOLEAN     NOT NULL DEFAULT TRUE,
    remind_days_before    SMALLINT[]  NOT NULL DEFAULT '{1, 0}',
    remind_time           TIME        NOT NULL DEFAULT '09:00',
    push_enabled          BOOLEAN     NOT NULL DEFAULT TRUE,
    email_enabled         BOOLEAN     NOT NULL DEFAULT FALSE,
    quiet_hours_enabled   BOOLEAN     NOT NULL DEFAULT TRUE,
    quiet_hours_start     TIME        NOT NULL DEFAULT '22:00',
    quiet_hours_end       TIME        NOT NULL DEFAULT '09:00',
    timezone              VARCHAR(64) NOT NULL DEFAULT 'Europe/Moscow',
    updated_at            TIMESTAMPTZ NOT NULL DEFAULT now(),

    CONSTRAINT chk_user_settings_theme
        CHECK (theme IN ('light', 'dark', 'system')),
    CONSTRAINT chk_user_settings_remind_days_valid
        CHECK (remind_days_before <@ ARRAY[0, 1, 2, 3, 7, 14, 30]::SMALLINT[])
);

-- overdue status is computed at read time from due_date and user timezone
CREATE TABLE debts (
    id                 BIGINT         GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id            BIGINT         NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    direction          VARCHAR(16)    NOT NULL,
    counterparty_name  VARCHAR(120)   NOT NULL,
    initial_amount     NUMERIC(12, 2) NOT NULL,
    remaining_amount   NUMERIC(12, 2) NOT NULL,
    due_date           DATE           NULL,
    comment            TEXT           NULL,
    remind_enabled     BOOLEAN        NULL,
    remind_days_before SMALLINT[]     NULL,
    remind_time        TIME           NULL,
    status             VARCHAR(16)    NOT NULL DEFAULT 'active',
    closed_at          TIMESTAMPTZ    NULL,
    created_at         TIMESTAMPTZ    NOT NULL DEFAULT now(),
    updated_at         TIMESTAMPTZ    NOT NULL DEFAULT now(),

    CONSTRAINT chk_debts_direction
        CHECK (direction IN ('i_owe', 'owed_to_me')),
    CONSTRAINT chk_debts_counterparty_nonempty
        CHECK (char_length(trim(counterparty_name)) > 0),
    CONSTRAINT chk_debts_initial_amount_pos
        CHECK (initial_amount > 0),
    CONSTRAINT chk_debts_remaining_bounds
        CHECK (remaining_amount >= 0 AND remaining_amount <= initial_amount),
    CONSTRAINT chk_debts_status
        CHECK (status IN ('active', 'closed')),
    CONSTRAINT chk_debts_status_consistency
        CHECK (
            (status = 'closed' AND remaining_amount = 0 AND closed_at IS NOT NULL)
            OR
            (status = 'active' AND remaining_amount > 0 AND closed_at IS NULL)
        ),
    CONSTRAINT chk_debts_remind_days_valid
        CHECK (remind_days_before IS NULL OR remind_days_before <@ ARRAY[0, 1, 2, 3, 7, 14, 30]::SMALLINT[]),
    CONSTRAINT uq_debts_id_user
        UNIQUE (id, user_id)
);

CREATE INDEX idx_debts_user_dir_status ON debts (user_id, direction, status);
CREATE INDEX idx_debts_user_due_active ON debts (user_id, due_date)
    WHERE status = 'active' AND due_date IS NOT NULL;

CREATE TABLE repayments (
    id             BIGINT         GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    debt_id        BIGINT         NOT NULL REFERENCES debts(id) ON DELETE CASCADE,
    amount         NUMERIC(12, 2) NOT NULL,
    repayment_date DATE           NOT NULL,
    note           TEXT           NULL,
    created_at     TIMESTAMPTZ    NOT NULL DEFAULT now(),

    CONSTRAINT chk_repayments_amount_pos CHECK (amount > 0)
);

CREATE INDEX idx_repayments_debt_date ON repayments (debt_id, repayment_date DESC, created_at DESC);

CREATE TABLE notifications (
    id         BIGINT       GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id    BIGINT       NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    debt_id    BIGINT       NOT NULL,
    event_type VARCHAR(32)  NOT NULL,
    title      VARCHAR(200) NOT NULL,
    body       TEXT         NOT NULL,
    is_read    BOOLEAN      NOT NULL DEFAULT FALSE,
    read_at    TIMESTAMPTZ  NULL,
    dedup_key  VARCHAR(255) NOT NULL,
    created_at TIMESTAMPTZ  NOT NULL DEFAULT now(),

    CONSTRAINT fk_notifications_debt_owner
        FOREIGN KEY (debt_id, user_id) REFERENCES debts (id, user_id) ON DELETE CASCADE,
    CONSTRAINT chk_notifications_event_type
        CHECK (event_type IN ('reminder_before', 'reminder_due', 'overdue', 'repayment_recorded')),
    CONSTRAINT chk_notifications_read_consistency
        CHECK ((is_read = FALSE AND read_at IS NULL) OR (is_read = TRUE AND read_at IS NOT NULL))
);

CREATE UNIQUE INDEX uq_notifications_user_dedup ON notifications (user_id, dedup_key);
CREATE INDEX idx_notifications_feed ON notifications (user_id, is_read, created_at DESC);
CREATE INDEX idx_notifications_debt ON notifications (debt_id, created_at ASC);

CREATE TABLE scheduled_reminders (
    id              BIGINT      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    debt_id         BIGINT      NOT NULL REFERENCES debts(id) ON DELETE CASCADE,
    trigger_type    VARCHAR(32) NOT NULL,
    days_before     SMALLINT    NOT NULL DEFAULT 0,
    target_due_date DATE        NOT NULL,
    remind_at       TIMESTAMPTZ NOT NULL,
    status          VARCHAR(16) NOT NULL DEFAULT 'pending',
    sent_at         TIMESTAMPTZ NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),

    CONSTRAINT chk_sched_trigger_type
        CHECK (trigger_type IN ('before_due', 'on_due', 'overdue_first_day')),
    CONSTRAINT chk_sched_days_before
        CHECK (
            (trigger_type = 'before_due' AND days_before IN (1, 2, 3, 7, 14, 30))
            OR (trigger_type <> 'before_due' AND days_before = 0)
        ),
    CONSTRAINT chk_sched_status
        CHECK (status IN ('pending', 'sent', 'cancelled'))
);

CREATE UNIQUE INDEX uq_sched_active_trigger
    ON scheduled_reminders (debt_id, trigger_type, target_due_date, days_before)
    WHERE status IN ('pending', 'sent');

CREATE INDEX idx_sched_due_pending
    ON scheduled_reminders (remind_at)
    WHERE status = 'pending';

CREATE TABLE refresh_tokens (
    id         BIGINT      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id    BIGINT      NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash VARCHAR(64) NOT NULL UNIQUE,
    expires_at TIMESTAMPTZ NOT NULL,
    revoked_at TIMESTAMPTZ NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_refresh_tokens_user ON refresh_tokens (user_id) WHERE revoked_at IS NULL;

CREATE TABLE password_reset_tokens (
    id         BIGINT      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id    BIGINT      NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash VARCHAR(64) NOT NULL UNIQUE,
    expires_at TIMESTAMPTZ NOT NULL,
    used_at    TIMESTAMPTZ NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_pwd_reset_user_recent ON password_reset_tokens (user_id, created_at DESC);

COMMIT;
