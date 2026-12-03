"""
routes/predict_routes.py
POST /api/predict — accept health parameters, return risk prediction + SHAP explanation.
"""

import json
import sys
import os

from flask import Blueprint, current_app, g, request, jsonify

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from ml.predict import predict, validate_input
from utils.auth import token_required
from utils.limiter import limiter

predict_bp = Blueprint("predict", __name__)


@predict_bp.route("/predict", methods=["POST"])
@limiter.limit("20 per minute")
@token_required
def make_prediction():
    """
    Endpoint: POST /api/predict

    Accepts JSON body with 8 health parameters.
    Returns diabetes risk prediction, probability, risk category, and SHAP values.
    """
    # Parse JSON body strictly
    data = request.get_json(silent=True)
    if data is None:
        return jsonify({"error": "Request body must be valid JSON."}), 400

    if not isinstance(data, dict):
        return jsonify({"error": "Request body must be a JSON object."}), 400

    # Server-side validation
    errors = validate_input(data)
    if errors:
        return jsonify({"error": "Validation failed.", "details": errors}), 422

    try:
        result = predict(data)

        # Persist prediction to database
        from app import db
        from models.db_models import PredictionHistory

        skin_val = data.get("skinThickness")
        insulin_val = data.get("insulin")

        record = PredictionHistory(
            user_id            = g.current_user.id,
            pregnancies        = float(data["pregnancies"]),
            glucose            = float(data["glucose"]),
            blood_pressure     = float(data["bloodPressure"]),
            skin_thickness     = float(skin_val) if skin_val is not None else None,
            insulin            = float(insulin_val) if insulin_val is not None else None,
            bmi                = float(data["bmi"]),
            diabetes_pedigree  = float(data["diabetesPedigreeFunction"]),
            age                = float(data["age"]),
            prediction         = result["prediction"],
            probability        = result["probability"],
            risk_label         = result["risk_label"],
            risk_category      = result["risk_category"],
            shap_json          = json.dumps(result["shap_values"]),
        )
        db.session.add(record)
        db.session.commit()

        result["record_id"] = record.id
        return jsonify(result), 200

    except RuntimeError:
        current_app.logger.error("Prediction failed: model artifacts missing or failed to load.")
        return jsonify({"error": "Prediction service unavailable. Model artifacts are not loaded."}), 503

    except Exception:
        from app import db
        db.session.rollback()
        current_app.logger.exception("Unhandled exception during prediction")
        return jsonify({"error": "Prediction failed due to an internal error."}), 500
