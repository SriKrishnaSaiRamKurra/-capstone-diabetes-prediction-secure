"""
app.py
Flask application factory — entry point for the backend API.
"""

from flask import Flask, jsonify, request
from flask_cors import CORS
from flask_sqlalchemy import SQLAlchemy
from config import get_config, validate_production_config
from utils.limiter import limiter

# Global db instance (imported by models and routes)
db = SQLAlchemy()


def create_app(test_config: dict | None = None):
    """Create and configure the Flask application."""
    app = Flask(__name__)

    # Load and validate configuration
    app.config.from_object(get_config())
    if test_config:
        app.config.update(test_config)
    validate_production_config(app.config)

    # Initialize extensions
    db.init_app(app)

    allowed_origins = [
        o.strip() for o in str(app.config["CORS_ORIGIN"]).split(",")
        if o.strip() and o.strip() != "*"
    ]
    CORS(
        app,
        resources={
            r"/api/*": {
                "origins": allowed_origins or ["http://localhost:3000"],
                "methods": ["GET", "POST", "DELETE", "OPTIONS"],
                "allow_headers": ["Content-Type", "Authorization"],
                "max_age": 600,
            }
        },
    )
    limiter.init_app(app)

    # Register route blueprints
    from routes.auth_routes import auth_bp
    from routes.predict_routes import predict_bp
    from routes.history_routes import history_bp
    from routes.model_routes import model_bp

    app.register_blueprint(auth_bp, url_prefix="/api/auth")
    app.register_blueprint(predict_bp, url_prefix="/api")
    app.register_blueprint(history_bp, url_prefix="/api")
    app.register_blueprint(model_bp, url_prefix="/api")

    # Health check endpoint
    @app.route("/api/health")
    def health():
        return jsonify({"status": "ok", "service": "diabetes-prediction-api", "version": "1.0.0"})

    # Security HTTP headers on all responses
    @app.after_request
    def add_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "geolocation=(), microphone=(), camera=()")
        response.headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
        if request.path.startswith("/api/auth") or request.path.startswith("/api/history"):
            response.headers["Cache-Control"] = "no-store"
        if not app.config.get("DEBUG") and not app.config.get("TESTING") and app.config.get("SESSION_COOKIE_SECURE"):
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        return response

    # Global safe JSON error handlers (never leak stack traces)
    @app.errorhandler(400)
    def bad_request(e):
        return jsonify({"error": "Bad request."}), 400

    @app.errorhandler(404)
    def not_found(e):
        return jsonify({"error": "Resource not found."}), 404

    @app.errorhandler(405)
    def method_not_allowed(e):
        return jsonify({"error": "Method not allowed."}), 405

    @app.errorhandler(413)
    def payload_too_large(e):
        return jsonify({"error": "Request payload exceeds maximum allowed size."}), 413

    @app.errorhandler(429)
    def rate_limit_exceeded(e):
        return jsonify({"error": "Too many requests. Please slow down and try again later."}), 429

    @app.errorhandler(500)
    def server_error(e):
        app.logger.exception("Unhandled server error")
        return jsonify({"error": "Internal server error."}), 500

    # Create database tables and apply safe column migrations
    with app.app_context():
        db.create_all()
        _ensure_prediction_user_id_column()

    return app


def _ensure_prediction_user_id_column() -> None:
    """Safely add user_id to existing prediction_history table without dropping data."""
    from sqlalchemy import inspect, text

    inspector = inspect(db.engine)
    if "prediction_history" in inspector.get_table_names():
        columns = {col["name"] for col in inspector.get_columns("prediction_history")}
        if "user_id" not in columns:
            db.session.execute(
                text("ALTER TABLE prediction_history ADD COLUMN user_id INTEGER REFERENCES users(id)")
            )
            db.session.commit()


if __name__ == "__main__":
    app = create_app()
    app.run(debug=app.config["DEBUG"], port=5000)
