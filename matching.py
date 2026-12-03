"""Лоттар мен фермер қожалықтарын сәйкестендіру алгоритмі.

Скоринг формуласы (0…1):
    score = 0.45 · S_dist + 0.25 · S_cap + 0.20 · S_urg + 0.10 · S_rate
    S_dist = 1 − d / R          — қашықтық (R — фермердің жеткізу радиусы)
    S_cap  = min(1, C_free / W) — фермердің осы аптадағы бос қуаты
    S_urg  — лоттың жарамдылық мерзімі аяқталуға жақын болса, жоғары
    S_rate — серіктестің орташа рейтингі (1…5 → 0…1)
Сәйкессіз (санитарлық ереже, қалдық түрі, радиус) жұптар мүлдем ұсынылмайды.
"""
import math
from datetime import datetime, timedelta

from . import db, rules

W_DIST, W_CAP, W_URG, W_RATE = 0.45, 0.25, 0.20, 0.10


def haversine_km(lat1, lon1, lat2, lon2) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def urgency(expires_at: str, ref: datetime | None = None) -> float:
    ref = ref or db.now()
    hours = (datetime.fromisoformat(expires_at) - ref).total_seconds() / 3600
    if hours <= 0:
        return 0.0
    if hours <= 12:
        return 1.0
    return max(0.2, 1.0 - (hours - 12) / 160)


def avg_rating(org_id: int) -> float | None:
    r = db.query("SELECT AVG(rating) a, COUNT(*) c FROM reviews WHERE to_org=?", (org_id,), one=True)
    return round(r["a"], 2) if r and r["c"] else None


def farm_load_kg(farm_id: int, ref: datetime | None = None) -> float:
    """Фермердің соңғы 7 күндегі қабылдаған немесе қабылдауға келіскен көлемі."""
    ref = ref or db.now()
    since = db.iso(ref - timedelta(days=7))
    r = db.query(
        "SELECT COALESCE(SUM(COALESCE(o.actual_kg, l.weight_kg)), 0) s FROM orders o JOIN lots l ON l.id=o.lot_id "
        "WHERE o.farm_id=? AND o.status IN ('accepted','picked_up','completed') AND o.updated_at >= ?",
        (farm_id, since), one=True)
    return float(r["s"])


def score_pair(lot, rest, farm) -> dict | None:
    accepted = set((farm["accepted_types"] or "").split(","))
    uses = rules.compatible_uses(lot["waste_type"], farm["farm_kind"])
    if lot["waste_type"] not in accepted or not uses:
        return None
    d = haversine_km(rest["lat"], rest["lon"], farm["lat"], farm["lon"])
    if d > farm["radius_km"]:
        return None
    free = max(0.0, farm["capacity_kg_week"] - farm_load_kg(farm["id"]))
    if free <= 0:
        return None
    s_dist = 1 - d / farm["radius_km"]
    s_cap = min(1.0, free / lot["weight_kg"])
    s_urg = urgency(lot["expires_at"])
    rating = avg_rating(farm["id"])
    s_rate = ((rating or 4.0) - 1) / 4
    score = W_DIST * s_dist + W_CAP * s_cap + W_URG * s_urg + W_RATE * s_rate
    return {"farm": farm, "distance_km": round(d, 1), "free_kg": round(free), "uses": sorted(uses),
            "rating": rating, "score": round(score, 3),
            "parts": {"dist": round(s_dist, 2), "cap": round(s_cap, 2), "urg": round(s_urg, 2), "rate": round(s_rate, 2)}}


def recommend_farms(lot_id: int, limit: int = 10) -> list[dict]:
    lot = db.query("SELECT * FROM lots WHERE id=?", (lot_id,), one=True)
    rest = db.query("SELECT * FROM organizations WHERE id=?", (lot["org_id"],), one=True)
    out = []
    for farm in db.query("SELECT * FROM organizations WHERE kind='farm'"):
        s = score_pair(lot, rest, farm)
        if s:
            out.append(s)
    return sorted(out, key=lambda x: -x["score"])[:limit]


def recommend_lots(farm_id: int, limit: int = 20) -> list[dict]:
    farm = db.query("SELECT * FROM organizations WHERE id=?", (farm_id,), one=True)
    out = []
    lots = db.query("SELECT l.*, o.name AS rest_name, o.district FROM lots l JOIN organizations o ON o.id=l.org_id "
                    "WHERE l.status='open' AND l.expires_at > ?", (db.now_iso(),))
    for lot in lots:
        rest = db.query("SELECT * FROM organizations WHERE id=?", (lot["org_id"],), one=True)
        s = score_pair(lot, rest, farm)
        if s:
            s["lot"] = lot
            out.append(s)
    return sorted(out, key=lambda x: -x["score"])[:limit]
