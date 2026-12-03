# Cybersecurity Implementation & Verification Report

**Project:** Diabetes Prediction System (Explainable AI)  
**Branch:** `cybersecurity-implementation`  
**Audit & Hardening Date:** 2026-12-03  

---

## 1. Cybersecurity Implementation Report

All six requested cybersecurity areas were inspected and implemented incrementally on top of the existing Flask + React + SQLite/SQLAlchemy application without altering or retraining the machine learning pipeline:

1. **Feature 1 — Input Validation**
   - Hardened `validate_input()` in `backend/ml/predict.py` to enforce JSON object (`dict`) structure, reject unexpected/unknown fields, reject missing required fields, reject explicit `null` values (even on optional fields), reject booleans (`true`/`false`) and non-numeric strings, reject `NaN`, `+Infinity`, and `-Infinity` (`math.isfinite`), and enforce clinical `min`/`max` bounds.
   - Hardened `POST /api/predict` in `backend/routes/predict_routes.py` to return HTTP `400` on missing/malformed/non-object JSON and HTTP `422` on schema/range validation failures, while preserving `0.0` values for `skinThickness` and `insulin`.
   - Added positive-integer validation (`>= 1`) for `page` and `limit` query parameters on `GET /api/history` in `backend/routes/history_routes.py` (retaining the `100` max page-size cap).

2. **Feature 2 — Authentication & Password Security**
   - Added the `User` ORM model in `backend/models/db_models.py` with salted `bcrypt` password hashing (`rounds=12`). Plaintext passwords are never stored or returned in API responses.
   - Added JWT token generation, verification, and the `@token_required` decorator in `backend/utils/auth.py` (HS256 signed with `SECRET_KEY`, explicit `sub`, `exp`, `iat`, `type` claim validation).
   - Added authentication endpoints in `backend/routes/auth_routes.py`:
     - `POST /api/auth/register` (username/email/password strength validation, duplicate conflict `409`)
     - `POST /api/auth/login` (generic `401 Invalid email or password.` on bad credentials to prevent user enumeration)
     - `GET /api/auth/me` (protected user profile endpoint)
   - Protected `/api/predict` and all `/api/history` endpoints with `@token_required`.
   - Added minimal React login/registration pages (`frontend/src/pages/LoginPage.jsx`, `frontend/src/pages/RegisterPage.jsx`), `Navbar.jsx` auth controls, `ProtectedRoute` wrapper in `frontend/src/App.jsx`, and `Authorization: Bearer <token>` handling in `frontend/src/services/api.js`.

3. **Feature 3 — Authorization & IDOR Protection**
   - Added `user_id` (`ForeignKey("users.id")`, indexed) to `PredictionHistory` in `backend/models/db_models.py`, plus a non-destructive startup migration helper `_ensure_prediction_user_id_column()` in `backend/app.py` so existing SQLite tables upgrade safely without deleting `predictions.db`.
   - Updated `POST /api/predict` to attach `g.current_user.id` to every created record.
   - Scoped `GET /api/history` and bulk `DELETE /api/history` strictly to `user_id=g.current_user.id`, and enforced ownership checks (`403 Forbidden` on cross-user or unowned records) on `GET /api/history/<id>` and `DELETE /api/history/<id>`.

4. **Feature 4 — API Security**
   - Integrated `Flask-Limiter==3.8.0` (`backend/utils/limiter.py`) with global limits (`200 per day`, `60 per hour`) and tighter endpoint limits (`5 per minute` on `/api/auth/register`, `10 per minute` on `/api/auth/login`, `20 per minute` on `/api/predict`).
   - Configured restrictive CORS in `backend/app.py` (explicit origins from `CORS_ORIGIN`, wildcard `*` filtered out, restricted methods `GET, POST, DELETE, OPTIONS`, restricted headers `Content-Type, Authorization`).
   - Added `MAX_CONTENT_LENGTH = 1048576` (1 MB) in `backend/config.py` with a JSON `413` handler.
   - Removed raw exception (`str(e)`) and file-path exposure in `backend/routes/predict_routes.py` and `backend/routes/model_routes.py`, and added safe JSON handlers for `400`, `404`, `405`, `413`, `429`, and `500` in `backend/app.py`.
   - Updated `backend/Dockerfile` to run Gunicorn as non-root `appuser`.

5. **Feature 5 — Security Configuration & HTTP Headers**
   - Removed the hardcoded `"dev-secret-key-change-in-production"` fallback in `backend/config.py`, enabled `SESSION_COOKIE_HTTPONLY = True` and `SESSION_COOKIE_SAMESITE = "Lax"`, enforced `SESSION_COOKIE_SECURE` and fail-fast `validate_production_config()` in production, and removed hardcoded `debug=True` in `backend/app.py`.
   - Updated `.gitignore` to ignore `.venv/`, `.env`, and `.env.*` (while keeping `.env.example` files tracked).
   - Updated `.env.example`, `backend/.env.example`, and `docker-compose.yml` to supply `SECRET_KEY` via environment variables.
   - Added HTTP security headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, `Content-Security-Policy`, `Cache-Control: no-store` on `/api/auth` & `/api/history`, and production `Strict-Transport-Security`) in `backend/app.py` and `frontend/nginx.conf`.

6. **Feature 6 — Security Auditing & Dependency Hardening**
   - Installed and ran `bandit` and `pip-audit` in `.venv`.
   - Fixed verified `pip-audit` CVEs by upgrading `flask` (`3.0.3 -> 3.1.3`), `flask-cors` (`4.0.0 -> 6.0.5`), `PyJWT` (`2.10.1 -> 2.15.1`), `python-dotenv` (`1.0.1 -> 1.2.4`), `setuptools` (`58.1.0 -> 84.2.1`), and `pytest` (`8.2.2 -> 9.2.0`).

---

## 2. Vulnerability Assessment Summary

| # | Finding | Severity | Status | Fix Applied |
|---|---|---|---|---|
| 1 | Unauthenticated API endpoints | Critical | **Fixed** | Added `User` model (`bcrypt`) + HS256 JWT `@token_required` protection |
| 2 | IDOR & unprotected bulk delete on `/api/history` | Critical | **Fixed** | Added `user_id` ownership column and per-user query/delete scoping (`403` on cross-user access) |
| 3 | Hardcoded weak fallback `SECRET_KEY` & missing prod check | High | **Fixed** | Removed hardcoded secret; added `validate_production_config()` fail-fast check |
| 4 | Internal exception & path leakage + hardcoded `debug=True` | High | **Fixed** | Replaced client-facing `str(e)` with server logging + generic JSON errors; dynamic `DEBUG` |
| 5 | Missing rate limiting on auth & ML inference | High | **Fixed** | Added `Flask-Limiter` rate limits & `429` JSON handler |
| 6 | Missing request payload size limit | High | **Fixed** | Configured `MAX_CONTENT_LENGTH = 1 MB` & `413` JSON handler |
| 7 | Input validation type confusion (`bool`, non-dict JSON, `null`, negative pagination) | Medium | **Fixed** | Strict `dict` + type/finite/range checks & positive integer query validation |
| 8 | Missing HTTP security headers | Medium | **Fixed** | Added Flask `after_request` headers & Nginx security headers |
| 9 | Incomplete CORS method/header restrictions | Medium | **Fixed** | Explicit origin list, methods, and allowed headers in `CORS()` |
| 10 | Incomplete `.gitignore` (`.env`, `.venv/`) | Medium | **Fixed** | Added `.venv/`, `.env`, `.env.*` to `.gitignore` |
| 11 | Vulnerable web/auth dependencies (`flask`, `flask-cors`, `PyJWT`, `python-dotenv`) | High | **Fixed** | Upgraded packages to patched releases and pinned in `backend/requirements.txt` |
| 12 | Container running as `root` | Low | **Fixed** | Added non-root `appuser` in `backend/Dockerfile` |

---

## 3. Before-and-After Comparison

| Security Control | Before | After |
|---|---|---|
| Input Validation | Basic range checks; accepted `bool`, crashed on JSON arrays `[]` or `null` optional fields | Strict JSON object check, rejects `bool`, `null`, unknown keys, strings, `NaN`, `+/-inf`, out-of-range, invalid pagination |
| Authentication | None (all routes public) | `bcrypt` (`rounds=12`) password hashing + HS256 JWT Bearer auth (`/api/auth/register`, `/login`, `/me`) |
| Authorization / IDOR | Any caller could read/delete all records and wipe DB via `DELETE /api/history` | Every record owned by `user_id`; cross-user access returns `403`; bulk delete scoped to current user |
| Rate Limiting & Payload Limits | None | `Flask-Limiter` per-route + global limits (`429`), `MAX_CONTENT_LENGTH=1MB` (`413`) |
| Error Handling | Exposed raw `str(e)` and file paths; `debug=True` hardcoded | Safe generic JSON error messages; full details logged server-side only |
| Configuration & Headers | Weak hardcoded `SECRET_KEY`; no security headers | Production secret validation, HttpOnly/SameSite/Secure cookies, CSP, `X-Frame-Options`, `nosniff`, `no-store` |
| Dependency CVEs (Web/Auth) | 108 CVEs across 9 packages (`flask`, `flask-cors`, `PyJWT`, `python-dotenv`, etc.) | 0 known CVEs in web/auth/runtime core packages (`flask`, `flask-cors`, `PyJWT`, `bcrypt`, `Flask-Limiter`, `python-dotenv`) |

---

## 4. Security Testing Report & Evidence

### A. Automated Test Suite (`pytest`)
Command executed from `D:\vscode\capstone\backend`:
```powershell
D:\vscode\capstone\.venv\Scripts\python.exe -m pytest -v -p no:cacheprovider
```
- **Result:** **42 passed, 1 skipped** (`test_predict_valid` skipped because `saved_models/XGBoost_model.pkl` has not been trained locally yet).
- Verified test groups:
  - Authentication & password hashing (`bcrypt` `$2b$` prefix, duplicate `409`, weak password/email `422`, generic `401` login failures, expired/invalid JWT `401`, unauthenticated `401` on all private routes).
  - Authorization & IDOR (`GET /api/history`, `GET /api/history/<id>`, `DELETE /api/history/<id>`, bulk `DELETE /api/history`, and unowned `user_id=None` record isolation).
  - Input validation (`400`/`422` across missing fields, `{}` empty object, `null`, out-of-range min/max, strings, booleans, unknown keys, `NaN`, `+inf`, `-inf`, malformed JSON, non-dict JSON `[]`, boundary values, invalid pagination).
  - API Security & Config (`SECRET_KEY` check, production weak-secret `RuntimeError`, security headers, restrictive CORS, `413` request size limit, safe `500`/`503` error responses without leaks, `429` rate limiting).
  - Preprocessing unit tests (`6/6` passed).

### B. Static Code Analysis (`bandit`)
Command executed:
```powershell
D:\vscode\capstone\.venv\Scripts\bandit.exe -r D:\vscode\capstone\backend -x D:\vscode\capstone\backend\tests -f txt
```
- **Result:** `No issues identified.` (`0` High, `0` Medium, `0` Low across `1,083` lines scanned; 2 intentional `# nosec B105` annotations on `"token_type": "Bearer"`).

### C. Dependency Vulnerability Scan (`pip-audit`)
Command executed:
```powershell
D:\vscode\capstone\.venv\Scripts\pip-audit.exe --progress-spinner off
```
- **Before hardening:** 108 vulnerabilities across 9 packages.
- **After upgrading web/auth/build packages:** 0 vulnerabilities in `flask`, `flask-cors`, `Flask-Limiter`, `PyJWT`, `bcrypt`, `python-dotenv`, `setuptools`, `pytest`, `SQLAlchemy`, and `gunicorn`.

### D. Live Local HTTP Verification
Verified against a live local Werkzeug HTTP server (`http://127.0.0.1:5055`) with `RATELIMIT_ENABLED=True`:
- `GET /api/health` -> `200` with `X-Frame-Options: DENY` and `X-Content-Type-Options: nosniff`
- Unauthenticated `GET /api/history` -> `401`
- `POST /api/auth/register` (two distinct users) -> `201`
- Authenticated `POST /api/predict` with invalid payload -> `422`
- Authenticated `GET /api/history` -> `200` with `Cache-Control: no-store`

### E. Secret Exposure Scan (`git grep`)
Scanned tracked repository files for accidental secrets/private keys; only placeholder `.env.example` strings and config variable lookups were found.

---

## 5. List of Modified and Added Files

**Modified:**
- `.env.example`
- `.gitignore`
- `docker-compose.yml`
- `backend/.env.example`
- `backend/Dockerfile`
- `backend/app.py`
- `backend/config.py`
- `backend/requirements.txt`
- `backend/ml/predict.py`
- `backend/models/db_models.py`
- `backend/routes/predict_routes.py`
- `backend/routes/history_routes.py`
- `backend/routes/model_routes.py`
- `backend/tests/test_api.py`
- `frontend/nginx.conf`
- `frontend/src/App.jsx`
- `frontend/src/components/Navbar.jsx`
- `frontend/src/services/api.js`

**Added:**
- `backend/utils/__init__.py`
- `backend/utils/auth.py`
- `backend/utils/limiter.py`
- `backend/routes/auth_routes.py`
- `frontend/src/pages/LoginPage.jsx`
- `frontend/src/pages/RegisterPage.jsx`
- `SECURITY_REPORT.md`

*(Preserved untouched: `backend/instance/predictions.db`, `backend/instance/predictions_backup.db`, `backend/list[str]`, and `.venv/`.)*

---

## 6. Remaining Limitations

1. **ML Artifacts Not Trained Locally:** `backend/saved_models/` has not been generated yet, so `test_predict_valid` was skipped (`pytest` still verified all validation, auth, IDOR, header, and error paths). Run `python ml/train.py` inside `backend/` before live predictions.
2. **Frontend Dependencies Not Installed Locally:** `frontend/node_modules` was not present, so `npm run build` / ESLint was not executed locally.
3. **External Scanners Not Installed on Host:** `gitleaks`, `trivy`, and `OWASP ZAP` (`zap.bat`) were not installed on this Windows host, and `docker` was not installed, so container scanning and full automated OWASP ZAP spider/active scanning could not be executed locally.
4. **Remaining Indirect/ML Package Advisories in `pip-audit`:**
   - `scikit-learn==1.4.2` (`PYSEC-2024-110`, affects `TfidfVectorizer`, unused by this numeric diabetes model; kept pinned to preserve ML compatibility).
   - `pillow==12.3.0` (transitive dependency of `matplotlib`, not directly used by the API).
   - `filelock==4.1.0` (installed as a dependency of `pip-audit`/`CacheControl`; `4.2.1` requires Python >= 3.11).
5. **In-Memory Rate Limiter & Token Revocation:** `Flask-Limiter` currently uses `memory://` storage (suitable for single-instance/dev; switch `RATELIMIT_STORAGE_URI` to Redis in multi-worker production), and JWT logout clears the client token without a server-side token blocklist.
