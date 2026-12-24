"""
Модуль разграничения прав доступа (Module 15)

Роли: viewer (Наблюдатель) < analyst (Аналитик) < admin (Администратор).
Права задаются одной таблицей RULES: «страница → минимальная роль».
Проверка выполняется для каждого запроса (before_app_request),
поэтому код модулей 11, 12 и 14 менять не нужно.
"""
import hmac
import os
import re
import secrets
import sqlite3
import time

from flask import (Blueprint, abort, flash, g, jsonify, redirect, render_template,
                   request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

from modules.stats import get_db

auth_bp = Blueprint("auth", __name__, template_folder="../templates")

ROLES = {"viewer": "Наблюдатель", "analyst": "Аналитик", "admin": "Администратор"}
RANK = {"viewer": 1, "analyst": 2, "admin": 3}

# страница (endpoint) -> минимальная роль; "api" = ключ датчика или администратор
RULES = {
    "index": "viewer",
    "forecast.index": "analyst",
    "forecast.api_forecast": "analyst",
    "stats.index": "analyst",
    "stats.export_csv": "analyst",
    "stats.api_routes": "analyst",
    "stats.api_counts_list": "analyst",
    "stats.api_stats": "analyst",
    "stats.add": "admin",
    "stats.delete": "admin",
    "stats.generate": "admin",
    "stats.api_counts_add": "api",
    "auth.users": "admin",
    "auth.add_user": "admin",
    "auth.change_role": "admin",
    "auth.delete_user": "admin",
}
PUBLIC = {"auth.login"}
DEFAULT_ROLE = "viewer"  # для страниц, которых нет в таблице (например, будущих модулей)
API_KEY = os.environ.get("API_KEY", "demo-key")
DEMO_MODE = os.environ.get("DEMO_MODE", "1") != "0"
_failed = {}  # IP -> время неудачных попыток входа


def init_auth(app):
    """Подключение модуля: ключ сессии, таблица пользователей, страницы входа."""
    app.secret_key = os.environ.get("SECRET_KEY", "dev-secret-change-me")
    app.config.update(
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=bool(os.environ.get("RENDER")),
    )
    init_auth_db()
    app.register_blueprint(auth_bp)
    for code, text in {
        400: "Форма устарела или повреждена. Вернитесь назад, обновите страницу и повторите.",
        403: "У вашей роли нет доступа к этой странице.",
        404: "Такой страницы нет.",
    }.items():
        app.register_error_handler(
            code, lambda e, c=code, t=text: (render_template("auth_error.html", code=c, message=t), c))


def init_auth_db():
    conn = get_db()
    conn.execute("""CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT NOT NULL UNIQUE,
        password_hash TEXT NOT NULL,
        full_name TEXT,
        role TEXT NOT NULL CHECK (role IN ('viewer', 'analyst', 'admin')),
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )""")
    if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
        for username, env, default, name, role in [
            ("admin", "ADMIN_PASSWORD", "admin123", "Администратор", "admin"),
            ("analyst", "ANALYST_PASSWORD", "analyst123", "Аналитик", "analyst"),
            ("viewer", "VIEWER_PASSWORD", "viewer123", "Наблюдатель", "viewer"),
        ]:
            conn.execute("INSERT INTO users (username, password_hash, full_name, role) VALUES (?, ?, ?, ?)",
                         (username, generate_password_hash(os.environ.get(env, default)), name, role))
    conn.commit()
    conn.close()


def current_user():
    if "user" not in g:
        g.user = None
        uid = session.get("user_id")
        if uid:
            conn = get_db()
            g.user = conn.execute("SELECT id, username, full_name, role FROM users WHERE id = ?",
                                  (uid,)).fetchone()
            conn.close()
    return g.user


def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(16)
    return session["csrf"]


@auth_bp.app_context_processor
def inject_auth():
    user = current_user()
    return {
        "user": user,
        "role_labels": ROLES,
        "csrf_token": csrf_token,
        "has_role": lambda role: bool(user and RANK[user["role"]] >= RANK[role]),
    }


@auth_bp.before_app_request
def check_access():
    """Главная проверка: кто делает запрос и хватает ли ему прав."""
    endpoint = request.endpoint
    if endpoint is None or endpoint == "static" or endpoint.endswith(".static"):
        return None

    # защита форм модуля 15 от подделки запросов
    if request.method == "POST" and endpoint.startswith("auth."):
        sent = request.form.get("csrf_token", "").encode()
        if not sent or not hmac.compare_digest(sent, session.get("csrf", "").encode()):
            abort(400)

    if endpoint in PUBLIC:
        return None

    need = RULES.get(endpoint, DEFAULT_ROLE)
    if need == "api":
        key = request.headers.get("X-API-Key", "")
        if key and hmac.compare_digest(key.encode(), API_KEY.encode()):
            return None
        need = "admin"

    is_api = "/api/" in request.path
    user = current_user()
    if user is None:
        if is_api:
            return jsonify(error="Требуется вход или ключ X-API-Key."), 401
        nxt = request.full_path.rstrip("?") if request.method == "GET" else None
        return redirect(url_for("auth.login", next=nxt))
    if RANK[user["role"]] < RANK[need]:
        if is_api:
            return jsonify(error="Недостаточно прав."), 403
        abort(403)
    return None


# ---------- вход и выход ----------
def _client_ip():
    return request.headers.get("X-Forwarded-For", request.remote_addr or "").split(",")[0].strip()


def _too_many_attempts(ip):
    now = time.time()
    _failed[ip] = [t for t in _failed.get(ip, []) if now - t < 300]
    return len(_failed[ip]) >= 5


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user():
        return redirect(url_for("index"))
    if request.method == "POST":
        ip = _client_ip()
        if _too_many_attempts(ip):
            flash("Слишком много неудачных попыток. Подождите 5 минут.", "error")
        else:
            conn = get_db()
            row = conn.execute("SELECT * FROM users WHERE username = ?",
                               (request.form.get("username", "").strip(),)).fetchone()
            conn.close()
            if row and check_password_hash(row["password_hash"], request.form.get("password", "")):
                session.clear()
                session["user_id"] = row["id"]
                nxt = request.args.get("next", "")
                if not nxt.startswith("/") or nxt.startswith("//"):
                    nxt = url_for("index")
                return redirect(nxt)
            _failed.setdefault(ip, []).append(time.time())
            flash("Неверный логин или пароль.", "error")
    return render_template("login.html", demo=DEMO_MODE)


@auth_bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("auth.login"))


# ---------- управление пользователями (только администратор) ----------
@auth_bp.route("/users")
def users():
    conn = get_db()
    rows = conn.execute("SELECT id, username, full_name, role, created_at FROM users ORDER BY id").fetchall()
    conn.close()
    return render_template("users.html", rows=rows)


@auth_bp.route("/users/add", methods=["POST"])
def add_user():
    username = request.form.get("username", "").strip()
    password = request.form.get("password", "")
    role = request.form.get("role", "")
    full_name = request.form.get("full_name", "").strip()[:80]
    if not re.fullmatch(r"[A-Za-z0-9_.-]{3,32}", username):
        flash("Логин: 3–32 символа, только латинские буквы, цифры и _ . -", "error")
    elif len(password) < 6:
        flash("Пароль должен быть не короче 6 символов.", "error")
    elif role not in ROLES:
        flash("Выберите роль из списка.", "error")
    else:
        conn = get_db()
        try:
            conn.execute("INSERT INTO users (username, password_hash, full_name, role) VALUES (?, ?, ?, ?)",
                         (username, generate_password_hash(password), full_name, role))
            conn.commit()
            flash(f"Пользователь {username} добавлен.", "ok")
        except sqlite3.IntegrityError:
            flash("Пользователь с таким логином уже есть.", "error")
        finally:
            conn.close()
    return redirect(url_for("auth.users"))


@auth_bp.route("/users/<int:uid>/role", methods=["POST"])
def change_role(uid):
    role = request.form.get("role", "")
    if role not in ROLES:
        abort(400)
    if uid == current_user()["id"]:
        flash("Нельзя изменить собственную роль.", "error")
    else:
        conn = get_db()
        conn.execute("UPDATE users SET role = ? WHERE id = ?", (role, uid))
        conn.commit()
        conn.close()
        flash("Роль изменена.", "ok")
    return redirect(url_for("auth.users"))


@auth_bp.route("/users/<int:uid>/delete", methods=["POST"])
def delete_user(uid):
    if uid == current_user()["id"]:
        flash("Нельзя удалить собственную учётную запись.", "error")
    else:
        conn = get_db()
        conn.execute("DELETE FROM users WHERE id = ?", (uid,))
        conn.commit()
        conn.close()
        flash("Пользователь удалён.", "ok")
    return redirect(url_for("auth.users"))
