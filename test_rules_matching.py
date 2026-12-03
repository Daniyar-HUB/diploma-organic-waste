"""Санитарлық ережелер мен сәйкестендіру алгоритмінің тесттері."""
from app import db, matching, rules


def test_sanitary_rules():
    assert rules.is_compatible("veg", "livestock", {"veg"})
    assert not rules.is_compatible("cooked", "livestock", {"cooked"})   # пісірілген тамақ мал азығына болмайды
    assert not rules.is_compatible("meat", "compost", {"meat"})          # ет тек биогазға
    assert rules.compatible_uses("meat", "biogas") == {"biogas"}
    assert not rules.is_compatible("veg", "livestock", {"bread"})        # фермер бұл түрді қабылдамайды


def test_haversine_known_distance():
    d = matching.haversine_km(43.238, 76.889, 43.305, 77.210)            # Алматы → Талғар маңы
    assert 25 < d < 30


def test_urgency_monotonic():
    from datetime import timedelta
    ref = db.now()
    assert matching.urgency(db.iso(ref + timedelta(hours=5)), ref) == 1.0
    assert matching.urgency(db.iso(ref + timedelta(hours=60)), ref) < 1.0
    assert matching.urgency(db.iso(ref - timedelta(hours=1)), ref) == 0.0


def test_recommendations_respect_rules_and_radius(app):
    with app.app_context():
        meat_lot = db.query("SELECT id FROM lots WHERE status='open' AND waste_type='meat'", one=True)["id"]
        recs = matching.recommend_farms(meat_lot)
        assert recs and all(r["farm"]["farm_kind"] == "biogas" for r in recs)
        veg_lot = db.query("SELECT id FROM lots WHERE status='open' AND waste_type='veg'", one=True)["id"]
        recs = matching.recommend_farms(veg_lot)
        assert len(recs) >= 3
        assert recs == sorted(recs, key=lambda r: -r["score"])
        assert all(r["distance_km"] <= r["farm"]["radius_km"] for r in recs)


def test_capacity_exhausted_excludes_farm(app):
    with app.app_context():
        farm = db.query("SELECT * FROM organizations WHERE farm_kind='vermi'", one=True)
        db.execute("UPDATE organizations SET capacity_kg_week=1 WHERE id=?", (farm["id"],))
        db.execute("INSERT INTO lots (org_id, waste_type, weight_kg, available_from, expires_at, status, created_at) "
                   "VALUES (1,'coffee',5,?,?,'collected',?)", (db.now_iso(), db.now_iso(), db.now_iso()))
        lid = db.query("SELECT MAX(id) m FROM lots", one=True)["m"]
        db.execute("INSERT INTO orders (lot_id, farm_id, use_type, status, actual_kg, created_at, updated_at) "
                   "VALUES (?,?,'vermi','completed',5,?,?)", (lid, farm["id"], db.now_iso(), db.now_iso()))
        coffee = db.query("SELECT id FROM lots WHERE status='open' AND waste_type='coffee'", one=True)["id"]
        assert farm["id"] not in [r["farm"]["id"] for r in matching.recommend_farms(coffee)]
