"""
models/db_models.py
SQLAlchemy ORM models for users and prediction history.
"""

import json
from datetime import datetime
import bcrypt
from app import db


class User(db.Model):
    """Registered application user with bcrypt-hashed password."""
    __tablename__ = "users"

    id            = db.Column(db.Integer, primary_key=True)
    username      = db.Column(db.String(80), unique=True, nullable=False, index=True)
    email         = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    created_at    = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    def set_password(self, password: str) -> None:
        """Hash plaintext password using bcrypt with a random salt."""
        salt = bcrypt.gensalt(rounds=12)
        self.password_hash = bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")

    def check_password(self, password: str) -> bool:
        """Verify plaintext password against stored bcrypt hash."""
        if not password or not self.password_hash:
            return False
        return bcrypt.checkpw(password.encode("utf-8"), self.password_hash.encode("utf-8"))

    def to_dict(self) -> dict:
        """Return safe user profile (never include password_hash)."""
        return {
            "id":         self.id,
            "username":   self.username,
            "email":      self.email,
            "created_at": self.created_at.isoformat(),
        }

    def __repr__(self):
        return f"<User id={self.id} username={self.username}>"


class PredictionHistory(db.Model):
    """
    Stores every diabetes risk prediction made through the web app.
    """
    __tablename__ = "prediction_history"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True, index=True)
    timestamp = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    # ── Input Health Parameters ───────────────────────────────────────────────
    pregnancies             = db.Column(db.Float, nullable=False)
    glucose                 = db.Column(db.Float, nullable=False)
    blood_pressure          = db.Column(db.Float, nullable=False)
    skin_thickness          = db.Column(db.Float, nullable=True)
    insulin                 = db.Column(db.Float, nullable=True)
    bmi                     = db.Column(db.Float, nullable=False)
    diabetes_pedigree       = db.Column(db.Float, nullable=False)
    age                     = db.Column(db.Float, nullable=False)

    # ── Prediction Output ─────────────────────────────────────────────────────
    prediction              = db.Column(db.Integer, nullable=False)
    probability             = db.Column(db.Float, nullable=False)
    risk_label              = db.Column(db.String(20), nullable=False)
    risk_category           = db.Column(db.String(10), nullable=False)

    # ── Explainability ────────────────────────────────────────────────────────
    shap_json               = db.Column(db.Text, nullable=True)

    def to_dict(self) -> dict:
        """Serialize model instance to a JSON-safe dictionary."""
        return {
            "id":           self.id,
            "user_id":      self.user_id,
            "timestamp":    self.timestamp.isoformat(),
            "inputs": {
                "pregnancies":              self.pregnancies,
                "glucose":                  self.glucose,
                "bloodPressure":            self.blood_pressure,
                "skinThickness":            self.skin_thickness,
                "insulin":                  self.insulin,
                "bmi":                      self.bmi,
                "diabetesPedigreeFunction": self.diabetes_pedigree,
                "age":                      self.age,
            },
            "prediction":       self.prediction,
            "probability":      self.probability,
            "risk_label":       self.risk_label,
            "risk_category":    self.risk_category,
            "shap_values":      json.loads(self.shap_json) if self.shap_json else {},
        }

    def __repr__(self):
        return f"<Prediction id={self.id} risk={self.risk_label} prob={self.probability}%>"
