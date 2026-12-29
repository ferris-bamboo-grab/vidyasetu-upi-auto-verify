"""Standalone Flask WSGI entrypoint for UPI Auto-Verify."""

from __future__ import annotations

from flask import Flask, jsonify

from config import Config
from extensions import create_tables, get_session, init_db
from features.auth.routes import auth_bp
from features.auth.service import ensure_default_admin
from features.orders.routes import orders_bp
from features.review.routes import review_bp
from features.settings.routes import settings_bp
from features.settings.service import get_or_create_settings


def create_app(database_url: str | None = None) -> Flask:
    app = Flask(__name__, template_folder="templates", static_folder="static")
    app.config.from_object(Config)
    if database_url:
        app.config["DATABASE_URL"] = database_url

    init_db(app.config["DATABASE_URL"])
    create_tables()

    with get_session() as db:
        ensure_default_admin(db, app.config["ADMIN_USERNAME"], app.config["ADMIN_PASSWORD"])
        get_or_create_settings(db)

    app.register_blueprint(auth_bp)
    app.register_blueprint(settings_bp)
    app.register_blueprint(orders_bp)
    app.register_blueprint(review_bp)

    @app.route("/healthz")
    def healthz():
        return jsonify({"status": "ok"})

    return app


app = create_app()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
