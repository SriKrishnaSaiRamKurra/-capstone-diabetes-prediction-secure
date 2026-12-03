"""
routes/auth_routes.py
Authentication endpoints: register, login, and current user profile.
"""

import re
import os
import sys
from flask import Blueprint, g, jsonify, request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import db
from models.db_models import User
from utils.auth import generate_token, token_required
from utils.limiter import limiter

auth_bp = Blueprint("auth", __name__)

USERNAME_RE = re.compile(r"^[A-Za-z0-9_-]{3,40}$")
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")


def _validate_password(password: str) -> str | None:
    if not isinstance(password, str):
        return "Password must be a string."
    if len(password) < 8 or len(password) > 128:
        return "Password must be between 8 and 128 characters."
    if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        return "Password must contain at least one letter and one number."
    return None


@auth_bp.route("/register", methods=["POST"])
@limiter.limit("5 per minute")
def register():
    data = request.get_json(silent=True)
    if data is None or not isinstance(data, dict):
        return jsonify({"error": "Request body must be a JSON object."}), 400

    username = data.get("username")
    email = data.get("email")
    password = data.get("password")

    errors = []
    if not isinstance(username, str) or not USERNAME_RE.match(username.strip()):
        errors.append("Username must be 3-40 characters (letters, numbers, _, -).")
    if not isinstance(email, str) or not EMAIL_RE.match(email.strip()) or len(email.strip()) > 120:
        errors.append("A valid email address is required.")
    pwd_err = _validate_password(password)
    if pwd_err:
        errors.append(pwd_err)

    if errors:
        return jsonify({"error": "Validation failed.", "details": errors}), 422

    clean_username = username.strip()
    clean_email = email.strip().lower()

    if User.query.filter((User.email == clean_email) | (User.username == clean_username)).first():
        return jsonify({"error": "An account with that username or email already exists."}), 409

    user = User(username=clean_username, email=clean_email)
    user.set_password(password)

    db.session.add(user)
    db.session.commit()

    token, expires_in = generate_token(user.id, user.username)
    return jsonify({
        "message": "Registration successful.",
        "access_token": token,
        "token_type": "Bearer",  # nosec B105 — OAuth2 token type identifier, not a password
        "expires_in": expires_in,
        "user": user.to_dict(),
    }), 201


@auth_bp.route("/login", methods=["POST"])
@limiter.limit("10 per minute")
def login():
    data = request.get_json(silent=True)
    if data is None or not isinstance(data, dict):
        return jsonify({"error": "Request body must be a JSON object."}), 400

    email = data.get("email")
    password = data.get("password")

    if not isinstance(email, str) or not isinstance(password, str) or not email.strip() or not password:
        return jsonify({"error": "Email and password are required."}), 400

    user = User.query.filter_by(email=email.strip().lower()).first()
    if user is None or not user.check_password(password):
        return jsonify({"error": "Invalid email or password."}), 401

    token, expires_in = generate_token(user.id, user.username)
    return jsonify({
        "message": "Login successful.",
        "access_token": token,
        "token_type": "Bearer",  # nosec B105 — OAuth2 token type identifier, not a password
        "expires_in": expires_in,
        "user": user.to_dict(),
    }), 200


@auth_bp.route("/me", methods=["GET"])
@token_required
def get_me():
    return jsonify({"user": g.current_user.to_dict()}), 200
