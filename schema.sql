CREATE TABLE IF NOT EXISTS products (
    barcode TEXT NOT NULL PRIMARY KEY,
    name TEXT NOT NULL,
    CHECK (
        length(barcode) IN (8, 13)
        AND barcode NOT GLOB '*[^0-9]*'
    )
);

CREATE TABLE IF NOT EXISTS inventory (
    inventory_id INTEGER PRIMARY KEY AUTOINCREMENT,
    barcode TEXT NOT NULL REFERENCES products (barcode),
    expiry_date TEXT
);

CREATE INDEX IF NOT EXISTS inventory_by_barcode ON inventory (barcode);

CREATE TABLE IF NOT EXISTS accounts (
    account_id INTEGER PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS admin_accounts (
    account_id INTEGER PRIMARY KEY REFERENCES accounts (account_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS inventory_owners (
    inventory_id INTEGER PRIMARY KEY REFERENCES inventory (inventory_id),
    account_id INTEGER NOT NULL REFERENCES accounts (account_id)
);

CREATE TABLE IF NOT EXISTS operations (
    operation_id TEXT PRIMARY KEY,
    account_id INTEGER NOT NULL REFERENCES accounts (account_id),
    action TEXT NOT NULL CHECK (action IN ('in', 'out')),
    status TEXT NOT NULL CHECK (status IN ('pending', 'confirmed', 'cancelled')),
    barcode TEXT NOT NULL,
    name TEXT NOT NULL,
    expiry_date TEXT,
    private INTEGER NOT NULL CHECK (private IN (0, 1)),
    inventory_id INTEGER REFERENCES inventory (inventory_id),
    storage_area TEXT NOT NULL DEFAULT 'unassigned',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    finished_at TEXT
);

CREATE UNIQUE INDEX IF NOT EXISTS only_one_pending
ON operations (status) WHERE status = 'pending';

CREATE INDEX IF NOT EXISTS operations_by_inventory ON operations (inventory_id);

CREATE TABLE IF NOT EXISTS operation_manufacture (
    operation_id TEXT PRIMARY KEY REFERENCES operations (operation_id),
    manufactured_on TEXT NOT NULL,
    remember INTEGER NOT NULL CHECK (remember IN (0, 1)),
    period INTEGER,
    unit TEXT CHECK (unit IN ('months', 'days'))
);

CREATE TABLE IF NOT EXISTS product_shelf_life (
    barcode TEXT PRIMARY KEY REFERENCES products (barcode),
    period INTEGER NOT NULL CHECK (period > 0),
    unit TEXT NOT NULL CHECK (unit IN ('months', 'days')),
    last_manufactured_on TEXT NOT NULL
);

CREATE VIEW IF NOT EXISTS active_inventory AS
SELECT inventory.inventory_id, inventory.barcode, products.name, inventory.expiry_date,
       inventory_owners.account_id AS owner_id
FROM inventory JOIN products USING (barcode)
LEFT JOIN inventory_owners USING (inventory_id)
WHERE NOT EXISTS (
    SELECT 1 FROM operations
    WHERE operations.inventory_id = inventory.inventory_id
      AND action = 'out' AND status = 'confirmed'
);
CREATE TABLE IF NOT EXISTS operation_date_feedback (
    operation_id TEXT PRIMARY KEY REFERENCES operations(operation_id),
    image_hash TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('expiry', 'manufacture')),
    recognized TEXT NOT NULL,
    corrected TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS operation_date_feedback_image ON operation_date_feedback(image_hash);

CREATE TABLE IF NOT EXISTS account_passkeys (
    credential_id BLOB PRIMARY KEY NOT NULL,
    account_id INTEGER NOT NULL REFERENCES accounts(account_id) ON DELETE CASCADE,
    public_key BLOB NOT NULL,
    sign_count INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS passkey_challenges (
    challenge_id TEXT PRIMARY KEY,
    purpose TEXT NOT NULL,
    challenge BLOB NOT NULL,
    expires_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS login_failures (
    username TEXT NOT NULL,
    failed_at INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS login_failures_by_user ON login_failures (username, failed_at);

CREATE TABLE IF NOT EXISTS register_failures (
    failed_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS inventory_edits (
    edit_id INTEGER PRIMARY KEY,
    inventory_id INTEGER NOT NULL REFERENCES inventory (inventory_id),
    account_id INTEGER NOT NULL REFERENCES accounts (account_id),
    old_expiry TEXT,
    new_expiry TEXT NOT NULL,
    edited_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
