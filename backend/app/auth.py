import hashlib
import re
import secrets
import smtplib
import sqlite3

from datetime import datetime, timedelta, timezone
from email.message import EmailMessage

import click

from flask import (
    Blueprint,
    abort,
    current_app,
    jsonify,
    request,
    session
)

from flask_limiter import Limiter
from flask_limiter.util import get_remote_address

from werkzeug.security import (
    check_password_hash,
    generate_password_hash
)

from .db import execute, query_one, get_db
from .security import start_session, current_user


bp = Blueprint("auth", __name__, cli_group=None)

limiter = Limiter(
    get_remote_address,
    storage_uri="memory://"
)

EMAIL = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")

DUMMY_HASH = generate_password_hash("not-a-real-password")

RESET_TOKEN_MINUTES = 30


# --------------------------------------------------
# VALIDATION
# --------------------------------------------------

def credentials():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        abort(400, "Invalid request.")

    email = data.get("email")
    password = data.get("password")

    if not isinstance(email, str) or not isinstance(password, str):
        abort(400, "Enter your email and password.")

    email = email.strip().lower()

    if (
        len(email) > 254
        or not EMAIL.fullmatch(email)
        or not 0 < len(password) <= 128
    ):
        abort(400, "Enter a valid email and password.")

    return email, password


def strong(password):
    return (
        len(password) >= 8
        and re.search(r"[A-Za-z]", password)
        and re.search(r"\d", password)
    )


# --------------------------------------------------
# USER CREATION
# --------------------------------------------------

def create_user(email, password, role="user"):
    return execute(
        """
        INSERT INTO users (email, password_hash, role)
        VALUES (?, ?, ?)
        """,
        (
            email,
            generate_password_hash(password),
            role
        ),
    )


# --------------------------------------------------
# LOGIN
# --------------------------------------------------

def sign_in(role):
    email, password = credentials()

    user = query_one(
        """
        SELECT id, password_hash, role, is_blocked
        FROM users
        WHERE email = ?
        """,
        (email,)
    )

    valid = check_password_hash(
        user["password_hash"] if user else DUMMY_HASH,
        password
    )

    if not user or not valid or user["role"] != role:
        abort(401, "Incorrect email or password.")

    if user["is_blocked"]:
        abort(403, "This account is blocked. Contact the administrator.")

    start_session(user["id"])

    return jsonify(success=True)


@bp.post("/api/auth/register")
@limiter.limit("5 per minute")
def register():
    email, password = credentials()

    if not strong(password):
        abort(400, "Use 8+ characters with a letter and a number.")

    try:
        create_user(email, password)

    except sqlite3.IntegrityError:
        abort(409, "An account with this email already exists.")

    return jsonify(success=True), 201


@bp.post("/api/auth/login")
@limiter.limit("10 per minute")
def login():
    return sign_in("user")


@bp.post("/api/admin/login")
@limiter.limit("5 per minute")
def admin_login():
    return sign_in("admin")


@bp.post("/api/auth/logout")
def logout():
    session.clear()

    return jsonify(success=True)


# --------------------------------------------------
# FORGOT PASSWORD EMAIL
# --------------------------------------------------

def send_reset_email(email, token):
    username = current_app.config.get("MAIL_USERNAME") or __import__("os").getenv("MAIL_USERNAME")
    password = current_app.config.get("MAIL_PASSWORD") or __import__("os").getenv("MAIL_PASSWORD")
    sender = current_app.config.get("MAIL_DEFAULT_SENDER") or __import__("os").getenv("MAIL_DEFAULT_SENDER")

    server = __import__("os").getenv("MAIL_SERVER", "smtp.gmail.com")
    port = int(__import__("os").getenv("MAIL_PORT", "587"))

    base_url = __import__("os").getenv(
        "APP_BASE_URL",
        "http://127.0.0.1:5000"
    ).rstrip("/")

    if not username or not password or not sender:
        raise RuntimeError("Email configuration is incomplete.")

    reset_url = (
        f"{base_url}/reset-password.html?token={token}"
    )

    message = EmailMessage()

    message["Subject"] = "Captioner - Password Reset"
    message["From"] = sender
    message["To"] = email

    message.set_content(
        f"""
Hello,

We received a request to reset your Captioner account password.

Use the following link to create a new password:

{reset_url}

This link expires in 30 minutes and can only be used once.

If you did not request this, you can ignore this email.

Captioner Team
"""
    )

    with smtplib.SMTP(server, port, timeout=15) as smtp:
        smtp.ehlo()
        smtp.starttls()
        smtp.ehlo()
        smtp.login(username, password)
        smtp.send_message(message)


# --------------------------------------------------
# FORGOT PASSWORD
# --------------------------------------------------

@bp.post("/api/auth/forgot-password")
@limiter.limit("3 per minute")
def forgot_password():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        abort(400, "Invalid request.")

    email = data.get("email")

    if (
        not isinstance(email, str)
        or len(email.strip()) > 254
        or not EMAIL.fullmatch(email.strip())
    ):
        abort(400, "Enter a valid email address.")

    email = email.strip().lower()

    user = query_one(
        """
        SELECT id, email
        FROM users
        WHERE email = ?
        """,
        (email,)
    )

    if user:
        token = secrets.token_urlsafe(32)

        token_hash = hashlib.sha256(
            token.encode("utf-8")
        ).hexdigest()

        expires_at = (
            datetime.now(timezone.utc)
            + timedelta(minutes=RESET_TOKEN_MINUTES)
        ).strftime("%Y-%m-%d %H:%M:%S")

        connection = get_db()

        with connection:
            # Invalidate previous reset links.
            connection.execute(
                """
                DELETE FROM password_reset_tokens
                WHERE user_id = ?
                """,
                (user["id"],)
            )

            # Store only the hashed token.
            connection.execute(
                """
                INSERT INTO password_reset_tokens (
                    user_id,
                    token_hash,
                    expires_at
                )
                VALUES (?, ?, ?)
                """,
                (
                    user["id"],
                    token_hash,
                    expires_at
                )
            )

        try:
            send_reset_email(user["email"], token)

        except Exception:
            current_app.logger.exception(
                "Password reset email could not be sent."
            )

            # Remove the unusable token.
            execute(
                """
                DELETE FROM password_reset_tokens
                WHERE token_hash = ?
                """,
                (token_hash,)
            )

    # Same response whether the email exists or not.
    return jsonify(
        success=True,
        message=(
            "If an account exists with that email, "
            "a password reset link will be sent."
        )
    )


# --------------------------------------------------
# RESET PASSWORD
# --------------------------------------------------

@bp.post("/api/auth/reset-password")
@limiter.limit("5 per minute")
def reset_password():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        abort(400, "Invalid request.")

    token = data.get("token")
    new_password = data.get("password")

    if (
        not isinstance(token, str)
        or not 20 <= len(token) <= 256
        or not isinstance(new_password, str)
        or not 0 < len(new_password) <= 128
    ):
        abort(400, "Invalid reset request.")

    if not strong(new_password):
        abort(
            400,
            "Use 8+ characters with a letter and a number."
        )

    token_hash = hashlib.sha256(
        token.encode("utf-8")
    ).hexdigest()

    connection = get_db()

    try:
        with connection:
            reset_record = connection.execute(
                """
                SELECT id, user_id
                FROM password_reset_tokens
                WHERE token_hash = ?
                AND used_at IS NULL
                AND expires_at > datetime('now')
                """,
                (token_hash,)
            ).fetchone()

            if not reset_record:
                abort(
                    400,
                    "This reset link is invalid or has expired."
                )

            # Atomically consume the token.
            cursor = connection.execute(
                """
                UPDATE password_reset_tokens
                SET used_at = datetime('now')
                WHERE id = ?
                AND used_at IS NULL
                AND expires_at > datetime('now')
                """,
                (reset_record["id"],)
            )

            if cursor.rowcount != 1:
                abort(
                    400,
                    "This reset link is invalid or has expired."
                )

            connection.execute(
                """
                UPDATE users
                SET password_hash = ?
                WHERE id = ?
                """,
                (
                    generate_password_hash(new_password),
                    reset_record["user_id"]
                )
            )

            # Invalidate all other reset tokens.
            connection.execute(
                """
                DELETE FROM password_reset_tokens
                WHERE user_id = ?
                AND id != ?
                """,
                (
                    reset_record["user_id"],
                    reset_record["id"]
                )
            )

    except Exception:
        raise

    return jsonify(
        success=True,
        message="Your password has been reset successfully."
    )


# --------------------------------------------------
# PROFILE
# --------------------------------------------------

@bp.get("/api/profile")
def profile():
    user = current_user()

    if not user:
        abort(401, "Log in again to continue.")

    profile_data = query_one(
        """
        SELECT
            u.email,
            u.created_at,
            (
                SELECT COUNT(*)
                FROM generated_captions c
                WHERE c.user_id = u.id
            ) AS caption_count
        FROM users u
        WHERE u.id = ?
        """,
        (user["id"],)
    )

    if not profile_data:
        abort(404, "User profile not found.")

    return jsonify(
        success=True,
        user={
            "email": profile_data["email"],
            "created_at": profile_data["created_at"],
            "caption_count": profile_data["caption_count"]
        }
    )


# --------------------------------------------------
# CHANGE PASSWORD
# --------------------------------------------------

@bp.put("/api/profile/password")
@limiter.limit("5 per minute")
def change_password():
    user = current_user()

    if not user:
        abort(401, "Log in again to continue.")

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        abort(400, "Invalid request.")

    current_password = data.get("current_password")
    new_password = data.get("new_password")

    if (
        not isinstance(current_password, str)
        or not isinstance(new_password, str)
        or not 0 < len(current_password) <= 128
        or not 0 < len(new_password) <= 128
    ):
        abort(400, "Enter valid password details.")

    account = query_one(
        """
        SELECT password_hash
        FROM users
        WHERE id = ?
        """,
        (user["id"],)
    )

    if not account:
        abort(404, "User account not found.")

    if not check_password_hash(
        account["password_hash"],
        current_password
    ):
        abort(400, "Current password is incorrect.")

    if not strong(new_password):
        abort(
            400,
            "Use 8+ characters with a letter and a number."
        )

    if current_password == new_password:
        abort(
            400,
            "New password must be different from the current password."
        )

    execute(
        """
        UPDATE users
        SET password_hash = ?
        WHERE id = ?
        """,
        (
            generate_password_hash(new_password),
            user["id"]
        )
    )

    return jsonify(
        success=True,
        message="Password changed successfully."
    )


# --------------------------------------------------
# CREATE ADMIN
# --------------------------------------------------

@bp.cli.command("create-admin")
@click.option("--email", prompt=True)
@click.password_option()
def create_admin(email, password):
    email = email.strip().lower()

    if not EMAIL.fullmatch(email) or not strong(password):
        raise click.ClickException(
            "Use a valid email and 8+ characters with a letter and a number."
        )

    try:
        create_user(email, password, "admin")

    except sqlite3.IntegrityError:
        raise click.ClickException("That email already exists.")

    click.echo("Admin created.")


# auth.py