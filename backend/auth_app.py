"""Authentication wrapper around the existing MapsDataViewerHandler.

This module is intentionally additive: it imports the original handler from
app.py and subclasses it to add session-cookie auth, /api/auth/* endpoints,
and admin-only /api/users management. The original app.py is untouched.
"""

import json
import os
import secrets
import sys
import time
from datetime import datetime, timedelta, timezone
from email.utils import formatdate
from hashlib import scrypt
from http.cookies import SimpleCookie
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

import psycopg
from psycopg.rows import dict_row

from app import HOST, PORT, MapsDataViewerHandler


DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
SESSION_COOKIE = "gms_session"
SESSION_TTL = timedelta(days=7)
SCRYPT_N = 2 ** 14
SCRYPT_R = 8
SCRYPT_P = 1
DATA_DIR = Path(os.environ.get("DATA_DIR", Path(__file__).resolve().parent))
ADMIN_CREDS_FILE = DATA_DIR / "INITIAL_ADMIN_CREDENTIALS.txt"

PUBLIC_GET_API_PATHS = {"/api/health"}
PUBLIC_POST_API_PATHS = {"/api/auth/login"}


def db_connect():
    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL is not configured.")
    return psycopg.connect(DATABASE_URL, row_factory=dict_row)


def wait_for_database(retries=60, delay=1.0):
    last_error = None
    for _ in range(retries):
        try:
            with db_connect() as conn, conn.cursor() as cur:
                cur.execute("SELECT 1;")
            return
        except Exception as error:
            last_error = error
            time.sleep(delay)
    raise RuntimeError(f"Database unavailable after retries: {last_error}")


def init_schema():
    with db_connect() as conn, conn.cursor() as cur:
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id SERIAL PRIMARY KEY,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                salt TEXT NOT NULL,
                is_admin BOOLEAN NOT NULL DEFAULT FALSE,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                expires_at TIMESTAMPTZ NOT NULL
            );
            """
        )
        conn.commit()


def hash_password(password, salt=None):
    if salt is None:
        salt = secrets.token_hex(16)
    derived = scrypt(
        password.encode("utf-8"),
        salt=salt.encode("utf-8"),
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=64,
        maxmem=64 * 1024 * 1024,
    )
    return salt, derived.hex()


def verify_password(password, salt, expected_hash):
    _, derived = hash_password(password, salt)
    return secrets.compare_digest(derived, expected_hash)


def ensure_initial_admin():
    with db_connect() as conn, conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) AS n FROM users WHERE is_admin = TRUE;")
        if cur.fetchone()["n"] > 0:
            return
        username = os.environ.get("INITIAL_ADMIN_USERNAME", "admin").strip() or "admin"
        password = secrets.token_urlsafe(12)
        salt, password_hash = hash_password(password)
        cur.execute(
            "INSERT INTO users (username, password_hash, salt, is_admin) "
            "VALUES (%s, %s, %s, TRUE);",
            (username, password_hash, salt),
        )
        conn.commit()
        report_initial_admin(username, password)


def report_initial_admin(username, password):
    banner = (
        "\n"
        + "=" * 64
        + "\n  INITIAL ADMIN CREDENTIALS (only shown once)\n"
        + f"  Username: {username}\n"
        + f"  Password: {password}\n"
        + f"  Saved to: {ADMIN_CREDS_FILE}\n"
        + "=" * 64
        + "\n"
    )
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        ADMIN_CREDS_FILE.write_text(
            "Username: {u}\nPassword: {p}\nGenerated at: {t}\n".format(
                u=username,
                p=password,
                t=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            ),
            encoding="utf-8",
        )
    except Exception:
        pass
    print(banner, flush=True)


def create_session(user_id):
    token = secrets.token_urlsafe(32)
    expires_at = datetime.now(timezone.utc) + SESSION_TTL
    with db_connect() as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO sessions (token, user_id, expires_at) VALUES (%s, %s, %s);",
            (token, user_id, expires_at),
        )
        conn.commit()
    return token, expires_at


def get_user_by_session(token):
    if not token:
        return None
    try:
        with db_connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT u.id, u.username, u.is_admin
                FROM sessions s
                JOIN users u ON u.id = s.user_id
                WHERE s.token = %s AND s.expires_at > NOW();
                """,
                (token,),
            )
            return cur.fetchone()
    except Exception:
        return None


def delete_session(token):
    if not token:
        return
    try:
        with db_connect() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM sessions WHERE token = %s;", (token,))
            conn.commit()
    except Exception:
        pass


def cleanup_expired_sessions():
    try:
        with db_connect() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM sessions WHERE expires_at < NOW();")
            conn.commit()
    except Exception:
        pass


def build_session_cookie(value, expires=None, max_age=None, clear=False):
    parts = [f"{SESSION_COOKIE}={value}", "Path=/", "HttpOnly", "SameSite=Lax"]
    if clear:
        parts.append("Max-Age=0")
        parts.append("Expires=Thu, 01 Jan 1970 00:00:00 GMT")
    else:
        if expires is not None:
            parts.append("Expires=" + formatdate(timeval=expires.timestamp(), usegmt=True))
        if max_age is not None:
            parts.append(f"Max-Age={max_age}")
    return "; ".join(parts)


class AuthMapsHandler(MapsDataViewerHandler):
    server_version = "MapsDataViewer/1.0-auth"

    def _get_session_token(self):
        raw = self.headers.get("Cookie", "")
        if not raw:
            return ""
        try:
            jar = SimpleCookie()
            jar.load(raw)
        except Exception:
            return ""
        if SESSION_COOKIE not in jar:
            return ""
        return jar[SESSION_COOKIE].value or ""

    def _current_user(self):
        return get_user_by_session(self._get_session_token())

    def _send_json_with_cookie(self, status, payload, cookie_header=None):
        data = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        if cookie_header:
            self.send_header("Set-Cookie", cookie_header)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/api/auth/me":
            user = self._current_user()
            if not user:
                self.send_json(401, {"error": "Not authenticated"})
                return
            self.send_json(
                200,
                {
                    "id": user["id"],
                    "username": user["username"],
                    "isAdmin": bool(user["is_admin"]),
                },
            )
            return

        if path == "/api/users":
            user = self._current_user()
            if not user:
                self.send_json(401, {"error": "Not authenticated"})
                return
            if not user["is_admin"]:
                self.send_json(403, {"error": "Forbidden"})
                return
            self._handle_list_users()
            return

        if path.startswith("/api/") and path not in PUBLIC_GET_API_PATHS:
            if not self._current_user():
                self.send_json(401, {"error": "Not authenticated"})
                return

        super().do_GET()

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/api/auth/login":
            self._handle_login()
            return

        if path == "/api/auth/logout":
            delete_session(self._get_session_token())
            self._send_json_with_cookie(
                200,
                {"ok": True},
                build_session_cookie("", clear=True),
            )
            return

        if path == "/api/users":
            user = self._current_user()
            if not user:
                self.send_json(401, {"error": "Not authenticated"})
                return
            if not user["is_admin"]:
                self.send_json(403, {"error": "Forbidden"})
                return
            self._handle_create_user()
            return

        if path.startswith("/api/") and path not in PUBLIC_POST_API_PATHS:
            if not self._current_user():
                self.send_json(401, {"error": "Not authenticated"})
                return

        super().do_POST()

    def do_DELETE(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path.startswith("/api/users/"):
            user = self._current_user()
            if not user:
                self.send_json(401, {"error": "Not authenticated"})
                return
            if not user["is_admin"]:
                self.send_json(403, {"error": "Forbidden"})
                return
            tail = path[len("/api/users/"):]
            try:
                target_id = int(tail)
            except ValueError:
                self.send_json(400, {"error": "Invalid user id"})
                return
            self._handle_delete_user(user, target_id)
            return

        self.send_json(404, {"error": "Not found"})

    def _handle_login(self):
        try:
            body = self.read_json_body()
        except ValueError as error:
            self.send_json(400, {"error": str(error)})
            return

        username = str(body.get("username") or "").strip()
        password = str(body.get("password") or "")
        if not username or not password:
            self.send_json(400, {"error": "Username and password are required."})
            return

        try:
            with db_connect() as conn, conn.cursor() as cur:
                cur.execute(
                    "SELECT id, username, password_hash, salt, is_admin "
                    "FROM users WHERE username = %s;",
                    (username,),
                )
                row = cur.fetchone()
        except Exception as error:
            self.send_json(500, {"error": "Database error.", "detail": str(error)})
            return

        if not row or not verify_password(password, row["salt"], row["password_hash"]):
            self.send_json(401, {"error": "Invalid username or password."})
            return

        token, expires_at = create_session(row["id"])
        cookie_header = build_session_cookie(
            token,
            expires=expires_at,
            max_age=int(SESSION_TTL.total_seconds()),
        )
        self._send_json_with_cookie(
            200,
            {
                "ok": True,
                "user": {
                    "id": row["id"],
                    "username": row["username"],
                    "isAdmin": bool(row["is_admin"]),
                },
            },
            cookie_header,
        )

    def _handle_list_users(self):
        with db_connect() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT id, username, is_admin, created_at "
                "FROM users ORDER BY id ASC;"
            )
            rows = cur.fetchall()
        self.send_json(
            200,
            {
                "users": [
                    {
                        "id": r["id"],
                        "username": r["username"],
                        "isAdmin": bool(r["is_admin"]),
                        "createdAt": r["created_at"].isoformat()
                        if r["created_at"]
                        else "",
                    }
                    for r in rows
                ]
            },
        )

    def _handle_create_user(self):
        try:
            body = self.read_json_body()
        except ValueError as error:
            self.send_json(400, {"error": str(error)})
            return

        username = str(body.get("username") or "").strip()
        password = str(body.get("password") or "")
        is_admin = bool(body.get("isAdmin"))

        if not username or not password:
            self.send_json(400, {"error": "Username and password are required."})
            return
        if len(username) > 64:
            self.send_json(400, {"error": "Username is too long."})
            return
        if len(password) < 8:
            self.send_json(400, {"error": "Password must be at least 8 characters."})
            return

        salt, password_hash = hash_password(password)
        try:
            with db_connect() as conn, conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO users (username, password_hash, salt, is_admin) "
                    "VALUES (%s, %s, %s, %s) "
                    "RETURNING id, username, is_admin, created_at;",
                    (username, password_hash, salt, is_admin),
                )
                row = cur.fetchone()
                conn.commit()
        except psycopg.errors.UniqueViolation:
            self.send_json(409, {"error": "Username already exists."})
            return
        except Exception as error:
            self.send_json(500, {"error": "Database error.", "detail": str(error)})
            return

        self.send_json(
            201,
            {
                "user": {
                    "id": row["id"],
                    "username": row["username"],
                    "isAdmin": bool(row["is_admin"]),
                    "createdAt": row["created_at"].isoformat()
                    if row["created_at"]
                    else "",
                }
            },
        )

    def _handle_delete_user(self, current_user, target_id):
        if target_id == current_user["id"]:
            self.send_json(400, {"error": "You cannot delete your own account."})
            return
        try:
            with db_connect() as conn, conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM users WHERE id = %s RETURNING id;",
                    (target_id,),
                )
                row = cur.fetchone()
                conn.commit()
        except Exception as error:
            self.send_json(500, {"error": "Database error.", "detail": str(error)})
            return
        if not row:
            self.send_json(404, {"error": "User not found."})
            return
        self.send_json(200, {"ok": True})


def main():
    wait_for_database()
    init_schema()
    ensure_initial_admin()
    cleanup_expired_sessions()
    server = ThreadingHTTPServer((HOST, PORT), AuthMapsHandler)
    if sys.stdout:
        print(
            f"Google Maps data viewer (auth) running at http://{HOST}:{PORT}",
            flush=True,
        )
    server.serve_forever()


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        (Path(__file__).resolve().parent / "server.fatal.log").write_text(
            str(error),
            encoding="utf-8",
        )
        raise
