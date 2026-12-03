"""
utils/auth.py
JWT token generation, verification, and route protection decorator.
"""

from datetime import datetime, timedelta, timezone
from functools import wraps
import jwt
from flask import current_app, g, jsonify, request


def generate_token(user_id: int, username: str) -> tuple[str, int]:
    """Generate a signed HS256 JWT access token and return (token, expires_in_seconds)."""
    hours = int(current_app.config.get("JWT_EXPIRATION_HOURS", 24))
    expires_in = hours * 3600
    now = datetime.now(timezone.utc)

    payload = {
        "sub": str(user_id),
        "username": username,
        "type": "access",
        "iat": now,
        "exp": now + timedelta(seconds=expires_in),
    }
    token = jwt.encode(payload, current_app.config["SECRET_KEY"], algorithm="HS256")
    return token, expires_in


def decode_token(token: str) -> dict:
    """Decode and verify a JWT access token."""
    payload = jwt.decode(
        token,
        current_app.config["SECRET_KEY"],
        algorithms=["HS256"],
        options={"require": ["sub", "exp", "iat", "type"]},
    )
    if payload.get("type") != "access":
        raise jwt.InvalidTokenError("Invalid token type.")
    return payload


def token_required(fn):
    """Protect a Flask route so only requests with a valid Bearer JWT can access it."""
    @wraps(fn)
    def wrapper(*args, **kwargs):
        auth_header = request.headers.get("Authorization", "")
        parts = auth_header.split()

        if len(parts) != 2 or parts[0].lower() != "bearer":
            return jsonify({"error": "Authentication required."}), 401

        token = parts[1]
        try:
            payload = decode_token(token)
            user_id = int(payload["sub"])
        except (jwt.ExpiredSignatureError, jwt.InvalidTokenError, ValueError):
            return jsonify({"error": "Invalid or expired authentication token."}), 401

        from app import db
        from models.db_models import User

        user = db.session.get(User, user_id)
        if user is None:
            return jsonify({"error": "Invalid or expired authentication token."}), 401

        g.current_user = user
        return fn(*args, **kwargs)

    return wrapper
