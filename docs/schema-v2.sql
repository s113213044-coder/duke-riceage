-- 冰箱庫存資料庫 v2（設計稿，尚未接到程式）
-- 目標：
--   1. 「目前庫存」直接存在 items，不必從操作紀錄推算
--   2. 待確認操作每人一筆、同一件食物一筆，並且會過期
--   3. 品名、日期、分區可以修正，修正也留紀錄
--   4. 用 PRAGMA user_version 管理版本，方便以後升級

PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;      -- 讀寫可同時進行，多人使用時較不會卡
PRAGMA user_version = 2;

------------------------------------------------------------
-- 帳號與登入
------------------------------------------------------------
CREATE TABLE accounts (
    account_id    INTEGER PRIMARY KEY,
    username      TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    role          TEXT NOT NULL DEFAULT 'member' CHECK (role IN ('member', 'admin')),
    created_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    disabled_at   TEXT                                   -- 停用帳號而不刪除，紀錄才不會斷
);

-- 登入嘗試：用來限制連續猜密碼
CREATE TABLE login_attempts (
    attempt_id   INTEGER PRIMARY KEY,
    username     TEXT NOT NULL COLLATE NOCASE,
    client_ip    TEXT NOT NULL,
    succeeded    INTEGER NOT NULL CHECK (succeeded IN (0, 1)),
    attempted_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE INDEX login_attempts_recent ON login_attempts (username, attempted_at);

CREATE TABLE passkeys (
    credential_id BLOB PRIMARY KEY,
    account_id    INTEGER NOT NULL REFERENCES accounts (account_id) ON DELETE CASCADE,
    public_key    BLOB NOT NULL,
    sign_count    INTEGER NOT NULL,
    created_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    last_used_at  TEXT
);

CREATE TABLE passkey_challenges (
    challenge_id TEXT PRIMARY KEY,
    purpose      TEXT NOT NULL,
    challenge    BLOB NOT NULL,
    expires_at   INTEGER NOT NULL
);

------------------------------------------------------------
-- 商品（一種條碼一筆）
------------------------------------------------------------
CREATE TABLE products (
    barcode          TEXT PRIMARY KEY
                     CHECK (length(barcode) IN (8, 13) AND barcode NOT GLOB '*[^0-9]*'),
    name             TEXT NOT NULL CHECK (length(trim(name)) BETWEEN 1 AND 120),
    shelf_life_value INTEGER CHECK (shelf_life_value > 0),          -- 原 product_shelf_life
    shelf_life_unit  TEXT CHECK (shelf_life_unit IN ('months', 'days')),
    created_by       INTEGER REFERENCES accounts (account_id),
    created_at       TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    updated_at       TEXT,
    CHECK ((shelf_life_value IS NULL) = (shelf_life_unit IS NULL))
);

-- 冰箱分區改成資料表，新增分區不用改程式
CREATE TABLE storage_areas (
    code       TEXT PRIMARY KEY,
    label      TEXT NOT NULL,
    sort_order INTEGER NOT NULL
);
INSERT INTO storage_areas VALUES
    ('freezer', '冷凍室', 1), ('upper', '冷藏上層', 2), ('lower', '冷藏下層', 3),
    ('door', '冰箱門架', 4), ('unassigned', '未分區', 9);

------------------------------------------------------------
-- 每一件實體食物（目前狀態）
------------------------------------------------------------
CREATE TABLE items (
    item_id         INTEGER PRIMARY KEY AUTOINCREMENT,
    barcode         TEXT NOT NULL REFERENCES products (barcode),
    expiry_date     TEXT NOT NULL CHECK (date(expiry_date) IS expiry_date),
    manufactured_on TEXT CHECK (manufactured_on IS NULL
                                OR (date(manufactured_on) IS manufactured_on
                                    AND manufactured_on <= expiry_date)),
    storage_area    TEXT NOT NULL DEFAULT 'unassigned' REFERENCES storage_areas (code),
    owner_id        INTEGER REFERENCES accounts (account_id),   -- NULL = 共用；原 inventory_owners
    added_by        INTEGER REFERENCES accounts (account_id),   -- 舊資料匯入時可為 NULL
    added_at        TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    removed_by      INTEGER REFERENCES accounts (account_id),
    removed_at      TEXT,                                       -- NULL = 還在冰箱
    CHECK ((removed_at IS NULL) OR (removed_by IS NOT NULL))
);
CREATE INDEX items_in_stock   ON items (expiry_date) WHERE removed_at IS NULL;
CREATE INDEX items_by_barcode ON items (barcode);
CREATE INDEX items_by_owner   ON items (owner_id) WHERE removed_at IS NULL;

------------------------------------------------------------
-- 操作：待確認的申請 + 完成後的紀錄
------------------------------------------------------------
CREATE TABLE operations (
    operation_id        TEXT PRIMARY KEY CHECK (length(operation_id) = 32),
    account_id          INTEGER NOT NULL REFERENCES accounts (account_id),
    action              TEXT NOT NULL CHECK (action IN ('in', 'out', 'edit')),
    status              TEXT NOT NULL CHECK (status IN ('pending', 'confirmed', 'cancelled', 'expired')),
    item_id             INTEGER REFERENCES items (item_id),     -- 入庫確認後才填
    -- 操作當下的內容（快照），紀錄頁直接顯示，不受之後修改影響
    barcode             TEXT NOT NULL,
    name                TEXT NOT NULL,
    expiry_date         TEXT,
    manufactured_on     TEXT,                                   -- 原 operation_manufacture
    storage_area        TEXT,
    private             INTEGER CHECK (private IN (0, 1)),
    remember_shelf_life INTEGER NOT NULL DEFAULT 0 CHECK (remember_shelf_life IN (0, 1)),
    previous            TEXT CHECK (previous IS NULL OR json_valid(previous)),  -- edit：修改前的值
    created_at          TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    expires_at          TEXT NOT NULL,                          -- 例如建立後 10 分鐘
    finished_at         TEXT,
    finished_by         INTEGER REFERENCES accounts (account_id), -- 管理員代為取消時記錄是誰
    CHECK ((status = 'pending') = (finished_at IS NULL)),
    CHECK (action = 'in' OR item_id IS NOT NULL)
);
-- 取代原本「全系統只能一筆」：改成每人一筆、每件食物一筆
CREATE UNIQUE INDEX one_pending_per_account ON operations (account_id) WHERE status = 'pending';
CREATE UNIQUE INDEX one_pending_per_item    ON operations (item_id)
    WHERE status = 'pending' AND item_id IS NOT NULL;
CREATE INDEX operations_history  ON operations (finished_at) WHERE status <> 'pending';
CREATE INDEX operations_by_item  ON operations (item_id);

-- OCR 日期被人工修正的紀錄（與原版相同）
CREATE TABLE operation_date_feedback (
    operation_id TEXT PRIMARY KEY REFERENCES operations (operation_id),
    image_hash   TEXT NOT NULL,
    kind         TEXT NOT NULL CHECK (kind IN ('expiry', 'manufacture')),
    recognized   TEXT NOT NULL,
    corrected    TEXT NOT NULL
);
CREATE INDEX operation_date_feedback_image ON operation_date_feedback (image_hash);

------------------------------------------------------------
-- 常用查詢
------------------------------------------------------------
-- 目前庫存：一張表就查完（原本要 JOIN 四張表加 NOT EXISTS）
CREATE VIEW stock AS
SELECT i.item_id, i.barcode, p.name, i.expiry_date, i.manufactured_on,
       i.storage_area, i.owner_id, i.added_by, i.added_at
FROM items AS i JOIN products AS p USING (barcode)
WHERE i.removed_at IS NULL;

-- 每次寫入前先把過期的申請標成 expired（程式在交易開頭執行）：
-- UPDATE operations SET status = 'expired', finished_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
-- WHERE status = 'pending' AND expires_at <= strftime('%Y-%m-%dT%H:%M:%SZ', 'now');
