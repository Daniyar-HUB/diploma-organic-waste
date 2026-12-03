"""Веб-интерфейс беттері."""
from datetime import timedelta

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from . import db, matching, orders, rules
from .auth import DISTRICTS, login_required, roles_required

bp = Blueprint("views", __name__)


@bp.app_context_processor
def inject_status():
    return {"STATUS_NAMES": orders.STATUS_NAMES, "LOT_STATUS": orders.LOT_STATUS}


def who():
    return g.user["username"] if g.user else "anon"


# ------------------------------------------------------------------ басты бет

@bp.route("/")
@login_required
def dashboard():
    orders.expire_lots()
    role = g.user["role"]
    ctx = {"impact": orders.impact(g.org["id"] if g.org else None, role)}
    if role == "restaurant":
        ctx["my_lots"] = db.query("SELECT l.*, (SELECT COUNT(*) FROM orders o WHERE o.lot_id=l.id AND o.status='requested') req "
                                  "FROM lots l WHERE l.org_id=? AND l.status IN ('open','reserved') ORDER BY l.expires_at",
                                  (g.org["id"],))
        ctx["pending"] = db.query("SELECT o.*, l.waste_type, l.weight_kg, f.name farm_name FROM orders o JOIN lots l ON l.id=o.lot_id "
                                  "JOIN organizations f ON f.id=o.farm_id WHERE l.org_id=? AND o.status IN ('requested','accepted','picked_up') "
                                  "ORDER BY o.created_at DESC", (g.org["id"],))
    elif role == "farmer":
        ctx["recs"] = matching.recommend_lots(g.org["id"], limit=6)
        ctx["pending"] = db.query("SELECT o.*, l.waste_type, l.weight_kg, r.name rest_name FROM orders o JOIN lots l ON l.id=o.lot_id "
                                  "JOIN organizations r ON r.id=l.org_id WHERE o.farm_id=? AND o.status IN ('requested','accepted','picked_up') "
                                  "ORDER BY o.created_at DESC", (g.org["id"],))
        ctx["load"] = matching.farm_load_kg(g.org["id"])
    else:
        ctx["counts"] = {
            "rest": db.query("SELECT COUNT(*) c FROM organizations WHERE kind='restaurant'", one=True)["c"],
            "farm": db.query("SELECT COUNT(*) c FROM organizations WHERE kind='farm'", one=True)["c"],
            "open": db.query("SELECT COUNT(*) c FROM lots WHERE status='open'", one=True)["c"],
            "active": db.query("SELECT COUNT(*) c FROM orders WHERE status IN ('requested','accepted','picked_up')", one=True)["c"],
        }
        ctx["recent"] = db.query("SELECT * FROM audit_log ORDER BY id DESC LIMIT 8")
    return render_template("dashboard.html", **ctx)


# ------------------------------------------------------------------ лоттар

@bp.route("/lots")
@login_required
def lots():
    orders.expire_lots()
    wt, district, status = request.args.get("type", ""), request.args.get("district", ""), request.args.get("status", "open")
    sql = ("SELECT l.*, o.name rest_name, o.district FROM lots l JOIN organizations o ON o.id=l.org_id WHERE 1=1")
    args = []
    if wt in rules.WASTE_TYPES:
        sql += " AND l.waste_type=?"; args.append(wt)
    if district:
        sql += " AND o.district=?"; args.append(district)
    if status in orders.LOT_STATUS:
        sql += " AND l.status=?"; args.append(status)
    if g.user["role"] == "restaurant" and request.args.get("mine"):
        sql += " AND l.org_id=?"; args.append(g.org["id"])
    rows = db.query(sql + " ORDER BY l.expires_at LIMIT 200", args)
    return render_template("lots.html", lots=rows, districts=DISTRICTS, f=request.args)


@bp.route("/lots/new", methods=["GET", "POST"])
@roles_required("restaurant")
def lot_new():
    if request.method == "POST":
        f = request.form
        try:
            wt = f["waste_type"]
            if wt not in rules.WASTE_TYPES:
                raise ValueError("Қалдық түрі қате")
            weight = float(f["weight_kg"])
            if not 0 < weight <= 5000:
                raise ValueError("Салмақ 0-ден 5000 кг-ға дейін")
            price = max(0.0, float(f.get("price_per_kg") or 0))
            hours = min(float(f.get("hours") or rules.WASTE_TYPES[wt][2]), rules.WASTE_TYPES[wt][2])
        except (ValueError, KeyError) as exc:
            flash(f"Қате: {exc}", "error")
            return render_template("lot_new.html")
        start = db.now()
        lot_id = db.execute(
            "INSERT INTO lots (org_id, waste_type, weight_kg, price_per_kg, available_from, expires_at, description, status, created_at) "
            "VALUES (?,?,?,?,?,?,?, 'open', ?)",
            (g.org["id"], wt, weight, price, db.iso(start), db.iso(start + timedelta(hours=hours)),
             f.get("description", "").strip(), db.now_iso()))
        db.audit(who(), "lot.create", f"#{lot_id} {rules.waste_name(wt)} {weight} кг")
        for r in matching.recommend_farms(lot_id, limit=3):
            db.notify(r["farm"]["id"], f"Жаңа лот: {rules.waste_name(wt)}, {weight:g} кг, {r['distance_km']} км қашықтықта",
                      f"/lots/{lot_id}")
        flash("Лот жарияланды. Ең сәйкес 3 шаруашылыққа хабарлама жіберілді", "ok")
        return redirect(url_for("views.lot_detail", lot_id=lot_id))
    return render_template("lot_new.html")


@bp.route("/lots/<int:lot_id>", methods=["GET", "POST"])
@login_required
def lot_detail(lot_id):
    orders.expire_lots()
    lot = db.query("SELECT l.*, o.name rest_name, o.address, o.district, o.phone FROM lots l "
                   "JOIN organizations o ON o.id=l.org_id WHERE l.id=?", (lot_id,), one=True) or abort(404)
    if request.method == "POST":
        action = request.form.get("action")
        try:
            if action == "request" and g.user["role"] == "farmer":
                orders.create_request(lot_id, g.org["id"], request.form.get("use_type", ""), request.form.get("comment", ""))
                db.audit(who(), "order.request", f"lot #{lot_id}")
                flash("Өтінім жіберілді", "ok")
            elif action == "cancel_lot" and g.org and g.org["id"] == lot["org_id"] and lot["status"] == "open":
                db.execute("UPDATE lots SET status='cancelled' WHERE id=?", (lot_id,))
                db.audit(who(), "lot.cancel", f"#{lot_id}")
                flash("Лот жойылды", "ok")
            else:
                abort(403)
        except orders.OrderError as exc:
            flash(str(exc), "error")
        return redirect(url_for("views.lot_detail", lot_id=lot_id))
    is_owner = g.org is not None and g.org["id"] == lot["org_id"]
    recs = matching.recommend_farms(lot_id) if (is_owner or g.user["role"] == "admin") else []
    my_fit = None
    if g.user["role"] == "farmer":
        rest = db.query("SELECT * FROM organizations WHERE id=?", (lot["org_id"],), one=True)
        my_fit = matching.score_pair(lot, rest, g.org)
    lot_orders = db.query("SELECT o.*, f.name farm_name FROM orders o JOIN organizations f ON f.id=o.farm_id "
                          "WHERE o.lot_id=? ORDER BY o.score DESC", (lot_id,)) if (is_owner or g.user["role"] == "admin") else []
    return render_template("lot_detail.html", lot=lot, recs=recs, my_fit=my_fit, is_owner=is_owner,
                           lot_orders=lot_orders, rule=rules.WASTE_TYPES[lot["waste_type"]])


# ------------------------------------------------------------------ тапсырыстар

@bp.route("/orders", methods=["GET", "POST"])
@login_required
def orders_page():
    if request.method == "POST":
        try:
            new = orders.transition(int(request.form["order_id"]), request.form["action"],
                                    g.org["id"] if g.org else 0, g.user["role"],
                                    request.form.get("pickup_time", ""), request.form.get("actual_kg"))
            db.audit(who(), f"order.{request.form['action']}", f"#{request.form['order_id']} → {new}")
            flash(f"Тапсырыс күйі: {orders.STATUS_NAMES[new]}", "ok")
        except orders.OrderError as exc:
            flash(str(exc), "error")
        return redirect(url_for("views.orders_page"))
    sql = ("SELECT o.*, l.waste_type, l.weight_kg, l.price_per_kg, l.org_id rest_id, r.name rest_name, f.name farm_name, "
           "(SELECT COUNT(*) FROM reviews v WHERE v.order_id=o.id AND v.from_org=?) reviewed "
           "FROM orders o JOIN lots l ON l.id=o.lot_id JOIN organizations r ON r.id=l.org_id JOIN organizations f ON f.id=o.farm_id ")
    oid = g.org["id"] if g.org else 0
    if g.user["role"] == "restaurant":
        rows = db.query(sql + "WHERE l.org_id=? ORDER BY o.updated_at DESC LIMIT 100", (oid, oid))
    elif g.user["role"] == "farmer":
        rows = db.query(sql + "WHERE o.farm_id=? ORDER BY o.updated_at DESC LIMIT 100", (oid, oid))
    else:
        rows = db.query(sql + "ORDER BY o.updated_at DESC LIMIT 100", (oid,))
    return render_template("orders.html", orders=rows)


@bp.route("/orders/<int:order_id>/review", methods=["POST"])
@roles_required("restaurant", "farmer")
def review(order_id):
    o = db.query("SELECT o.*, l.org_id rest_id FROM orders o JOIN lots l ON l.id=o.lot_id WHERE o.id=?", (order_id,), one=True)
    if o is None or o["status"] != "completed" or g.org["id"] not in (o["rest_id"], o["farm_id"]):
        abort(403)
    to_org = o["farm_id"] if g.org["id"] == o["rest_id"] else o["rest_id"]
    rating = int(request.form.get("rating", 5))
    if not 1 <= rating <= 5:
        abort(400)
    try:
        db.execute("INSERT INTO reviews (order_id, from_org, to_org, rating, text, created_at) VALUES (?,?,?,?,?,?)",
                   (order_id, g.org["id"], to_org, rating, request.form.get("text", "")[:300], db.now_iso()))
        flash("Пікір сақталды", "ok")
    except Exception:  # noqa: BLE001
        flash("Пікір бұрын қалдырылған", "error")
    return redirect(url_for("views.orders_page"))


# ------------------------------------------------------------------ ұйымдар, карта, аналитика

@bp.route("/organizations")
@login_required
def organizations():
    kind = request.args.get("kind", "farm")
    rows = db.query("SELECT * FROM organizations WHERE kind=? ORDER BY name", (kind if kind in ("farm", "restaurant") else "farm",))
    data = [dict(r, rating=matching.avg_rating(r["id"])) for r in rows]
    return render_template("organizations.html", orgs=data, kind=kind)


@bp.route("/organizations/<int:org_id>")
@login_required
def org_detail(org_id):
    o = db.query("SELECT * FROM organizations WHERE id=?", (org_id,), one=True) or abort(404)
    reviews = db.query("SELECT v.*, f.name from_name FROM reviews v JOIN organizations f ON f.id=v.from_org "
                       "WHERE v.to_org=? ORDER BY v.id DESC LIMIT 10", (org_id,))
    return render_template("org_detail.html", o=o, rating=matching.avg_rating(org_id), reviews=reviews,
                           impact=orders.impact(org_id, "restaurant" if o["kind"] == "restaurant" else "farmer"),
                           load=matching.farm_load_kg(org_id) if o["kind"] == "farm" else 0)


@bp.route("/map")
@login_required
def map_page():
    orgs = db.query("SELECT * FROM organizations")
    open_counts = {r["org_id"]: r["c"] for r in db.query("SELECT org_id, COUNT(*) c FROM lots WHERE status='open' GROUP BY org_id")}
    lat0, lat1 = min(o["lat"] for o in orgs) - 0.03, max(o["lat"] for o in orgs) + 0.03
    lon0, lon1 = min(o["lon"] for o in orgs) - 0.05, max(o["lon"] for o in orgs) + 0.05
    W, H = 900, 520
    pts = [{"o": o, "x": round((o["lon"] - lon0) / (lon1 - lon0) * W), "y": round((lat1 - o["lat"]) / (lat1 - lat0) * H),
            "open": open_counts.get(o["id"], 0)} for o in orgs]
    links = db.query("SELECT r.lat rlat, r.lon rlon, f.lat flat, f.lon flon, COUNT(*) c FROM orders o "
                     "JOIN lots l ON l.id=o.lot_id JOIN organizations r ON r.id=l.org_id JOIN organizations f ON f.id=o.farm_id "
                     "WHERE o.status='completed' GROUP BY r.id, f.id")
    lines = [{"x1": round((k["rlon"] - lon0) / (lon1 - lon0) * W), "y1": round((lat1 - k["rlat"]) / (lat1 - lat0) * H),
              "x2": round((k["flon"] - lon0) / (lon1 - lon0) * W), "y2": round((lat1 - k["flat"]) / (lat1 - lat0) * H),
              "w": min(6, 1 + k["c"] / 3)} for k in links]
    return render_template("map.html", pts=pts, lines=lines, W=W, H=H)


@bp.route("/analytics")
@login_required
def analytics():
    role = g.user["role"]
    imp = orders.impact(g.org["id"] if g.org else None, role)
    return render_template("analytics.html", imp=imp, co2_factor=__import__("flask").current_app.config["CO2_FACTOR"])


@bp.route("/rules")
@login_required
def rules_page():
    return render_template("rules.html")


@bp.route("/notifications")
@roles_required("restaurant", "farmer")
def notifications():
    rows = db.query("SELECT * FROM notifications WHERE org_id=? ORDER BY id DESC LIMIT 50", (g.org["id"],))
    db.execute("UPDATE notifications SET is_read=1 WHERE org_id=?", (g.org["id"],))
    return render_template("notifications.html", rows=rows)


@bp.route("/profile")
@login_required
def profile():
    return render_template("profile.html")


@bp.route("/audit")
@roles_required("admin")
def audit_page():
    return render_template("audit.html", rows=db.query("SELECT * FROM audit_log ORDER BY id DESC LIMIT 300"))
