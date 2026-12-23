-- The tables of the ledger. Run this once, in an empty database or beside other tables, as the owner of the tables.
--
-- Everything is in the schema `ledger`. Money is in microdollars, times are in seconds since 1970, and a month is
-- counted from January 1970, in UTC, as in the crate `ledger`.

BEGIN;

CREATE SCHEMA ledger;

-- The only clock of the store. It is not `now()`, which is the start of the transaction: the store asks for the time
-- after it has waited for its locks. A test may replace this function to move the time.
CREATE FUNCTION ledger.clock() RETURNS bigint
    LANGUAGE sql VOLATILE
    AS $$ SELECT floor(extract(epoch FROM clock_timestamp()))::bigint $$;

-- What the store has to remember about the rows that it deleted. The first announcement of a window makes the row. Without
-- it nothing is deleted, and every hold has a window of 0 seconds.
CREATE TABLE ledger.retention (
    only_row     boolean PRIMARY KEY DEFAULT true CHECK (only_row),
    -- The longest `window.past` that a hold may use now, and the longest that was ever announced. Rows are kept for that.
    current_past bigint NOT NULL CHECK (current_past >= 0),
    longest_past bigint NOT NULL CHECK (longest_past >= current_past),
    -- When `longest_past` last grew. 0 for the first window.
    announced_at bigint NOT NULL CHECK (announced_at >= 0),
    -- The latest time that a deletion or a change of the window has read. No later operation sees an earlier time, so a
    -- database clock that steps back can't make the key of a deleted row good again.
    clock_high   bigint NOT NULL CHECK (clock_high >= 0)
);

-- One row for each start of a gateway. `alive` never goes back to true, and an id is never used again. Keep these rows:
-- without its row, the database would take an old id once more.
CREATE TABLE ledger.instances (
    id         uuid PRIMARY KEY,
    alive      boolean NOT NULL,
    started_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX instances_alive ON ledger.instances (id) WHERE alive;

-- The limits of an app for each month. No row means that the app can't spend.
CREATE TABLE ledger.app_limits (
    app_id            uuid PRIMARY KEY,
    token_limit       bigint NOT NULL CHECK (token_limit >= 0),
    -- NULL means no limit on the cost.
    cost_limit_micros bigint CHECK (cost_limit_micros >= 0),
    max_concurrent    bigint NOT NULL CHECK (max_concurrent BETWEEN 1 AND 4294967295),
    updated_at        timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE ledger.principal_limits (
    app_id            uuid NOT NULL,
    principal_id      uuid NOT NULL,
    token_limit       bigint NOT NULL CHECK (token_limit >= 0),
    cost_limit_micros bigint CHECK (cost_limit_micros >= 0),
    updated_at        timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (app_id, principal_id)
);

CREATE TABLE ledger.api_key_limits (
    api_key_id        uuid PRIMARY KEY,
    cost_limit_micros bigint NOT NULL CHECK (cost_limit_micros >= 0),
    updated_at        timestamptz NOT NULL DEFAULT now()
);

-- One row, or none if the keep has no limit.
CREATE TABLE ledger.keep_limit (
    only_row          boolean PRIMARY KEY DEFAULT true CHECK (only_row),
    cost_limit_micros bigint NOT NULL CHECK (cost_limit_micros >= 0),
    updated_at        timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE ledger.entries (
    -- The order in which the holds were made. The newest row under a key is the one with the highest number.
    seq               bigint GENERATED ALWAYS AS IDENTITY,
    request_id        uuid PRIMARY KEY,
    app_id            uuid NOT NULL,
    principal_id      uuid NOT NULL,
    api_key_id        uuid,
    -- 32 bytes each, in lowercase hexadecimal.
    key_hash          text NOT NULL CHECK (key_hash ~ '^[0-9a-f]{64}$'),
    request_hash      text NOT NULL CHECK (request_hash ~ '^[0-9a-f]{64}$'),
    month             bigint NOT NULL CHECK (month >= 0),
    held_at           bigint NOT NULL CHECK (held_at >= 0),
    -- The sum of two 64-bit numbers, so it can be over the greatest bigint.
    expires_at        numeric(20, 0) NOT NULL CHECK (expires_at >= 0),
    held_tokens       bigint NOT NULL CHECK (held_tokens >= 0),
    held_cost_micros  bigint CHECK (held_cost_micros >= 0),
    bound_tokens      bigint NOT NULL CHECK (bound_tokens >= 0),
    bound_cost_micros bigint CHECK (bound_cost_micros >= 0),
    state             text NOT NULL CHECK (state IN
        ('reserved', 'dispatched', 'unresolved', 'settled', 'released_no_charge', 'operator_released')),
    unresolved_reason text,
    input_tokens      bigint CHECK (input_tokens >= 0),
    output_tokens     bigint CHECK (output_tokens >= 0),
    cost_micros       bigint CHECK (cost_micros >= 0),
    dispatched        boolean NOT NULL,
    instance_id       uuid NOT NULL,
    -- The time that the idempotency key names. When a row may be deleted depends on it.
    issued            numeric(20, 0) NOT NULL CHECK (issued >= 0),
    -- A random number of the transaction that wrote the row last. After a commit whose result is unknown, it tells
    -- whether that commit arrived.
    written_by        uuid NOT NULL,
    -- For people. The store never reads it.
    changed_at        timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT entries_priced_alike CHECK ((held_cost_micros IS NULL) = (bound_cost_micros IS NULL)),
    CONSTRAINT entries_reason CHECK ((state = 'unresolved') = (unresolved_reason IS NOT NULL)),
    CONSTRAINT entries_spent CHECK (
        (state = 'settled') = (input_tokens IS NOT NULL)
        AND (state = 'settled') = (output_tokens IS NOT NULL)
        AND (state = 'settled' OR cost_micros IS NULL))
);

-- At most one row under a key is not released. A row that an operator released counts.
CREATE UNIQUE INDEX one_hold_per_key ON ledger.entries (app_id, principal_id, key_hash)
    WHERE state <> 'released_no_charge';
-- The newest row under a key.
CREATE INDEX entries_key ON ledger.entries (app_id, principal_id, key_hash, seq);
-- What an app holds, and what the keep holds.
CREATE INDEX entries_held ON ledger.entries (app_id)
    WHERE state IN ('reserved', 'dispatched', 'unresolved');
-- What a principal and an API key spent in a month, and what they hold.
CREATE INDEX entries_principal ON ledger.entries (app_id, principal_id, month)
    WHERE state IN ('settled', 'reserved', 'dispatched', 'unresolved');
CREATE INDEX entries_api_key ON ledger.entries (api_key_id, month)
    WHERE api_key_id IS NOT NULL AND state IN ('settled', 'reserved', 'dispatched', 'unresolved');
-- The open rows of an instance.
CREATE INDEX entries_open ON ledger.entries (instance_id, request_id)
    WHERE state IN ('reserved', 'dispatched');
-- What may be deleted.
CREATE INDEX entries_final ON ledger.entries (expires_at)
    WHERE state IN ('settled', 'released_no_charge', 'operator_released');

-- What an app settled in a month.
CREATE TABLE ledger.totals (
    app_id      uuid NOT NULL,
    month       bigint NOT NULL CHECK (month >= 0),
    tokens      bigint NOT NULL CHECK (tokens >= 0),
    cost_micros bigint NOT NULL CHECK (cost_micros >= 0),
    PRIMARY KEY (app_id, month)
);
CREATE INDEX totals_month ON ledger.totals (month);

COMMIT;
