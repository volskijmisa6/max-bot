import sqlite3
from contextlib import contextmanager
from datetime import datetime

DB_PATH = "bot.db"


def init_db():
    with get_conn() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            user_id             TEXT PRIMARY KEY,
            username            TEXT,
            balance             INTEGER DEFAULT 0,
            rank                TEXT DEFAULT 'newbie',
            rank_since          TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            specializations     TEXT DEFAULT '',
            permissions         TEXT DEFAULT '',
            xp                  INTEGER DEFAULT 0,
            reputation          INTEGER DEFAULT 50,
            invites_total       INTEGER DEFAULT 0,
            probation_end       TIMESTAMP,
            last_active         TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            msg_today           INTEGER DEFAULT 0,
            msg_reset_date      TEXT DEFAULT '',
            achievements        TEXT DEFAULT '',
            title               TEXT DEFAULT '',
            login_streak        INTEGER DEFAULT 0,
            days_with_max_rep   INTEGER DEFAULT 0,
            days_without_penalty INTEGER DEFAULT 0,
            helps_given         INTEGER DEFAULT 0,
            near_demotions      INTEGER DEFAULT 0,
            joined_at           TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS invites (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            inviter_id TEXT,
            invitee_id TEXT,
            rewarded INTEGER DEFAULT 1,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT,
            text TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS rep_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT,
            delta INTEGER,
            reason TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS votes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            candidate_id TEXT,
            rank TEXT,
            started_at TIMESTAMP,
            ends_at TIMESTAMP,
            status TEXT DEFAULT 'active'
        );

        CREATE TABLE IF NOT EXISTS vote_ballots (
            vote_id INTEGER,
            voter_id TEXT,
            choice TEXT,
            UNIQUE(vote_id, voter_id)
        );

        CREATE TABLE IF NOT EXISTS antifarm_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT,
            action TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS daily_limits (
            user_id TEXT,
            date TEXT,
            xp_earned INTEGER DEFAULT 0,
            coins_earned INTEGER DEFAULT 0,
            UNIQUE(user_id, date)
        );

        CREATE TABLE IF NOT EXISTS device_fingerprints (
            user_id TEXT,
            fingerprint TEXT,
            UNIQUE(user_id, fingerprint)
        );
        """)


@contextmanager
def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def get_user(user_id):
    with get_conn() as conn:
        return conn.execute("SELECT * FROM users WHERE user_id=?", (user_id,)).fetchone()


def ensure_user(user_id, username=None):
    with get_conn() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO users (user_id, username) VALUES (?, ?)",
            (user_id, username)
        )


def add_balance(user_id, amount):
    with get_conn() as conn:
        conn.execute("UPDATE users SET balance = balance + ? WHERE user_id=?", (amount, user_id))


def spend(user_id, amount):
    with get_conn() as conn:
        cur = conn.execute("UPDATE users SET balance = balance - ? WHERE user_id=? AND balance >= ?",
                           (amount, user_id, amount))
        return cur.rowcount > 0


def add_xp(user_id, amount):
    with get_conn() as conn:
        conn.execute("UPDATE users SET xp = xp + ? WHERE user_id=?", (amount, user_id))


def set_role(user_id, role):
    with get_conn() as conn:
        conn.execute("UPDATE users SET rank=?, rank_since=CURRENT_TIMESTAMP WHERE user_id=?", (role, user_id))


def add_permission(user_id, perm):
    with get_conn() as conn:
        row = conn.execute("SELECT permissions FROM users WHERE user_id=?", (user_id,)).fetchone()
        perms = set((row["permissions"] or "").split(",")) - {""}
        perms.add(perm)
        conn.execute("UPDATE users SET permissions=? WHERE user_id=?", (",".join(perms), user_id))


def count_members():
    with get_conn() as conn:
        return conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]


def count_rank(rank):
    with get_conn() as conn:
        return conn.execute("SELECT COUNT(*) FROM users WHERE rank=?", (rank,)).fetchone()[0]


def get_all_by_rank(rank):
    with get_conn() as conn:
        return conn.execute("SELECT user_id FROM users WHERE rank=?", (rank,)).fetchall()


def get_all_users():
    with get_conn() as conn:
        return conn.execute("SELECT * FROM users").fetchall()


def save_message(user_id, text):
    with get_conn() as conn:
        conn.execute("INSERT INTO messages (user_id, text) VALUES (?, ?)", (user_id, text))