import os
import psycopg2
from psycopg2.extras import RealDictCursor
from contextlib import contextmanager
from datetime import datetime

DATABASE_URL = os.getenv("DATABASE_URL")

if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL не установлен! Добавь его в переменные окружения Render.")


def parse_datetime(value):
    """Универсальный парсер дат. Работает и со строкой, и с datetime-объектом."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value))


def init_db():
    """Создает все таблицы при первом запуске."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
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
                    id SERIAL PRIMARY KEY,
                    inviter_id TEXT,
                    invitee_id TEXT,
                    rewarded INTEGER DEFAULT 1,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS messages (
                    id SERIAL PRIMARY KEY,
                    user_id TEXT,
                    text TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS rep_log (
                    id SERIAL PRIMARY KEY,
                    user_id TEXT,
                    delta INTEGER,
                    reason TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS votes (
                    id SERIAL PRIMARY KEY,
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
                    id SERIAL PRIMARY KEY,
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
    """Контекстный менеджер для работы с подключением к БД."""
    conn = psycopg2.connect(DATABASE_URL, cursor_factory=RealDictCursor)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_user(user_id):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM users WHERE user_id=%s", (str(user_id),))
            return cur.fetchone()


def ensure_user(user_id, username=None):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO users (user_id, username) VALUES (%s, %s) ON CONFLICT (user_id) DO NOTHING",
                (str(user_id), username)
            )


def add_balance(user_id, amount):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE users SET balance = balance + %s WHERE user_id=%s", (amount, str(user_id)))


def spend(user_id, amount):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE users SET balance = balance - %s WHERE user_id=%s AND balance >= %s",
                        (amount, str(user_id), amount))
            return cur.rowcount > 0


def add_xp(user_id, amount):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE users SET xp = xp + %s WHERE user_id=%s", (amount, str(user_id)))


def add_reputation(user_id, delta):
    """Изменяет репутацию пользователя."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE users SET reputation = reputation + %s WHERE user_id=%s", (delta, str(user_id)))


def set_role(user_id, role):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE users SET rank=%s, rank_since=CURRENT_TIMESTAMP WHERE user_id=%s", (role, str(user_id)))


def add_permission(user_id, perm):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT permissions FROM users WHERE user_id=%s", (str(user_id),))
            row = cur.fetchone()
            perms = set((row["permissions"] or "").split(",")) - {""}
            perms.add(perm)
            cur.execute("UPDATE users SET permissions=%s WHERE user_id=%s", (",".join(perms), str(user_id)))


def count_members():
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM users")
            return cur.fetchone()[0]


def count_rank(rank):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM users WHERE rank=%s", (rank,))
            return cur.fetchone()[0]


def get_all_by_rank(rank):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT user_id FROM users WHERE rank=%s", (rank,))
            return cur.fetchall()


def get_all_users():
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM users")
            return cur.fetchall()


def save_message(user_id, text):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO messages (user_id, text) VALUES (%s, %s)", (str(user_id), text))