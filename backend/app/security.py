import hmac
import secrets

from flask import abort, current_app, g, request, session

from .db import query_one

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def current_user():
    if "user" not in g:
        g.user = None

        user_id = session.get("user_id")

        if user_id:
            user = query_one(
                """
                SELECT id, email, role, is_blocked
                FROM users
                WHERE id = ?
                """,
                (user_id,)
            )

            if user and not user["is_blocked"]:
                g.user = user
            else:
                session.clear()

    return g.user


def start_session(user_id):
    session.clear()
    session.permanent = True
    session["user_id"] = user_id
    session["csrf"] = secrets.token_urlsafe(32)


def check_csrf():
    if request.path.endswith(".html") or request.path == "/":
        session.setdefault("csrf", secrets.token_urlsafe(32))

    if request.method in SAFE_METHODS:
        return

    expected = session.get("csrf", "").encode()
    received = request.headers.get("X-CSRF-Token", "").encode()

    if not expected or not hmac.compare_digest(expected, received):
        abort(400, "Your session expired. Refresh the page and try again.")


def set_headers(response):
    if "csrf" in session:
        response.set_cookie(
            "csrf_token",
            session["csrf"],
            httponly=False,
            samesite="Lax",
            secure=current_app.config["SESSION_COOKIE_SECURE"],
        )

    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"

    return response


def init_app(app):
    app.before_request(check_csrf)
    app.after_request(set_headers)