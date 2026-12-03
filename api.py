"""Мобильді қосымша мен сыртқы жүйелерге арналған REST API (JSON).

Аутентификация: `Authorization: Bearer <api_token>` (токен профиль бетінде).
"""
import functools

from flask import Blueprint, g, jsonify, request

from . import db, matching, orders, rules

bp = Blueprint("api", __name__, url_prefix="/api/v1")


def token_required(view):
    @functools.wraps(view)
    def wrapped(*a, **kw):
        auth = request.headers.get("Authorization", "")
        token = auth[7:] if auth.startswith("Bearer ") else ""
        user = db.query("SELECT * FROM users WHERE api_token=?", (token,), one=True) if token else None
        if user is None:
            return jsonify(error="unauthorized"), 401
        g.api_user = user
        g.api_org = db.query("SELECT * FROM organizations WHERE id=?", (user["org_id"],), one=True)
        return view(*a, **kw)
    return wrapped


def lot_json(l):
    return {"id": l["id"], "waste_type": l["waste_type"], "waste_name": rules.waste_name(l["waste_type"]),
            "weight_kg": l["weight_kg"], "price_per_kg": l["price_per_kg"], "expires_at": l["expires_at"],
            "status": l["status"], "description": l["description"], "restaurant_id": l["org_id"]}


@bp.route("/waste-types")
def waste_types():
    return jsonify([{"code": k, "name": v[0], "allowed_uses": sorted(v[1]), "shelf_hours": v[2], "note": v[3]}
                    for k, v in rules.WASTE_TYPES.items()])


@bp.route("/lots")
@token_required
def lots():
    orders.expire_lots()
    return jsonify([lot_json(l) for l in db.query("SELECT * FROM lots WHERE status='open' ORDER BY expires_at")])


@bp.route("/lots", methods=["POST"])
@token_required
def create_lot():
    if g.api_user["role"] != "restaurant":
        return jsonify(error="only restaurants"), 403
    data = request.get_json(silent=True) or {}
    wt = data.get("waste_type")
    try:
        weight = float(data.get("weight_kg", 0))
    except (TypeError, ValueError):
        weight = 0
    if wt not in rules.WASTE_TYPES or not 0 < weight <= 5000:
        return jsonify(error="invalid waste_type or weight_kg"), 400
    from datetime import timedelta
    start = db.now()
    lot_id = db.execute(
        "INSERT INTO lots (org_id, waste_type, weight_kg, price_per_kg, available_from, expires_at, description, status, created_at) "
        "VALUES (?,?,?,?,?,?,?, 'open', ?)",
        (g.api_org["id"], wt, weight, float(data.get("price_per_kg") or 0), db.iso(start),
         db.iso(start + timedelta(hours=rules.WASTE_TYPES[wt][2])), str(data.get("description", ""))[:500], db.now_iso()))
    db.audit(g.api_user["username"], "api.lot.create", f"#{lot_id}")
    return jsonify(id=lot_id), 201


@bp.route("/recommendations")
@token_required
def recommendations():
    if g.api_user["role"] != "farmer":
        return jsonify(error="only farmers"), 403
    return jsonify([{"lot": lot_json(r["lot"]), "score": r["score"], "distance_km": r["distance_km"], "uses": r["uses"]}
                    for r in matching.recommend_lots(g.api_org["id"])])


@bp.route("/impact")
@token_required
def impact():
    return jsonify(orders.impact(g.api_org["id"] if g.api_org else None, g.api_user["role"]))
