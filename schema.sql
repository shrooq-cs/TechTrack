CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS employees (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    department TEXT NOT NULL DEFAULT '',
    email TEXT NOT NULL DEFAULT '',
    phone TEXT NOT NULL DEFAULT '',
    active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS devices (
    id INTEGER PRIMARY KEY,
    tag TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    type TEXT NOT NULL,
    serial TEXT NOT NULL DEFAULT '',
    location TEXT NOT NULL DEFAULT '',
    purchase_date TEXT NOT NULL DEFAULT '',
    warranty_end TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    retired INTEGER NOT NULL DEFAULT 0
);

-- سجل الحركة: مين استلم الجهاز ومتى رجّعه
CREATE TABLE IF NOT EXISTS movements (
    id INTEGER PRIMARY KEY,
    device_id INTEGER NOT NULL REFERENCES devices(id),
    employee_id INTEGER NOT NULL REFERENCES employees(id),
    assigned_at TEXT NOT NULL,
    returned_at TEXT,
    note TEXT NOT NULL DEFAULT ''
);
-- الجهاز ما يكون مع شخصين في نفس الوقت
CREATE UNIQUE INDEX IF NOT EXISTS one_holder ON movements(device_id) WHERE returned_at IS NULL;

CREATE TABLE IF NOT EXISTS maintenance (
    id INTEGER PRIMARY KEY,
    device_id INTEGER NOT NULL REFERENCES devices(id),
    issue TEXT NOT NULL,
    priority TEXT NOT NULL DEFAULT 'medium',
    status TEXT NOT NULL DEFAULT 'open',
    opened_at TEXT NOT NULL,
    closed_at TEXT,
    resolution TEXT NOT NULL DEFAULT ''
);
-- الجهاز ممكن يكون له أكثر من طلب صيانة مفتوح
DROP INDEX IF EXISTS one_open_ticket;

-- بلاغات الموظفين. الرقم ينحفظ مثل ما كتبه الموظف، حتى لو كان غلط
CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY,
    reporter TEXT NOT NULL,
    tag TEXT NOT NULL,
    issue TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'new',
    sent_at TEXT NOT NULL,
    code TEXT NOT NULL DEFAULT '',
    reason TEXT NOT NULL DEFAULT '',
    ticket_id INTEGER REFERENCES maintenance(id)
);

-- حالة الجهاز تنحسب من السجلات نفسها، فما تتعارض معها أبدًا
DROP VIEW IF EXISTS device_view;
CREATE VIEW device_view AS
SELECT d.*, e.name AS holder, e.id AS holder_id,
       CASE WHEN d.retired THEN 'retired'
            WHEN EXISTS (SELECT 1 FROM maintenance m WHERE m.device_id = d.id AND m.status != 'done')
                THEN 'maintenance'
            WHEN v.id IS NOT NULL THEN 'assigned'
            ELSE 'available' END AS status
FROM devices d
LEFT JOIN movements v ON v.device_id = d.id AND v.returned_at IS NULL
LEFT JOIN employees e ON e.id = v.employee_id;
