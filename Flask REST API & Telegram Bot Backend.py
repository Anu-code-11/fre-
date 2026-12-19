"""
FRE HAYMANOT SUNDAY SCHOOL (ፍሬ ሀይማኖት ሰንበት ት/ቤት)
Production Backend API + SQLite Database + Telegram Bot Integration

Deploy on Render / Railway / PythonAnywhere.
Set environment variables:
  - SECRET_KEY: strong random secret string
  - ADMIN_USERNAME: admin login username
  - ADMIN_PASSWORD: admin login password
  - TELEGRAM_BOT_TOKEN: your BotFather token
  - TELEGRAM_ADMIN_GROUP_ID: numeric ID of the admin Telegram group
"""

import os
import sqlite3
import datetime
import functools
import requests
from flask import Flask, request, jsonify
from flask_cors import CORS
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
CORS(app)  # Configure specific origins in production (e.g. GitHub Pages URL)

# Secure Configuration from Environment Variables
DB_PATH = os.environ.get("DB_PATH", "fre_haymanot.db")
SECRET_KEY = os.environ.get("SECRET_KEY", "change-this-in-production")
ADMIN_USER = os.environ.get("ADMIN_USERNAME", "admin")
ADMIN_PASS_HASH = generate_password_hash(os.environ.get("ADMIN_PASSWORD", "FreHaymanot2026"))
TG_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
TG_ADMIN_GROUP_ID = os.environ.get("TELEGRAM_ADMIN_GROUP_ID", "")

# --- DATABASE INITIALIZATION ---
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with get_db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS registrations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                full_name TEXT NOT NULL,
                phone TEXT UNIQUE NOT NULL,
                email TEXT,
                gender TEXT,
                age_group TEXT NOT NULL,
                parish TEXT NOT NULL,
                department TEXT NOT NULL,
                address TEXT,
                reason TEXT NOT NULL,
                status TEXT DEFAULT 'Pending',
                created_at TEXT NOT NULL
            )
        """)
        conn.commit()

# Ensure DB exists even when started via Gunicorn
init_db()

# --- TELEGRAM NOTIFICATION HELPER ---
def send_telegram_notification(member_data):
    """Sends a formatted registration alert to the Telegram Admin Group."""
    if not TG_BOT_TOKEN or not TG_ADMIN_GROUP_ID:
        print("[Telegram] Token or Group ID not configured. Skipping notification.")
        return

    text = (
        f"✨ *New Member Registration | አዲስ ምዝገባ*\n\n"
        f"👤 *Name:* {member_data['full_name']}\n"
        f"📞 *Phone:* {member_data['phone']}\n"
        f"🏛 *Parish:* {member_data['parish']}\n"
        f"📌 *Department:* {member_data['department']}\n"
        f"📅 *Date:* {member_data['created_at']}\n"
    )
    url = f"https://api.telegram.org/bot{TG_BOT_TOKEN}/sendMessage"
    try:
        requests.post(url, json={
            "chat_id": TG_ADMIN_GROUP_ID,
            "text": text,
            "parse_mode": "Markdown"
        }, timeout=5)
    except Exception as e:
        print(f"[Telegram Error] {e}")

# --- AUTHENTICATION DECORATOR ---
def require_admin_auth(f):
    @functools.wraps(f)
    def decorated(*args, **kwargs):
        token = request.headers.get("Authorization", "").replace("Bearer ", "")
        if token != SECRET_KEY:
            return jsonify({"error": "Unauthorized access"}), 401
        return f(*args, **kwargs)
    return decorated

# --- PUBLIC API ROUTES ---
@app.route("/api/health", methods=["GET"])
def health_check():
    return jsonify({"status": "ok", "service": "Fre Haymanot API"}), 200

@app.route("/api/register", methods=["POST"])
def register_member():
    data = request.get_json() or {}
    required = ["full_name", "phone", "age_group", "parish", "department", "reason"]
    for field in required:
        if not data.get(field):
            return jsonify({"error": f"Missing required field: {field}"}), 400

    now = datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
    try:
        with get_db() as conn:
            conn.execute("""
                INSERT INTO registrations 
                (full_name, phone, email, gender, age_group, parish, department, address, reason, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                data["full_name"].strip(),
                data["phone"].strip(),
                data.get("email", "").strip(),
                data.get("gender", ""),
                data["age_group"],
                data["parish"].strip(),
                data["department"],
                data.get("address", "").strip(),
                data["reason"].strip(),
                now
            ))
            conn.commit()
    except sqlite3.IntegrityError:
        return jsonify({"error": "This phone number is already registered."}), 409

    # Notify Telegram Admin Group
    data["created_at"] = now
    send_telegram_notification(data)

    return jsonify({"message": "Registration submitted successfully!"}), 201

# --- ADMIN API ROUTES ---
@app.route("/api/admin/login", methods=["POST"])
def admin_login():
    data = request.get_json() or {}
    if data.get("username") == ADMIN_USER and check_password_hash(ADMIN_PASS_HASH, data.get("password", "")):
        return jsonify({"token": SECRET_KEY, "message": "Login successful"}), 200
    return jsonify({"error": "Invalid credentials"}), 401

@app.route("/api/admin/registrations", methods=["GET"])
@require_admin_auth
def get_registrations():
    with get_db() as conn:
        rows = conn.execute("SELECT * FROM registrations ORDER BY id DESC").fetchall()
    return jsonify([dict(r) for r in rows]), 200

@app.route("/api/admin/registrations/<int:reg_id>", methods=["PATCH"])
@require_admin_auth
def update_registration_status(reg_id):
    data = request.get_json() or {}
    status = data.get("status")
    if status not in ["Pending", "Approved", "Rejected"]:
        return jsonify({"error": "Invalid status"}), 400
    with get_db() as conn:
        conn.execute("UPDATE registrations SET status = ? WHERE id = ?", (status, reg_id))
        conn.commit()
    return jsonify({"message": "Status updated"}), 200

@app.route("/api/admin/registrations/<int:reg_id>", methods=["DELETE"])
@require_admin_auth
def delete_registration(reg_id):
    with get_db() as conn:
        conn.execute("DELETE FROM registrations WHERE id = ?", (reg_id,))
        conn.commit()
    return jsonify({"message": "Registration deleted"}), 200

@app.route("/api/admin/stats", methods=["GET"])
@require_admin_auth
def get_stats():
    with get_db() as conn:
        total = conn.execute("SELECT COUNT(*) FROM registrations").fetchone()[0]
        pending = conn.execute("SELECT COUNT(*) FROM registrations WHERE status = 'Pending'").fetchone()[0]
        approved = conn.execute("SELECT COUNT(*) FROM registrations WHERE status = 'Approved'").fetchone()[0]
    return jsonify({"total": total, "pending": pending, "approved": approved}), 200

if __name__ == "__main__":
    init_db()
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)