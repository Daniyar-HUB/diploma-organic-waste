"""Тапсырыстың өмірлік циклі (күйлер машинасы) және экологиялық әсерді есептеу.

requested → accepted → picked_up → completed
requested → rejected;  requested/accepted → cancelled
"""
from datetime import datetime

from flask import current_app

from . import db, matching, rules

TRANSITIONS = {
    "accept": ({"requested"}, "accepted", "restaurant"),
    "reject": ({"requested"}, "rejected", "restaurant"),
    "pickup": ({"accepted"}, "picked_up", "farmer"),
    "complete": ({"picked_up"}, "completed", "restaurant"),
    "cancel": ({"requested", "accepted"}, "cancelled", "farmer"),
}

STATUS_NAMES = {"requested": "Өтінім", "accepted": "Келісілді", "picked_up": "Алып кетілді",
                "completed": "Аяқталды", "rejected": "Қабылданбады", "cancelled": "Бас тартылды"}
LOT_STATUS = {"open": "Ашық", "reserved": "Броньдалған", "collected": "Тапсырылды",
              "expired": "Мерзімі өтті", "cancelled": "Жойылды"}


class OrderError(Exception):
    pass


def expire_lots():
    db.execute("UPDATE lots SET status='expired' WHERE status='open' AND expires_at <= ?", (db.now_iso(),))


def create_request(lot_id: int, farm_id: int, use_type: str, comment: str = "") -> int:
    lot = db.query("SELECT * FROM lots WHERE id=?", (lot_id,), one=True)
    if lot is None or lot["status"] != "open":
        raise OrderError("Лот қолжетімсіз")
    if datetime.fromisoformat(lot["expires_at"]) <= db.now():
        raise OrderError("Лоттың мерзімі өтіп кеткен")
    farm = db.query("SELECT * FROM organizations WHERE id=? AND kind='farm'", (farm_id,), one=True)
    rest = db.query("SELECT * FROM organizations WHERE id=?", (lot["org_id"],), one=True)
    if use_type not in rules.compatible_uses(lot["waste_type"], farm["farm_kind"]):
        raise OrderError(f"«{rules.waste_name(lot['waste_type'])}» қалдығын "
                         f"«{rules.USES.get(use_type, use_type)}» бағытында пайдалануға болмайды")
    if db.query("SELECT 1 FROM orders WHERE lot_id=? AND farm_id=? AND status IN ('requested','accepted')",
                (lot_id, farm_id), one=True):
        raise OrderError("Бұл лотқа өтінім жіберіп қойғансыз")
    s = matching.score_pair(lot, rest, farm)
    if s is None:
        raise OrderError("Лот сіздің шаруашылығыңызға сәйкес емес (түрі, радиус немесе қуат)")
    oid = db.execute(
        "INSERT INTO orders (lot_id, farm_id, use_type, status, distance_km, score, comment, created_at, updated_at) "
        "VALUES (?,?,?, 'requested', ?,?,?,?,?)",
        (lot_id, farm_id, use_type, s["distance_km"], s["score"], comment, db.now_iso(), db.now_iso()))
    db.notify(rest["id"], f"{farm['name']} «{rules.waste_name(lot['waste_type'])}» лотына өтінім жіберді", f"/lots/{lot_id}")
    return oid


def transition(order_id: int, action: str, org_id: int, role: str, pickup_time: str = "", actual_kg=None) -> str:
    if action not in TRANSITIONS:
        raise OrderError("Белгісіз әрекет")
    allowed_from, new_status, who = TRANSITIONS[action]
    o = db.query("SELECT o.*, l.org_id AS rest_id, l.weight_kg, l.waste_type, l.id AS lid FROM orders o "
                 "JOIN lots l ON l.id=o.lot_id WHERE o.id=?", (order_id,), one=True)
    if o is None:
        raise OrderError("Тапсырыс табылмады")
    owner = o["rest_id"] if who == "restaurant" else o["farm_id"]
    if role != "admin" and (role != who or org_id != owner):
        raise OrderError("Бұл әрекетке рұқсатыңыз жоқ")
    if o["status"] not in allowed_from:
        raise OrderError(f"«{STATUS_NAMES[o['status']]}» күйінен бұл әрекетті орындау мүмкін емес")

    extra_sql, extra = "", []
    if action == "accept":
        if not pickup_time:
            raise OrderError("Алып кету уақытын көрсетіңіз")
        extra_sql, extra = ", pickup_time=?", [pickup_time]
        db.execute("UPDATE lots SET status='reserved' WHERE id=?", (o["lid"],))
        # басқа өтінімдерді автоматты түрде қабылдамау
        for other in db.query("SELECT id, farm_id FROM orders WHERE lot_id=? AND id<>? AND status='requested'",
                              (o["lid"], order_id)):
            db.execute("UPDATE orders SET status='rejected', updated_at=? WHERE id=?", (db.now_iso(), other["id"]))
            db.notify(other["farm_id"], "Лот басқа шаруашылыққа берілді", f"/lots/{o['lid']}")
    elif action == "complete":
        try:
            kg = float(actual_kg)
        except (TypeError, ValueError):
            raise OrderError("Нақты салмақты енгізіңіз") from None
        if not 0 < kg <= o["weight_kg"] * 1.2:
            raise OrderError("Нақты салмақ лоттың салмағынан тым өзгеше")
        extra_sql, extra = ", actual_kg=?", [kg]
        db.execute("UPDATE lots SET status='collected' WHERE id=?", (o["lid"],))
    elif action == "cancel" and o["status"] == "accepted":
        db.execute("UPDATE lots SET status='open' WHERE id=?", (o["lid"],))

    db.execute(f"UPDATE orders SET status=?, updated_at=?{extra_sql} WHERE id=?",
               [new_status, db.now_iso(), *extra, order_id])
    target = o["farm_id"] if who == "restaurant" else o["rest_id"]
    db.notify(target, f"Тапсырыс №{order_id}: {STATUS_NAMES[new_status]}", "/orders")
    return new_status


def co2_saved(kg: float) -> float:
    return round(kg * current_app.config["CO2_FACTOR"], 1)


def impact(org_id: int | None = None, role: str | None = None) -> dict:
    where, args = "o.status='completed'", []
    if role == "restaurant":
        where += " AND l.org_id=?"; args.append(org_id)
    elif role == "farmer":
        where += " AND o.farm_id=?"; args.append(org_id)
    tot = db.query(f"SELECT COUNT(*) n, COALESCE(SUM(o.actual_kg),0) kg, COALESCE(SUM(o.actual_kg*l.price_per_kg),0) money, "
                   f"COALESCE(AVG(o.distance_km),0) dist FROM orders o JOIN lots l ON l.id=o.lot_id WHERE {where}",
                   args, one=True)
    by_type = db.query(f"SELECT l.waste_type t, SUM(o.actual_kg) kg FROM orders o JOIN lots l ON l.id=o.lot_id "
                       f"WHERE {where} GROUP BY l.waste_type ORDER BY kg DESC", args)
    by_use = db.query(f"SELECT o.use_type u, SUM(o.actual_kg) kg FROM orders o JOIN lots l ON l.id=o.lot_id "
                      f"WHERE {where} GROUP BY o.use_type ORDER BY kg DESC", args)
    by_month = db.query(f"SELECT substr(o.updated_at,1,7) m, SUM(o.actual_kg) kg FROM orders o JOIN lots l ON l.id=o.lot_id "
                        f"WHERE {where} GROUP BY m ORDER BY m", args)
    return {"orders": tot["n"], "kg": round(tot["kg"], 1), "co2": co2_saved(tot["kg"]), "money": round(tot["money"]),
            "avg_dist": round(tot["dist"], 1),
            "by_type": [(rules.waste_name(r["t"]), r["kg"]) for r in by_type],
            "by_use": [(rules.USES.get(r["u"], r["u"]), r["kg"]) for r in by_use],
            "by_month": [(r["m"], r["kg"]) for r in by_month]}
