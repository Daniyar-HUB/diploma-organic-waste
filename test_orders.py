"""Тапсырыстың өмірлік циклі мен рұқсаттардың тесттері."""
import pytest

from app import db, orders


def _ids(app):
    with app.app_context():
        lot = db.query("SELECT * FROM lots WHERE status='open' AND waste_type='veg' AND org_id=1", one=True)
        bereke = db.query("SELECT id FROM organizations WHERE name LIKE '%Береке%'", one=True)["id"]
        biogas = db.query("SELECT id FROM organizations WHERE farm_kind='biogas'", one=True)["id"]
        return lot["id"], bereke, biogas


def test_full_lifecycle(app):
    lot_id, bereke, biogas = _ids(app)
    with app.app_context():
        o1 = orders.create_request(lot_id, bereke, "feed")
        o2 = orders.create_request(lot_id, biogas, "biogas")
        assert orders.transition(o1, "accept", 1, "restaurant", pickup_time="2030-01-01T10:00") == "accepted"
        assert db.query("SELECT status FROM orders WHERE id=?", (o2,), one=True)["status"] == "rejected"
        assert db.query("SELECT status FROM lots WHERE id=?", (lot_id,), one=True)["status"] == "reserved"
        assert orders.transition(o1, "pickup", bereke, "farmer") == "picked_up"
        assert orders.transition(o1, "complete", 1, "restaurant", actual_kg=44) == "completed"
        assert db.query("SELECT status FROM lots WHERE id=?", (lot_id,), one=True)["status"] == "collected"


def test_forbidden_use_and_wrong_actor(app):
    lot_id, bereke, biogas = _ids(app)
    with app.app_context():
        cooked = db.query("SELECT id FROM lots WHERE status='open' AND waste_type='cooked'", one=True)["id"]
        with pytest.raises(orders.OrderError):
            orders.create_request(cooked, bereke, "feed")           # пісірілген тамақты малға беруге болмайды
        oid = orders.create_request(lot_id, bereke, "feed")
        with pytest.raises(orders.OrderError):
            orders.transition(oid, "accept", bereke, "farmer", pickup_time="2030-01-01T10:00")  # фермер өзі келісе алмайды
        with pytest.raises(orders.OrderError):
            orders.transition(oid, "complete", 1, "restaurant", actual_kg=10)                    # күйлер ретін бұзу
        with pytest.raises(orders.OrderError):
            orders.create_request(lot_id, bereke, "feed")                                         # қайталанған өтінім


def test_impact_and_co2(app):
    with app.app_context():
        imp = orders.impact()
        assert imp["orders"] == 70 and imp["kg"] > 0
        assert imp["co2"] == round(imp["kg"] * app.config["CO2_FACTOR"], 1)


def test_web_flow_and_csrf(client):
    from tests.conftest import csrf, login
    assert client.get("/").status_code == 302
    login(client, "bereke", "farm123")
    token = csrf(client)
    assert client.post("/lots/1", data={"action": "request", "use_type": "feed"}).status_code == 400   # CSRF жоқ
    assert client.get("/lots/new").status_code == 302                                                    # фермер лот жариялай алмайды
    assert client.get("/audit").status_code == 302


def test_api_token_and_validation(client):
    h = {"Authorization": "Bearer demo-token-dastarkhan"}
    assert client.get("/api/v1/lots").status_code == 401
    assert client.get("/api/v1/lots", headers=h).status_code == 200
    assert client.post("/api/v1/lots", json={"waste_type": "xxx", "weight_kg": 5}, headers=h).status_code == 400
    assert client.post("/api/v1/lots", json={"waste_type": "veg", "weight_kg": 12}, headers=h).status_code == 201
    hf = {"Authorization": "Bearer demo-token-bereke"}
    assert client.get("/api/v1/recommendations", headers=hf).status_code == 200
    assert client.post("/api/v1/lots", json={"waste_type": "veg", "weight_kg": 12}, headers=hf).status_code == 403


def test_register_validation(client):
    r = client.post("/register", data={"kind": "farm", "name": "Тест", "bin": "123", "district": "Іле",
                                       "username": "newfarm", "password": "secret1", "farm_kind": "livestock",
                                       "accepted": ["cooked"]})
    assert "12 цифр".encode() in r.data and "сәйкес емес".encode() in r.data
    r = client.post("/register", data={"kind": "farm", "name": "Тест", "bin": "123456789012", "district": "Іле",
                                       "username": "newfarm", "password": "secret1", "farm_kind": "livestock",
                                       "accepted": ["veg"], "capacity": "400", "radius": "30"})
    assert r.status_code == 302
