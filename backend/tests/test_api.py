"""
tests/test_api.py
Integration, input-validation, and authentication tests for all Flask API endpoints.
"""

import pytest
import json
import os
import sys
from datetime import datetime, timedelta, timezone
import jwt

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app, db
from ml.predict import validate_input
from models.db_models import PredictionHistory, User

VALID_PAYLOAD = {
    "pregnancies":              2,
    "glucose":                  148,
    "bloodPressure":            72,
    "skinThickness":            35,
    "insulin":                  0,
    "bmi":                      33.6,
    "diabetesPedigreeFunction": 0.627,
    "age":                      50,
}


@pytest.fixture(scope="module")
def app_instance():
    """Create a Flask app configured with an in-memory SQLite database."""
    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        "RATELIMIT_ENABLED": False,
    })
    with app.app_context():
        db.create_all()
        yield app


@pytest.fixture(scope="module")
def client(app_instance):
    """Create a test Flask client."""
    with app_instance.test_client() as client:
        yield client


@pytest.fixture(scope="module")
def auth_headers(client):
    """Register a test user and return Bearer Authorization headers."""
    resp = client.post(
        "/api/auth/register",
        data=json.dumps({
            "username": "primary_tester",
            "email": "primary_tester@example.com",
            "password": "Password123",
        }),
        content_type="application/json",
    )
    assert resp.status_code == 201
    token = resp.get_json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


# ── Health Endpoint ────────────────────────────────────────────────────────────

def test_health_check(client):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["status"] == "ok"


# ── Authentication & Password Security ─────────────────────────────────────────

def test_register_hashes_password_and_returns_token(client, app_instance):
    """Registration should hash passwords with bcrypt and never leak password_hash."""
    resp = client.post(
        "/api/auth/register",
        data=json.dumps({
            "username": "alice_sec",
            "email": "Alice.Sec@example.com",
            "password": "StrongPassword1",
        }),
        content_type="application/json",
    )
    assert resp.status_code == 201
    data = resp.get_json()
    assert "access_token" in data
    assert data["token_type"] == "Bearer"
    assert data["user"]["email"] == "alice.sec@example.com"
    assert "password_hash" not in data["user"]
    assert "password" not in data["user"]

    with app_instance.app_context():
        user = User.query.filter_by(email="alice.sec@example.com").first()
        assert user is not None
        assert user.password_hash != "StrongPassword1"
        assert user.password_hash.startswith("$2b$")
        assert user.check_password("StrongPassword1") is True
        assert user.check_password("WrongPassword1") is False


def test_register_duplicate_rejected(client):
    """Duplicate username or email should return 409 Conflict."""
    resp = client.post(
        "/api/auth/register",
        data=json.dumps({
            "username": "alice_sec",
            "email": "new_email@example.com",
            "password": "StrongPassword1",
        }),
        content_type="application/json",
    )
    assert resp.status_code == 409


def test_register_weak_password_and_invalid_email_rejected(client):
    """Weak passwords and invalid emails should return 422."""
    resp = client.post(
        "/api/auth/register",
        data=json.dumps({
            "username": "ab",
            "email": "not-an-email",
            "password": "short",
        }),
        content_type="application/json",
    )
    assert resp.status_code == 422
    assert len(resp.get_json()["details"]) == 3


def test_login_success_and_failures(client):
    """Valid login returns token; wrong password or unknown email return generic 401."""
    ok_resp = client.post(
        "/api/auth/login",
        data=json.dumps({"email": "alice.sec@example.com", "password": "StrongPassword1"}),
        content_type="application/json",
    )
    assert ok_resp.status_code == 200
    assert "access_token" in ok_resp.get_json()

    bad_pwd = client.post(
        "/api/auth/login",
        data=json.dumps({"email": "alice.sec@example.com", "password": "WrongPassword1"}),
        content_type="application/json",
    )
    bad_user = client.post(
        "/api/auth/login",
        data=json.dumps({"email": "nobody@example.com", "password": "StrongPassword1"}),
        content_type="application/json",
    )
    assert bad_pwd.status_code == 401
    assert bad_user.status_code == 401
    assert bad_pwd.get_json()["error"] == bad_user.get_json()["error"]


def test_auth_me_and_token_validation(client, auth_headers, app_instance):
    """GET /api/auth/me requires a valid, non-expired, non-tampered JWT."""
    ok = client.get("/api/auth/me", headers=auth_headers)
    assert ok.status_code == 200
    assert ok.get_json()["user"]["username"] == "primary_tester"

    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer invalid.jwt.token"}).status_code == 401

    expired_token = jwt.encode(
        {
            "sub": "1",
            "username": "primary_tester",
            "type": "access",
            "iat": datetime.now(timezone.utc) - timedelta(hours=2),
            "exp": datetime.now(timezone.utc) - timedelta(hours=1),
        },
        app_instance.config["SECRET_KEY"],
        algorithm="HS256",
    )
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {expired_token}"}).status_code == 401


def test_protected_endpoints_require_auth(client):
    """Private prediction and history endpoints must reject unauthenticated requests."""
    assert client.post("/api/predict", data=json.dumps(VALID_PAYLOAD), content_type="application/json").status_code == 401
    assert client.get("/api/history").status_code == 401
    assert client.get("/api/history/1").status_code == 401
    assert client.delete("/api/history/1").status_code == 401
    assert client.delete("/api/history").status_code == 401


# ── Predict Endpoint ───────────────────────────────────────────────────────────

def test_predict_valid(client, auth_headers):
    """Valid input should return 200 with a complete prediction response."""
    model_path = os.path.join("saved_models", "XGBoost_model.pkl")
    if not os.path.exists(model_path):
        pytest.skip("Models not trained — run python ml/train.py first.")

    resp = client.post(
        "/api/predict",
        headers=auth_headers,
        data=json.dumps(VALID_PAYLOAD),
        content_type="application/json",
    )

    assert resp.status_code == 200
    data = resp.get_json()

    assert "prediction" in data
    assert "probability" in data
    assert "risk_label" in data
    assert "risk_category" in data
    assert "shap_values" in data
    assert "top_factors" in data
    assert "recommendation" in data

    assert 0 <= data["probability"] <= 100
    assert data["prediction"] in (0, 1)
    assert len(data["shap_values"]) == 8


def test_predict_missing_required_field(client, auth_headers):
    """Missing required fields should return 422 Unprocessable Entity."""
    payload = {"glucose": 148, "bmi": 33.6}
    resp = client.post(
        "/api/predict",
        headers=auth_headers,
        data=json.dumps(payload),
        content_type="application/json",
    )
    assert resp.status_code == 422
    data = resp.get_json()
    assert "error" in data
    assert "details" in data


def test_predict_empty_object(client, auth_headers):
    """Empty JSON object should return 422 with required-field errors."""
    resp = client.post(
        "/api/predict",
        headers=auth_headers,
        data=json.dumps({}),
        content_type="application/json",
    )
    assert resp.status_code == 422
    assert len(resp.get_json()["details"]) == 6


def test_predict_null_required_field(client, auth_headers):
    """Explicit null on a required field should return 422."""
    payload = {**VALID_PAYLOAD, "glucose": None}
    resp = client.post(
        "/api/predict",
        headers=auth_headers,
        data=json.dumps(payload),
        content_type="application/json",
    )
    assert resp.status_code == 422


def test_predict_null_optional_field(client, auth_headers):
    """Explicit null on an optional field should return 422."""
    payload = {**VALID_PAYLOAD, "insulin": None}
    resp = client.post(
        "/api/predict",
        headers=auth_headers,
        data=json.dumps(payload),
        content_type="application/json",
    )
    assert resp.status_code == 422


def test_predict_out_of_range_high(client, auth_headers):
    """Above-max glucose value should return 422."""
    payload = {**VALID_PAYLOAD, "glucose": 999}
    resp = client.post(
        "/api/predict",
        headers=auth_headers,
        data=json.dumps(payload),
        content_type="application/json",
    )
    assert resp.status_code == 422


def test_predict_out_of_range_low(client, auth_headers):
    """Below-min age or negative pregnancies should return 422."""
    payload = {**VALID_PAYLOAD, "age": 0, "pregnancies": -1}
    resp = client.post(
        "/api/predict",
        headers=auth_headers,
        data=json.dumps(payload),
        content_type="application/json",
    )
    assert resp.status_code == 422


def test_predict_non_numeric(client, auth_headers):
    """Non-numeric string value should return 422."""
    payload = {**VALID_PAYLOAD, "glucose": "not-a-number"}
    resp = client.post(
        "/api/predict",
        headers=auth_headers,
        data=json.dumps(payload),
        content_type="application/json",
    )
    assert resp.status_code == 422


def test_predict_numeric_string_rejected(client, auth_headers):
    """String-encoded numbers should be rejected as non-numeric."""
    payload = {**VALID_PAYLOAD, "glucose": "148"}
    resp = client.post(
        "/api/predict",
        headers=auth_headers,
        data=json.dumps(payload),
        content_type="application/json",
    )
    assert resp.status_code == 422


def test_predict_boolean_rejected(client, auth_headers):
    """Booleans (true/false) must not be accepted as 1/0 numbers."""
    payload = {**VALID_PAYLOAD, "pregnancies": True}
    resp = client.post(
        "/api/predict",
        headers=auth_headers,
        data=json.dumps(payload),
        content_type="application/json",
    )
    assert resp.status_code == 422


def test_predict_unknown_field_rejected(client, auth_headers):
    """Unexpected extra fields should return 422."""
    payload = {**VALID_PAYLOAD, "admin": True}
    resp = client.post(
        "/api/predict",
        headers=auth_headers,
        data=json.dumps(payload),
        content_type="application/json",
    )
    assert resp.status_code == 422


def test_predict_nan_value(client, auth_headers):
    """NaN values should be rejected."""
    payload = {**VALID_PAYLOAD, "glucose": float("nan")}
    resp = client.post(
        "/api/predict",
        headers=auth_headers,
        data=json.dumps(payload),
        content_type="application/json",
    )
    assert resp.status_code == 422


def test_predict_positive_infinite_value(client, auth_headers):
    """Positive Infinity values should be rejected."""
    payload = {**VALID_PAYLOAD, "glucose": float("inf")}
    resp = client.post(
        "/api/predict",
        headers=auth_headers,
        data=json.dumps(payload),
        content_type="application/json",
    )
    assert resp.status_code == 422


def test_predict_negative_infinite_value(client, auth_headers):
    """Negative Infinity values should be rejected."""
    payload = {**VALID_PAYLOAD, "glucose": float("-inf")}
    resp = client.post(
        "/api/predict",
        headers=auth_headers,
        data=json.dumps(payload),
        content_type="application/json",
    )
    assert resp.status_code == 422


def test_predict_empty_body(client, auth_headers):
    """Empty body should return 400."""
    resp = client.post("/api/predict", headers=auth_headers, data="", content_type="application/json")
    assert resp.status_code == 400


def test_predict_malformed_json(client, auth_headers):
    """Malformed JSON should return 400."""
    resp = client.post("/api/predict", headers=auth_headers, data="{bad json", content_type="application/json")
    assert resp.status_code == 400


def test_predict_non_object_json(client, auth_headers):
    """JSON array or primitive instead of object should return 400 (never 500)."""
    resp = client.post(
        "/api/predict",
        headers=auth_headers,
        data=json.dumps([1, 2, 3]),
        content_type="application/json",
    )
    assert resp.status_code == 400


def test_validate_input_valid_boundaries():
    """Boundary min/max values should pass validation cleanly."""
    min_payload = {
        "pregnancies": 0,
        "glucose": 50,
        "bloodPressure": 30,
        "skinThickness": 0,
        "insulin": 0,
        "bmi": 10,
        "diabetesPedigreeFunction": 0.0,
        "age": 1,
    }
    max_payload = {
        "pregnancies": 20,
        "glucose": 300,
        "bloodPressure": 180,
        "skinThickness": 100,
        "insulin": 900,
        "bmi": 80,
        "diabetesPedigreeFunction": 3.0,
        "age": 120,
    }
    assert validate_input(min_payload) == []
    assert validate_input(max_payload) == []


# ── History Endpoint ───────────────────────────────────────────────────────────

def test_history_empty(client, auth_headers):
    """History should return an empty list on a fresh database."""
    resp = client.get("/api/history", headers=auth_headers)
    assert resp.status_code == 200
    data = resp.get_json()
    assert "predictions" in data
    assert isinstance(data["predictions"], list)


def test_history_pagination(client, auth_headers):
    """Pagination parameters should be respected."""
    resp = client.get("/api/history?page=1&limit=5", headers=auth_headers)
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["limit"] == 5


def test_history_invalid_pagination(client, auth_headers):
    """Zero, negative, or non-integer pagination params should return 400."""
    for query in ("?page=0", "?page=-1", "?limit=0", "?limit=-5", "?page=abc"):
        resp = client.get(f"/api/history{query}", headers=auth_headers)
        assert resp.status_code == 400


# ── Authorization & IDOR Protection ────────────────────────────────────────────

def _create_user_and_headers(client, username, email):
    resp = client.post(
        "/api/auth/register",
        data=json.dumps({
            "username": username,
            "email": email,
            "password": "Password123",
        }),
        content_type="application/json",
    )
    assert resp.status_code == 201
    body = resp.get_json()
    return body["user"]["id"], {"Authorization": f"Bearer {body['access_token']}"}


def _insert_record(app_instance, user_id, glucose=120.0):
    with app_instance.app_context():
        rec = PredictionHistory(
            user_id=user_id,
            pregnancies=1.0,
            glucose=glucose,
            blood_pressure=70.0,
            skin_thickness=20.0,
            insulin=80.0,
            bmi=25.0,
            diabetes_pedigree=0.4,
            age=30.0,
            prediction=0,
            probability=22.5,
            risk_label="Low Risk",
            risk_category="low",
            shap_json="{}",
        )
        db.session.add(rec)
        db.session.commit()
        return rec.id


def test_idor_user_can_only_access_own_history(client, app_instance):
    """Users must only see and access their own prediction records."""
    user_a_id, headers_a = _create_user_and_headers(client, "idor_user_a", "idor_a@example.com")
    user_b_id, headers_b = _create_user_and_headers(client, "idor_user_b", "idor_b@example.com")

    rec_a = _insert_record(app_instance, user_a_id, glucose=111.0)
    rec_b = _insert_record(app_instance, user_b_id, glucose=188.0)
    rec_orphan = _insert_record(app_instance, None, glucose=150.0)

    # User A list only contains rec_a
    list_a = client.get("/api/history", headers=headers_a)
    assert list_a.status_code == 200
    ids_a = [item["id"] for item in list_a.get_json()["predictions"]]
    assert rec_a in ids_a
    assert rec_b not in ids_a
    assert rec_orphan not in ids_a

    # User A can retrieve own record, but gets 403 on User B's and orphan record
    assert client.get(f"/api/history/{rec_a}", headers=headers_a).status_code == 200
    assert client.get(f"/api/history/{rec_b}", headers=headers_a).status_code == 403
    assert client.get(f"/api/history/{rec_orphan}", headers=headers_a).status_code == 403

    # User A cannot delete User B's record
    del_cross = client.delete(f"/api/history/{rec_b}", headers=headers_a)
    assert del_cross.status_code == 403
    assert client.get(f"/api/history/{rec_b}", headers=headers_b).status_code == 200

    # User A bulk delete only deletes User A's records, never User B's
    bulk_del = client.delete("/api/history", headers=headers_a)
    assert bulk_del.status_code == 200
    assert client.get(f"/api/history/{rec_a}", headers=headers_a).status_code == 404
    assert client.get(f"/api/history/{rec_b}", headers=headers_b).status_code == 200

    # User B can delete their own single record
    assert client.delete(f"/api/history/{rec_b}", headers=headers_b).status_code == 200
    assert client.get(f"/api/history/{rec_b}", headers=headers_b).status_code == 404


# ── Model Metrics Endpoint ─────────────────────────────────────────────────────

def test_models_endpoint_no_file(client):
    """Should return 404 if metrics_report.json hasn't been generated yet."""
    resp = client.get("/api/models")
    assert resp.status_code in (200, 404)


# ── Security Configuration ─────────────────────────────────────────────────────

def test_secret_key_not_hardcoded_weak_default(app_instance):
    """SECRET_KEY must never use the old hardcoded weak default."""
    assert app_instance.config["SECRET_KEY"] != "dev-secret-key-change-in-production"
    assert len(app_instance.config["SECRET_KEY"]) >= 32
    assert app_instance.config["SESSION_COOKIE_HTTPONLY"] is True
    assert app_instance.config["SESSION_COOKIE_SAMESITE"] == "Lax"


def test_production_rejects_weak_secret_key(monkeypatch):
    """Production mode must fail fast if SECRET_KEY is missing or weak."""
    from config import validate_production_config
    monkeypatch.setenv("FLASK_ENV", "production")
    monkeypatch.setenv("SECRET_KEY", "dev-secret-key-change-in-production")
    with pytest.raises(RuntimeError):
        validate_production_config({"TESTING": False})


# ── API Security & Security HTTP Headers ───────────────────────────────────────

def test_security_http_headers(client, auth_headers):
    """Responses should include security headers and no-store on private endpoints."""
    health = client.get("/api/health")
    assert health.headers.get("X-Content-Type-Options") == "nosniff"
    assert health.headers.get("X-Frame-Options") == "DENY"
    assert health.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"
    assert "geolocation=()" in (health.headers.get("Permissions-Policy") or "")
    assert "frame-ancestors 'none'" in (health.headers.get("Content-Security-Policy") or "")

    hist = client.get("/api/history", headers=auth_headers)
    assert hist.headers.get("Cache-Control") == "no-store"


def test_cors_restrictive_origins(client):
    """CORS should allow configured origin and omit untrusted origins."""
    ok = client.get("/api/health", headers={"Origin": "http://localhost:3000"})
    assert ok.headers.get("Access-Control-Allow-Origin") == "http://localhost:3000"

    blocked = client.get("/api/health", headers={"Origin": "https://evil.example.com"})
    assert blocked.headers.get("Access-Control-Allow-Origin") is None


def test_request_size_limit_returns_413(client, auth_headers):
    """Payloads larger than MAX_CONTENT_LENGTH (1 MB) should return 413 JSON."""
    oversized = "x" * (1024 * 1024 + 512)
    resp = client.post(
        "/api/predict",
        headers=auth_headers,
        data=oversized,
        content_type="application/json",
    )
    assert resp.status_code == 413
    assert "error" in resp.get_json()


def test_safe_exception_handling_no_internal_leak(client, auth_headers, monkeypatch):
    """Unexpected server errors must not expose internal exception text or paths."""
    import routes.predict_routes as predict_routes

    def boom_runtime(_data):
        raise RuntimeError("D:/secret/internal/path/XGBoost_model.pkl missing")

    monkeypatch.setattr(predict_routes, "predict", boom_runtime)
    resp_503 = client.post(
        "/api/predict",
        headers=auth_headers,
        data=json.dumps(VALID_PAYLOAD),
        content_type="application/json",
    )
    assert resp_503.status_code == 503
    assert "secret/internal/path" not in json.dumps(resp_503.get_json())

    def boom_generic(_data):
        raise ValueError("Sensitive internal database trace info")

    monkeypatch.setattr(predict_routes, "predict", boom_generic)
    resp_500 = client.post(
        "/api/predict",
        headers=auth_headers,
        data=json.dumps(VALID_PAYLOAD),
        content_type="application/json",
    )
    assert resp_500.status_code == 500
    body_500 = resp_500.get_json()
    assert "detail" not in body_500
    assert "Sensitive internal" not in json.dumps(body_500)


def test_rate_limiting_enforced_on_login():
    """Rate limiter should return 429 after exceeding login limit."""
    from utils.limiter import limiter

    prev_enabled = limiter.enabled
    try:
        rate_app = create_app({
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
            "RATELIMIT_ENABLED": True,
        })
        limiter.reset()
        with rate_app.test_client() as rate_client:
            statuses = []
            for _ in range(12):
                resp = rate_client.post(
                    "/api/auth/login",
                    data=json.dumps({"email": "x@example.com", "password": "Password123"}),
                    content_type="application/json",
                )
                statuses.append(resp.status_code)
            assert 429 in statuses
    finally:
        limiter.enabled = prev_enabled
