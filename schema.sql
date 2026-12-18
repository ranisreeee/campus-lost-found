-- Campus Lost & Found Portal: database schema (safe to run repeatedly)

CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT    NOT NULL,
    email         TEXT    NOT NULL UNIQUE,
    password_hash TEXT    NOT NULL,
    is_admin      INTEGER NOT NULL DEFAULT 0 CHECK (is_admin IN (0, 1)),
    created_at    TEXT    NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS items (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id        INTEGER NOT NULL,
    type           TEXT    NOT NULL CHECK (type IN ('lost', 'found')),
    name           TEXT    NOT NULL,
    description    TEXT    NOT NULL,
    category       TEXT    NOT NULL,
    date_event     TEXT    NOT NULL,              -- date lost / found (YYYY-MM-DD)
    location       TEXT    NOT NULL,
    contact        TEXT    NOT NULL,
    image_filename TEXT,                          -- NULL when no photo
    status         TEXT    NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'resolved')),
    created_at     TEXT    NOT NULL DEFAULT (datetime('now')),
    updated_at     TEXT    NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
);

-- A user flags a post for the admins to review (one flag per user per post).
CREATE TABLE IF NOT EXISTS reports (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id     INTEGER NOT NULL,
    reporter_id INTEGER NOT NULL,
    reason      TEXT    NOT NULL,
    status      TEXT    NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'dismissed')),
    created_at  TEXT    NOT NULL DEFAULT (datetime('now')),
    UNIQUE (item_id, reporter_id),
    FOREIGN KEY (item_id)     REFERENCES items (id) ON DELETE CASCADE,
    FOREIGN KEY (reporter_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_items_status_created ON items (status, created_at);
CREATE INDEX IF NOT EXISTS idx_items_user           ON items (user_id);
CREATE INDEX IF NOT EXISTS idx_reports_status       ON reports (status);
