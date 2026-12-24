import os
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, jsonify, redirect, request, send_from_directory
from werkzeug.exceptions import HTTPException

from . import auth, captions, db, security, evaluation, admin, training

BACKEND_DIR = Path(__file__).resolve().parents[1]
FRONTEND_DIR = BACKEND_DIR.parent / "frontend"


def create_app():
    load_dotenv(BACKEND_DIR / ".env")
    app = Flask(__name__, static_folder=None)

    app.config.update(
        SECRET_KEY=os.environ["SECRET_KEY"],
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.getenv("COOKIE_SECURE", "false").lower() == "true",
        PERMANENT_SESSION_LIFETIME=timedelta(hours=2),
        MAX_CONTENT_LENGTH=500 * 1024 * 1024,
    )

    db.init_app(app)
    security.init_app(app)
    auth.limiter.init_app(app)

    app.register_blueprint(auth.bp)
    app.register_blueprint(captions.bp)
    app.register_blueprint(evaluation.bp)
    app.register_blueprint(admin.bp)
    app.register_blueprint(training.bp)

    @app.get("/")
    @app.get("/<path:filename>")
    def frontend(filename="index.html"):
        name = filename.lower()
        user = security.current_user()

        if name.startswith("admin-") and name != "admin-login.html" and name.endswith(".html"):
            if not user or user["role"] != "admin":
                return redirect("/admin-login.html")

        if name in ("dashboard.html", "profile.html") and not user:
            return redirect("/login.html")

        return send_from_directory(FRONTEND_DIR, filename)

    @app.errorhandler(HTTPException)
    def http_error(error):
        if not request.path.startswith("/api/"):
            return error

        message = (
            "Too many attempts. Wait a minute and try again."
            if error.code == 429
            else error.description
        )

        return jsonify(success=False, message=message), error.code

    return app