"""SQLite дерекқоры: схема, қосылым, демонстрациялық деректер."""
import random
import sqlite3
from datetime import datetime, timedelta

from flask import current_app, g
from werkzeug.security import generate_password_hash

SCHEMA = """
CREATE TABLE IF NOT EXISTS organizations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL CHECK (kind IN ('restaurant', 'farm')),
    name TEXT NOT NULL,
    bin TEXT,
    address TEXT NOT NULL,
    district TEXT NOT NULL,
    lat REAL NOT NULL,
    lon REAL NOT NULL,
    phone TEXT,
    farm_kind TEXT,                 -- livestock / poultry / compost / vermi / biogas
    accepted_types TEXT,            -- үтірмен бөлінген қалдық кодтары
    capacity_kg_week REAL,
    radius_km REAL,
    cuisine TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    full_name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('admin', 'restaurant', 'farmer')),
    org_id INTEGER REFERENCES organizations(id),
    api_token TEXT UNIQUE
);

CREATE TABLE IF NOT EXISTS lots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    org_id INTEGER NOT NULL REFERENCES organizations(id),
    waste_type TEXT NOT NULL,
    weight_kg REAL NOT NULL CHECK (weight_kg > 0),
    price_per_kg REAL NOT NULL DEFAULT 0,
    available_from TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    description TEXT,
    status TEXT NOT NULL DEFAULT 'open'
        CHECK (status IN ('open', 'reserved', 'collected', 'expired', 'cancelled')),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lot_id INTEGER NOT NULL REFERENCES lots(id),
    farm_id INTEGER NOT NULL REFERENCES organizations(id),
    use_type TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'requested'
        CHECK (status IN ('requested', 'accepted', 'picked_up', 'completed', 'rejected', 'cancelled')),
    pickup_time TEXT,
    actual_kg REAL,
    distance_km REAL,
    score REAL,
    comment TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL REFERENCES orders(id),
    from_org INTEGER NOT NULL REFERENCES organizations(id),
    to_org INTEGER NOT NULL REFERENCES organizations(id),
    rating INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
    text TEXT,
    created_at TEXT NOT NULL,
    UNIQUE (order_id, from_org)
);

CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    org_id INTEGER NOT NULL REFERENCES organizations(id),
    text TEXT NOT NULL,
    link TEXT,
    is_read INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    details TEXT
);
"""


def now() -> datetime:
    return datetime.now().replace(second=0, microsecond=0)


def iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M")


def now_iso() -> str:
    return iso(now())


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(_exc=None):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def init_app(app):
    app.teardown_appcontext(close_db)


def query(sql, args=(), one=False):
    rows = get_db().execute(sql, args).fetchall()
    return (rows[0] if rows else None) if one else rows


def execute(sql, args=()):
    conn = get_db()
    cur = conn.execute(sql, args)
    conn.commit()
    return cur.lastrowid


def audit(actor: str, action: str, details: str = ""):
    execute("INSERT INTO audit_log (ts, actor, action, details) VALUES (?, ?, ?, ?)",
            (now_iso(), actor, action, details))


def notify(org_id: int, text: str, link: str = ""):
    execute("INSERT INTO notifications (org_id, text, link, created_at) VALUES (?, ?, ?, ?)",
            (org_id, text, link, now_iso()))


def ensure_schema():
    conn = get_db()
    conn.executescript(SCHEMA)
    conn.commit()
    if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
        seed_demo_data()


# ------------------------------------------------------------------ демо-деректер

RESTAURANTS = [
    ("«Дастархан» ұлттық тағамдар кафесі", "Абай даңғылы, 52", "Алмалы", 43.2405, 76.9120, "Ұлттық", "dastarkhan"),
    ("«Green Bowl» салат-бары", "Достық даңғылы, 104", "Медеу", 43.2330, 76.9560, "Вегетариандық", "greenbowl"),
    ("«Нан үйі» наубайханасы", "Төле би көшесі, 189", "Алмалы", 43.2550, 76.8870, "Наубайхана", "nanui"),
    ("«Арна» асханасы", "Райымбек даңғылы, 221", "Жетісу", 43.2700, 76.9010, "Асхана", "arna"),
    ("«Кофе Нүкте» кофейнясы", "Сәтбаев көшесі, 30", "Бостандық", 43.2370, 76.9300, "Кофейня", "kofe"),
    ("«Шаңырақ» мейрамханасы", "Әл-Фараби даңғылы, 77", "Бостандық", 43.2180, 76.9250, "Еуропалық", "shanyrak"),
]

FARMS = [
    ("«Береке» шаруа қожалығы", "Талғар ауданы, Бесағаш а.", "Талғар", 43.3050, 77.2100, "livestock",
     "veg,bread", 1500, 45, "bereke"),
    ("«Алатау құс» фермасы", "Іле ауданы, Өтеген батыр к.", "Іле", 43.4150, 77.0200, "poultry",
     "veg,bread,eggshell", 900, 40, "alataukus"),
    ("«ЭкоКомпост» ЖШС", "Қарасай ауданы, Қаскелең қ.", "Қарасай", 43.2000, 76.6200, "compost",
     "veg,bread,coffee,cooked,dairy,eggshell", 3000, 50, "ekokompost"),
    ("«Жасыл құрт» вермиферма", "Алматы қ., Түрксіб ауданы", "Түрксіб", 43.3300, 76.9600, "vermi",
     "veg,coffee,eggshell", 600, 25, "zhasylkurt"),
    ("«Іле Биогаз» қондырғысы", "Іле ауданы, Боралдай к.", "Іле", 43.3450, 76.8650, "biogas",
     "veg,bread,cooked,meat,dairy,oil", 5000, 60, "ilebiogaz"),
    ("«Есік сүт» фермасы", "Еңбекшіқазақ ауданы, Есік қ.", "Еңбекшіқазақ", 43.3600, 77.4500, "livestock",
     "veg,bread", 1200, 70, "esiksut"),
]


def seed_demo_data():
    rnd = random.Random(42)
    conn = get_db()
    t0 = now()
    conn.execute("INSERT INTO users (username, full_name, password_hash, role) VALUES (?,?,?, 'admin')",
                 ("admin", "Платформа әкімшісі", generate_password_hash("admin123")))
    rest_ids, farm_ids = [], []
    for i, (name, addr, dist, lat, lon, cuisine, login) in enumerate(RESTAURANTS):
        cur = conn.execute(
            "INSERT INTO organizations (kind, name, bin, address, district, lat, lon, phone, cuisine, created_at) "
            "VALUES ('restaurant',?,?,?,?,?,?,?,?,?)",
            (name, f"2104400{i:05d}", addr, dist, lat, lon, f"+7 701 000 1{i:03d}", cuisine, iso(t0 - timedelta(days=200))))
        rest_ids.append(cur.lastrowid)
        conn.execute("INSERT INTO users (username, full_name, password_hash, role, org_id, api_token) VALUES (?,?,?, 'restaurant', ?, ?)",
                     (login, f"{name} менеджері", generate_password_hash("rest123"), cur.lastrowid, f"demo-token-{login}"))
    for i, (name, addr, dist, lat, lon, kind, acc, cap, rad, login) in enumerate(FARMS):
        cur = conn.execute(
            "INSERT INTO organizations (kind, name, bin, address, district, lat, lon, phone, farm_kind, accepted_types, "
            "capacity_kg_week, radius_km, created_at) VALUES ('farm',?,?,?,?,?,?,?,?,?,?,?,?)",
            (name, f"1905400{i:05d}", addr, dist, lat, lon, f"+7 777 000 2{i:03d}", kind, acc, cap, rad,
             iso(t0 - timedelta(days=200))))
        farm_ids.append(cur.lastrowid)
        conn.execute("INSERT INTO users (username, full_name, password_hash, role, org_id, api_token) VALUES (?,?,?, 'farmer', ?, ?)",
                     (login, f"{name} өкілі", generate_password_hash("farm123"), cur.lastrowid, f"demo-token-{login}"))
    conn.commit()

    from . import matching, rules

    rest_types = {0: ["veg", "cooked", "meat", "bread"], 1: ["veg", "coffee", "dairy"], 2: ["bread", "eggshell"],
                  3: ["veg", "cooked", "bread", "oil"], 4: ["coffee", "dairy", "bread"], 5: ["veg", "meat", "oil", "cooked"]}

    # Соңғы 6 айдағы аяқталған мәмілелер (аналитика үшін)
    for k in range(70):
        ri = rnd.randrange(len(rest_ids))
        wt = rnd.choice(rest_types[ri])
        days_ago = rnd.randint(2, 180)
        created = t0 - timedelta(days=days_ago, hours=rnd.randint(0, 10))
        weight = round(rnd.uniform(15, 160), 1)
        lot_id = conn.execute(
            "INSERT INTO lots (org_id, waste_type, weight_kg, price_per_kg, available_from, expires_at, description, status, created_at) "
            "VALUES (?,?,?,?,?,?,?, 'collected', ?)",
            (rest_ids[ri], wt, weight, rnd.choice([0, 0, 0, 10, 20]), iso(created),
             iso(created + timedelta(hours=rules.WASTE_TYPES[wt][2])), "", iso(created))).lastrowid
        rest = conn.execute("SELECT * FROM organizations WHERE id=?", (rest_ids[ri],)).fetchone()
        cands = [f for f in conn.execute("SELECT * FROM organizations WHERE kind='farm'").fetchall()
                 if rules.is_compatible(wt, f["farm_kind"], set(f["accepted_types"].split(",")))]
        farm = rnd.choice(cands)
        d = matching.haversine_km(rest["lat"], rest["lon"], farm["lat"], farm["lon"])
        use = sorted(rules.compatible_uses(wt, farm["farm_kind"]))[0]
        done = created + timedelta(hours=rnd.randint(3, 20))
        oid = conn.execute(
            "INSERT INTO orders (lot_id, farm_id, use_type, status, pickup_time, actual_kg, distance_km, score, created_at, updated_at) "
            "VALUES (?,?,?, 'completed', ?,?,?,?,?,?)",
            (lot_id, farm["id"], use, iso(done), round(weight * rnd.uniform(0.92, 1.0), 1), round(d, 1),
             round(rnd.uniform(0.55, 0.95), 2), iso(created + timedelta(hours=1)), iso(done))).lastrowid
        if rnd.random() < 0.8:
            conn.execute("INSERT INTO reviews (order_id, from_org, to_org, rating, text, created_at) VALUES (?,?,?,?,?,?)",
                         (oid, farm["id"], rest["id"], rnd.choice([4, 5, 5, 5, 3]), "", iso(done)))
            conn.execute("INSERT INTO reviews (order_id, from_org, to_org, rating, text, created_at) VALUES (?,?,?,?,?,?)",
                         (oid, rest["id"], farm["id"], rnd.choice([4, 5, 5, 4]), "", iso(done)))

    # Ағымдағы ашық лоттар
    open_lots = [
        (0, "veg", 45, 0, 30, "Картоп, сәбіз, қырыққабат қабықтары. Бөлек контейнерде."),
        (0, "meat", 18, 0, 8, "Сүйек пен ет кесінділері, салқын бөлмеде сақталған."),
        (1, "coffee", 25, 0, 140, "Эспрессо тұнбасы, 5 литрлік шелектерде."),
        (1, "veg", 30, 0, 20, "Салат жапырақтары, жеміс қабықтары."),
        (2, "bread", 60, 15, 50, "Кешегі нан, зеңсіз, қаптамасыз."),
        (2, "eggshell", 12, 0, 150, "Жуылған жұмыртқа қабығы."),
        (3, "cooked", 80, 0, 14, "Түскі астан қалған ботқа мен көже, етсіз."),
        (3, "oil", 40, 30, 600, "Фритюр майы, 20 л канистрлерде."),
        (5, "veg", 55, 0, 26, "Көкөніс пен жеміс қалдықтары."),
    ]
    for ri, wt, w, price, hours, desc in open_lots:
        conn.execute(
            "INSERT INTO lots (org_id, waste_type, weight_kg, price_per_kg, available_from, expires_at, description, status, created_at) "
            "VALUES (?,?,?,?,?,?,?, 'open', ?)",
            (rest_ids[ri], wt, w, price, iso(t0 - timedelta(hours=2)), iso(t0 + timedelta(hours=hours)), desc,
             iso(t0 - timedelta(hours=2))))
    conn.commit()

    # Белсенді тапсырыстар
    lot = conn.execute("SELECT id FROM lots WHERE status='open' AND waste_type='bread'").fetchone()["id"]
    conn.execute("UPDATE lots SET status='reserved' WHERE id=?", (lot,))
    conn.execute("INSERT INTO orders (lot_id, farm_id, use_type, status, pickup_time, distance_km, score, created_at, updated_at) "
                 "VALUES (?,?, 'feed', 'accepted', ?, 28.4, 0.71, ?, ?)",
                 (lot, farm_ids[0], iso(t0 + timedelta(hours=5)), iso(t0 - timedelta(hours=1)), iso(t0)))
    lot = conn.execute("SELECT id FROM lots WHERE status='open' AND waste_type='cooked'").fetchone()["id"]
    conn.execute("INSERT INTO orders (lot_id, farm_id, use_type, status, distance_km, score, created_at, updated_at) "
                 "VALUES (?,?, 'biogas', 'requested', 8.9, 0.82, ?, ?)",
                 (lot, farm_ids[4], iso(t0 - timedelta(minutes=30)), iso(t0 - timedelta(minutes=30))))
    conn.execute("INSERT INTO notifications (org_id, text, link, created_at) VALUES (?,?,?,?)",
                 (rest_ids[3], "«Іле Биогаз» қондырғысы «Пісірілген тамақ қалдықтары» лотына өтінім жіберді",
                  f"/lots/{lot}", iso(t0 - timedelta(minutes=30))))
    conn.commit()
    audit("system", "seed", "Демонстрациялық деректер жүктелді")
