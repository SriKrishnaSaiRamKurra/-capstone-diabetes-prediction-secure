"""
routes/history_routes.py
GET    /api/history        — paginated prediction history for current user
GET    /api/history/<id>   — single prediction record (owner only)
DELETE /api/history/<id>   — delete a prediction record (owner only)
DELETE /api/history        — delete all prediction records owned by current user
"""

from flask import Blueprint, g, request, jsonify
import sys, os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from models.db_models import PredictionHistory
from app import db
from utils.auth import token_required

history_bp = Blueprint("history", __name__)


def _parse_positive_int(raw_value: str | None, default: int, name: str) -> tuple[int | None, str | None]:
    """Parse an optional query parameter as a positive integer (>= 1)."""
    if raw_value is None:
        return default, None
    try:
        parsed = int(raw_value)
    except ValueError:
        return None, f"Query parameter '{name}' must be an integer."
    if parsed < 1:
        return None, f"Query parameter '{name}' must be at least 1."
    return parsed, None


@history_bp.route("/history", methods=["GET"])
@token_required
def get_history():
    """Return paginated prediction records belonging only to the authenticated user."""
    page, page_err = _parse_positive_int(request.args.get("page"), 1, "page")
    if page_err:
        return jsonify({"error": page_err}), 400

    limit, limit_err = _parse_positive_int(request.args.get("limit"), 10, "limit")
    if limit_err:
        return jsonify({"error": limit_err}), 400

    limit = min(limit, 100)

    pagination = (
        PredictionHistory.query
        .filter_by(user_id=g.current_user.id)
        .order_by(PredictionHistory.timestamp.desc())
        .paginate(page=page, per_page=limit, error_out=False)
    )

    return jsonify({
        "predictions": [p.to_dict() for p in pagination.items],
        "total":  pagination.total,
        "page":   page,
        "pages":  pagination.pages,
        "limit":  limit,
    }), 200


@history_bp.route("/history/<int:record_id>", methods=["GET"])
@token_required
def get_single(record_id: int):
    """Return a single prediction record only if owned by the authenticated user."""
    record = db.session.get(PredictionHistory, record_id)
    if record is None:
        return jsonify({"error": "Prediction record not found."}), 404
    if record.user_id != g.current_user.id:
        return jsonify({"error": "You do not have permission to access this record."}), 403
    return jsonify(record.to_dict()), 200


@history_bp.route("/history/<int:record_id>", methods=["DELETE"])
@token_required
def delete_prediction(record_id: int):
    """Delete a prediction record only if owned by the authenticated user."""
    record = db.session.get(PredictionHistory, record_id)
    if record is None:
        return jsonify({"error": "Prediction record not found."}), 404
    if record.user_id != g.current_user.id:
        return jsonify({"error": "You do not have permission to delete this record."}), 403
    db.session.delete(record)
    db.session.commit()
    return jsonify({"message": f"Record {record_id} deleted successfully."}), 200


@history_bp.route("/history", methods=["DELETE"])
@token_required
def clear_history():
    """Delete only the authenticated user's prediction history."""
    count = PredictionHistory.query.filter_by(user_id=g.current_user.id).delete()
    db.session.commit()
    return jsonify({"message": f"Deleted {count} records."}), 200
