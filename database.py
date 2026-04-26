import sqlite3
from datetime import datetime

DB_NAME = "cloak.db"

def get_connection():
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    return conn

def create_tables():
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            house TEXT DEFAULT 'Gryffindor',
            theme TEXT DEFAULT 'dark',
            last_color TEXT DEFAULT '#FF0000',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    # Safely add columns if missing (handles old DB)
    for col, coltype, default in [
        ("house",      "TEXT", "'Gryffindor'"),
        ("theme",      "TEXT", "'dark'"),
        ("last_color", "TEXT", "'#FF0000'"),
    ]:
        try:
            cursor.execute(f"ALTER TABLE users ADD COLUMN {col} {coltype} DEFAULT {default}")
        except Exception:
            pass

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            start_time TIMESTAMP,
            end_time TIMESTAMP,
            duration_seconds INTEGER DEFAULT 0,
            cloak_color TEXT,
            background_used TEXT,
            FOREIGN KEY(user_id) REFERENCES users(id)
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS color_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            color TEXT,
            used_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(user_id) REFERENCES users(id)
        )
    ''')

    try:
        cursor.execute("ALTER TABLE color_history ADD COLUMN color TEXT")
    except Exception:
        pass

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS backgrounds (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            filename TEXT,
            uploaded_by INTEGER,
            uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(uploaded_by) REFERENCES users(id)
        )
    ''')

    conn.commit()
    conn.close()

# ── USER FUNCTIONS ───────────────────────────────────────────────

def register_user(username, password, house):
    try:
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO users (username, password, house) VALUES (?, ?, ?)",
            (username, password, house)
        )
        conn.commit()
        conn.close()
        return True, "Registration successful!"
    except sqlite3.IntegrityError:
        return False, "Username already exists. Choose another."

def login_user(username, password):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT * FROM users WHERE username=? AND password=?",
        (username, password)
    )
    user = cursor.fetchone()
    conn.close()
    if user:
        return True, dict(user)
    return False, None

def update_theme(user_id, theme):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE users SET theme=? WHERE id=?", (theme, user_id))
    conn.commit()
    conn.close()

def update_last_color(user_id, color):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE users SET last_color=? WHERE id=?", (color, user_id))
    conn.commit()
    conn.close()

# ── SESSION FUNCTIONS ────────────────────────────────────────────

def start_session(user_id, cloak_color, background_used="None"):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO sessions (user_id, start_time, cloak_color, background_used) VALUES (?, ?, ?, ?)",
        (user_id, datetime.now(), cloak_color, background_used)
    )
    session_id = cursor.lastrowid
    conn.commit()
    conn.close()
    log_color(user_id, cloak_color)
    return session_id

def end_session(session_id):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT start_time FROM sessions WHERE id=?", (session_id,))
    row = cursor.fetchone()
    if row:
        start = datetime.fromisoformat(row["start_time"])
        duration = int((datetime.now() - start).total_seconds())
        cursor.execute(
            "UPDATE sessions SET end_time=?, duration_seconds=? WHERE id=?",
            (datetime.now(), duration, session_id)
        )
        conn.commit()
    conn.close()

def log_color(user_id, color):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO color_history (user_id, color) VALUES (?, ?)",
        (user_id, color)
    )
    conn.commit()
    conn.close()

# ── STATS FUNCTIONS ──────────────────────────────────────────────

def get_user_sessions(user_id):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT * FROM sessions WHERE user_id=? ORDER BY start_time DESC",
        (user_id,)
    )
    rows = [dict(r) for r in cursor.fetchall()]
    conn.close()
    return rows

def get_invisibility_score(user_id):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT SUM(duration_seconds) as total FROM sessions WHERE user_id=?",
        (user_id,)
    )
    row = cursor.fetchone()
    conn.close()
    total = row["total"] if row["total"] else 0
    return min(int(total // 10), 9999)

def get_color_stats(user_id):
    try:
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute(
            "SELECT color, COUNT(*) as count FROM color_history WHERE user_id=? GROUP BY color ORDER BY count DESC",
            (user_id,)
        )
        rows = [dict(r) for r in cursor.fetchall()]
        conn.close()
        return rows
    except Exception:
        return []

def get_total_sessions(user_id):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) as c FROM sessions WHERE user_id=?", (user_id,))
    row = cursor.fetchone()
    conn.close()
    return row["c"] if row else 0

def get_total_time(user_id):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT SUM(duration_seconds) as t FROM sessions WHERE user_id=?", (user_id,))
    row = cursor.fetchone()
    conn.close()
    return row["t"] if row["t"] else 0

# ── BACKGROUND FUNCTIONS ─────────────────────────────────────────

def save_background(filename, user_id):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO backgrounds (filename, uploaded_by) VALUES (?, ?)",
        (filename, user_id)
    )
    conn.commit()
    conn.close()

def get_backgrounds(user_id):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT * FROM backgrounds WHERE uploaded_by=? ORDER BY uploaded_at DESC",
        (user_id,)
    )
    rows = [dict(r) for r in cursor.fetchall()]
    conn.close()
    return rows

if __name__ == "__main__":
    create_tables()
    print("✅ All tables created successfully!")
    print("🧙 Harry Potter Invisibility Cloak DB is ready!")
