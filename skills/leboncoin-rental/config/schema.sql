PRAGMA foreign_keys = ON;

BEGIN;

CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    platform TEXT NOT NULL DEFAULT 'leboncoin',
    external_user_id TEXT,
    display_name TEXT,
    first_name TEXT,
    last_name TEXT,
    age INTEGER,
    gender TEXT,
    work_school TEXT,
    guarantor TEXT,
    phone TEXT,
    email TEXT,
    notes TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE(platform, external_user_id)
);

CREATE TABLE IF NOT EXISTS property_listings (
    id TEXT PRIMARY KEY,
    platform TEXT NOT NULL DEFAULT 'leboncoin',
    external_listing_id TEXT,
    title TEXT NOT NULL,
    city TEXT,
    postal_code TEXT,
    address TEXT,
    rent_amount REAL,
    charges_amount REAL,
    currency TEXT NOT NULL DEFAULT 'EUR',
    area_sqm REAL,
    rooms INTEGER,
    furnished INTEGER NOT NULL DEFAULT 0 CHECK (furnished IN (0, 1)),
    availability_date TEXT,
    status TEXT NOT NULL DEFAULT 'active',
    listing_url TEXT,
    metadata_json TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE(platform, external_listing_id)
);

CREATE TABLE IF NOT EXISTS rentals (
    id TEXT PRIMARY KEY,
    user_id TEXT,
    property_listing_id TEXT,
    source_message_id TEXT,
    move_in_date TEXT,
    rental_duration TEXT,
    status TEXT NOT NULL DEFAULT 'prospect',
    monthly_budget REAL,
    guarantor_required INTEGER NOT NULL DEFAULT 0 CHECK (guarantor_required IN (0, 1)),
    notes TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL,
    FOREIGN KEY (property_listing_id) REFERENCES property_listings(id) ON DELETE SET NULL,
    FOREIGN KEY (source_message_id) REFERENCES messages(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS reply_templates (
    id TEXT PRIMARY KEY,
    template_key TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    language TEXT NOT NULL DEFAULT 'fr',
    category TEXT,
    tone TEXT,
    content TEXT NOT NULL,
    variables_json TEXT,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS messages (
    id TEXT PRIMARY KEY,
    platform TEXT NOT NULL DEFAULT 'leboncoin',
    external_message_id TEXT,
    thread_id TEXT,
    user_id TEXT,
    property_listing_id TEXT,
    rental_id TEXT,
    sender_name TEXT,
    age INTEGER,
    gender TEXT,
    work_school TEXT,
    guarantor TEXT,
    move_in_date TEXT,
    rental_duration TEXT,
    raw_text TEXT NOT NULL,
    normalized_text TEXT,
    language TEXT,
    message_timestamp TEXT,
    is_unread INTEGER NOT NULL DEFAULT 1 CHECK (is_unread IN (0, 1)),
    extraction_confidence REAL,
    embedding BLOB,
    metadata_json TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL,
    FOREIGN KEY (property_listing_id) REFERENCES property_listings(id) ON DELETE SET NULL,
    FOREIGN KEY (rental_id) REFERENCES rentals(id) ON DELETE SET NULL,
    UNIQUE(platform, external_message_id)
);

CREATE TABLE IF NOT EXISTS message_embeddings (
    message_id TEXT PRIMARY KEY,
    model_name TEXT NOT NULL,
    dimensions INTEGER NOT NULL,
    embedding_blob BLOB NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    FOREIGN KEY (message_id) REFERENCES messages(id) ON DELETE CASCADE
);

CREATE VIRTUAL TABLE IF NOT EXISTS messages_fts USING fts5(
    sender_name,
    raw_text,
    work_school,
    guarantor,
    content = 'messages',
    content_rowid = 'rowid',
    tokenize = 'unicode61 remove_diacritics 2'
);

CREATE TRIGGER IF NOT EXISTS messages_ai_fts
AFTER INSERT ON messages
BEGIN
    INSERT INTO messages_fts(rowid, sender_name, raw_text, work_school, guarantor)
    VALUES (new.rowid, new.sender_name, new.raw_text, new.work_school, new.guarantor);
END;

CREATE TRIGGER IF NOT EXISTS messages_ad_fts
AFTER DELETE ON messages
BEGIN
    INSERT INTO messages_fts(messages_fts, rowid, sender_name, raw_text, work_school, guarantor)
    VALUES ('delete', old.rowid, old.sender_name, old.raw_text, old.work_school, old.guarantor);
END;

CREATE TRIGGER IF NOT EXISTS messages_au_fts
AFTER UPDATE ON messages
BEGIN
    INSERT INTO messages_fts(messages_fts, rowid, sender_name, raw_text, work_school, guarantor)
    VALUES ('delete', old.rowid, old.sender_name, old.raw_text, old.work_school, old.guarantor);
    INSERT INTO messages_fts(rowid, sender_name, raw_text, work_school, guarantor)
    VALUES (new.rowid, new.sender_name, new.raw_text, new.work_school, new.guarantor);
END;

CREATE INDEX IF NOT EXISTS idx_users_platform_external
    ON users(platform, external_user_id);

CREATE INDEX IF NOT EXISTS idx_property_platform_external
    ON property_listings(platform, external_listing_id);

CREATE INDEX IF NOT EXISTS idx_rentals_user_id
    ON rentals(user_id);

CREATE INDEX IF NOT EXISTS idx_rentals_property_listing_id
    ON rentals(property_listing_id);

CREATE INDEX IF NOT EXISTS idx_rentals_status
    ON rentals(status);

CREATE INDEX IF NOT EXISTS idx_messages_platform_external
    ON messages(platform, external_message_id);

CREATE INDEX IF NOT EXISTS idx_messages_thread_id
    ON messages(thread_id);

CREATE INDEX IF NOT EXISTS idx_messages_user_id
    ON messages(user_id);

CREATE INDEX IF NOT EXISTS idx_messages_property_listing_id
    ON messages(property_listing_id);

CREATE INDEX IF NOT EXISTS idx_messages_rental_id
    ON messages(rental_id);

CREATE INDEX IF NOT EXISTS idx_messages_is_unread_created
    ON messages(is_unread, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_messages_sender_name
    ON messages(sender_name);

CREATE INDEX IF NOT EXISTS idx_messages_move_in_date
    ON messages(move_in_date);

CREATE INDEX IF NOT EXISTS idx_messages_timestamp
    ON messages(message_timestamp);

CREATE INDEX IF NOT EXISTS idx_reply_templates_active_lang
    ON reply_templates(is_active, language);

COMMIT;
