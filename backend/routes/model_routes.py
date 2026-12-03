"""
routes/model_routes.py
GET /api/models — return evaluation metrics for all trained models.
"""

import json
import os
import sys

from flask import Blueprint, current_app, jsonify

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

model_bp = Blueprint("models", __name__)

MODEL_DIR = os.getenv("MODEL_DIR", os.path.join(os.path.dirname(__file__), "..", "saved_models"))


@model_bp.route("/models", methods=["GET"])
def get_model_metrics():
    """
    Endpoint: GET /api/models

    Returns the evaluation metrics for all 5 trained ML models.
    Data comes from metrics_report.json generated during training.
    """
    metrics_path = os.path.join(MODEL_DIR, "metrics_report.json")

    if not os.path.exists(metrics_path):
        return jsonify({
            "error": "No model metrics found. Please run: python ml/train.py"
        }), 404

    try:
        with open(metrics_path, encoding="utf-8") as f:
            metrics = json.load(f)
    except (OSError, json.JSONDecodeError):
        current_app.logger.exception("Failed to load model metrics report")
        return jsonify({"error": "Unable to load model metrics."}), 500

    return jsonify(metrics), 200
