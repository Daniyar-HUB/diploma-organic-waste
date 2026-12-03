"""Тіркелу, кіру және рөлдік қатынауды басқару."""
import functools
import secrets

from flask import Blueprint, abort, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from . import db, rules

bp = Blueprint("auth", __name__)

ROLE_NAMES = {"admin": "Әкімші", "restaurant": "Тамақтану кәсіпорны", "farmer": "Фермер қожалығы"}
DISTRICTS = {
    "Алмалы": (43.250, 76.905), "Медеу": (43.235, 76.960), "Бостандық": (43.220, 76.910),
    "Жетісу": (43.280, 76.920), "Әуезов": (43.230, 76.850), "Түрксіб": (43.330, 76.960),
    "Наурызбай": (43.190, 76.800), "Алатау": (43.270, 76.830),
    "Талғар": (43.305, 77.240), "Іле": (43.415, 77.020), "Қарасай": (43.200, 76.620),
    "Еңбекшіқазақ": (43.360, 77.450),
}


@bp.before_app_request
def load_user():
    uid = session.get("user_id")
    g.user = db.query("SELECT * FROM users WHERE id=?", (uid,), one=True) if uid else None
    g.org = db.query("SELECT * FROM organizations WHERE id=?", (g.user["org_id"],), one=True) \
        if g.user and g.user["org_id"] else None
    g.unread = db.query("SELECT COUNT(*) c FROM notifications WHERE org_id=? AND is_read=0",
                        (g.org["id"],), one=True)["c"] if g.org else 0


@bp.app_context_processor
def inject():
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(16)
    return {"ROLE_NAMES": ROLE_NAMES, "csrf_token": session["csrf"], "WASTE": rules.WASTE_TYPES,
            "USES": rules.USES, "FARM_KINDS": rules.FARM_KINDS, "waste_name": rules.waste_name}


@bp.before_app_request
def check_csrf():
    if request.method == "POST" and not request.path.startswith("/api/") \
            and request.endpoint not in ("auth.login", "auth.register"):
        if request.form.get("csrf") != session.get("csrf"):
            abort(400, "CSRF токені жарамсыз")


def login_required(view):
    @functools.wraps(view)
    def wrapped(*a, **kw):
        if g.user is None:
            return redirect(url_for("auth.login", next=request.path))
        return view(*a, **kw)
    return wrapped


def roles_required(*roles):
    def deco(view):
        @functools.wraps(view)
        @login_required
        def wrapped(*a, **kw):
            if g.user["role"] not in roles:
                flash("Бұл бетке рұқсатыңыз жоқ", "error")
                return redirect(url_for("views.dashboard"))
            return view(*a, **kw)
        return wrapped
    return deco


@bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        u = db.query("SELECT * FROM users WHERE username=?", (request.form.get("username", "").strip(),), one=True)
        if u is None or not check_password_hash(u["password_hash"], request.form.get("password", "")):
            db.audit(request.form.get("username", "?"), "auth.fail", request.remote_addr or "")
            flash("Логин немесе құпиясөз қате", "error")
        else:
            session.clear()
            session["user_id"] = u["id"]
            db.audit(u["username"], "auth.login")
            nxt = request.args.get("next", "")
            return redirect(nxt if nxt.startswith("/") and not nxt.startswith("//") else url_for("views.dashboard"))
    return render_template("login.html")


@bp.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        f = request.form
        kind = f.get("kind")
        username = f.get("username", "").strip()
        errors = []
        if kind not in ("restaurant", "farm"):
            errors.append("Ұйым түрін таңдаңыз")
        if len(username) < 3 or db.query("SELECT 1 FROM users WHERE username=?", (username,), one=True):
            errors.append("Логин кемінде 3 таңба және бірегей болуы керек")
        if len(f.get("password", "")) < 6:
            errors.append("Құпиясөз кемінде 6 таңба")
        bin_ = f.get("bin", "").strip()
        if not (bin_.isdigit() and len(bin_) == 12):
            errors.append("БСН/ЖСН 12 цифрдан тұруы керек")
        district = f.get("district")
        if district not in DISTRICTS:
            errors.append("Ауданды таңдаңыз")
        accepted = [t for t in f.getlist("accepted") if t in rules.WASTE_TYPES]
        if kind == "farm":
            if f.get("farm_kind") not in rules.FARM_KINDS:
                errors.append("Шаруашылық түрін таңдаңыз")
            elif not any(rules.is_compatible(t, f["farm_kind"], set(accepted)) for t in accepted):
                errors.append("Таңдалған қалдық түрлерінің ешқайсысы шаруашылық түріне сәйкес емес")
        if errors:
            for e in errors:
                flash(e, "error")
            return render_template("register.html", districts=DISTRICTS, form=f)
        lat, lon = DISTRICTS[district]
        org_id = db.execute(
            "INSERT INTO organizations (kind, name, bin, address, district, lat, lon, phone, farm_kind, accepted_types, "
            "capacity_kg_week, radius_km, cuisine, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (kind, f["name"].strip(), bin_, f.get("address", "").strip(), district, lat, lon, f.get("phone", ""),
             f.get("farm_kind") if kind == "farm" else None, ",".join(accepted) if kind == "farm" else None,
             float(f.get("capacity") or 500) if kind == "farm" else None,
             float(f.get("radius") or 30) if kind == "farm" else None,
             f.get("cuisine") if kind == "restaurant" else None, db.now_iso()))
        uid = db.execute("INSERT INTO users (username, full_name, password_hash, role, org_id, api_token) VALUES (?,?,?,?,?,?)",
                         (username, f.get("full_name") or username, generate_password_hash(f["password"]),
                          "restaurant" if kind == "restaurant" else "farmer", org_id, secrets.token_hex(20)))
        db.audit(username, "auth.register", f"{kind}: {f['name']}")
        session.clear()
        session["user_id"] = uid
        flash("Тіркелу сәтті аяқталды", "ok")
        return redirect(url_for("views.dashboard"))
    return render_template("register.html", districts=DISTRICTS, form={})


@bp.route("/logout")
def logout():
    if g.user:
        db.audit(g.user["username"], "auth.logout")
    session.clear()
    return redirect(url_for("auth.login"))
