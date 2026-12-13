import os
import psycopg2
from psycopg2.extras import RealDictCursor
from contextlib import contextmanager
from datetime import datetime

DATABASE_URL = os.getenv("DATABASE_URL")

if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL не установлен! Добавь его в переменные окружения Render.")


def parse_datetime(value):
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value))


def init_db():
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
                    joined_at           TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    promotion_cooldown  TIMESTAMP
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
                    target_rank TEXT,
                    started_at TIMESTAMP,
                    ends_at TIMESTAMP,
                    status TEXT DEFAULT 'active',
                    result TEXT
                );

                CREATE TABLE IF NOT EXISTS vote_ballots (
                    vote_id INTEGER,
                    voter_id TEXT,
                    choice TEXT,
                    voted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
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


def get_all_users():
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM users")
            return cur.fetchall()


def save_message(user_id, text):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO messages (user_id, text) VALUES (%s, %s)", (str(user_id), text))


# ⬇️ НОВОЕ: Функции для голосований

def get_voters_for_promotion():
    """Возвращает список user_id всех модераторов и выше."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT user_id, username FROM users 
                WHERE rank IN ('mod', 'sr_mod', 'admin', 'head_admin')
            """)
            return cur.fetchall()


def create_promotion_vote(candidate_id, target_rank, ends_at):
    """Создаёт голосование за повышение."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO votes (candidate_id, target_rank, started_at, ends_at, status)
                VALUES (%s, %s, %s, %s, 'active')
                RETURNING id
            """, (str(candidate_id), target_rank, datetime.now(), ends_at))
            return cur.fetchone()["id"]


def get_active_promotion_vote(candidate_id):
    """Возвращает активное голосование за повышение кандидата (если есть)."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT * FROM votes 
                WHERE candidate_id=%s AND status='active' AND target_rank IS NOT NULL
                ORDER BY started_at DESC LIMIT 1
            """, (str(candidate_id),))
            return cur.fetchone()


def cast_promotion_vote(vote_id, voter_id, choice):
    """Голосует за/против повышения. Возвращает True если голос учтён, False если уже голосовал."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT choice FROM vote_ballots WHERE vote_id=%s AND voter_id=%s",
                        (vote_id, str(voter_id)))
            if cur.fetchone():
                return False
            cur.execute("INSERT INTO vote_ballots (vote_id, voter_id, choice) VALUES (%s, %s, %s)",
                        (vote_id, str(voter_id), choice))
            return True


def get_vote_results(vote_id):
    """Возвращает результаты голосования."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT choice, COUNT(*) AS count 
                FROM vote_ballots 
                WHERE vote_id=%s 
                GROUP BY choice
            """, (vote_id,))
            results = {row["choice"]: row["count"] for row in cur.fetchall()}
            return results.get("yes", 0), results.get("no", 0), results.get("yes", 0) + results.get("no", 0)


def close_vote(vote_id, result):
    """Закрывает голосование с указанием результата."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE votes SET status='closed', result=%s WHERE id=%s",
                        (result, vote_id))


def get_all_active_votes():
    """Возвращает все активные голосования."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM votes WHERE status='active'")
            return cur.fetchall()


def set_promotion_cooldown(user_id, until):
    """Устанавливает кулдаун на повторную подачу заявки."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE users SET promotion_cooldown=%s WHERE user_id=%s",
                        (until, str(user_id)))