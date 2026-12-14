import os
import psycopg2
from psycopg2.extras import RealDictCursor
from contextlib import contextmanager
from datetime import datetime

DATABASE_URL = os.getenv("DATABASE_URL")

if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL не установлен!")


def parse_datetime(value):
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value))


def init_db():
    with get_conn() as conn:
        with conn.cursor() as cur:
            # ⬇️ КРИТИЧЕСКИ ВАЖНО: chat_id теперь часть первичного ключа
            cur.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    chat_id             TEXT NOT NULL,
                    user_id             TEXT NOT NULL,
                    username            TEXT,
                    balance             INTEGER DEFAULT 0,
                    rank                TEXT DEFAULT 'newbie',
                    rank_since          TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    specializations     TEXT DEFAULT '',
                    permissions         TEXT DEFAULT '',
                    xp                  INTEGER DEFAULT 0,
                    reputation          INTEGER DEFAULT 50,
                    invites_total       INTEGER DEFAULT 0,
                    last_active         TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    achievements        TEXT DEFAULT '',
                    title               TEXT DEFAULT '',
                    login_streak        INTEGER DEFAULT 0,
                    helps_given         INTEGER DEFAULT 0,
                    joined_at           TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    promotion_cooldown  TIMESTAMP,
                    PRIMARY KEY (chat_id, user_id)
                );

                CREATE TABLE IF NOT EXISTS invites (
                    id SERIAL PRIMARY KEY,
                    chat_id TEXT NOT NULL,
                    inviter_id TEXT,
                    invitee_id TEXT,
                    rewarded INTEGER DEFAULT 1,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS messages (
                    id SERIAL PRIMARY KEY,
                    chat_id TEXT NOT NULL,
                    user_id TEXT,
                    text TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS rep_log (
                    id SERIAL PRIMARY KEY,
                    chat_id TEXT NOT NULL,
                    user_id TEXT,
                    delta INTEGER,
                    reason TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS votes (
                    id SERIAL PRIMARY KEY,
                    chat_id TEXT NOT NULL,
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
                    chat_id TEXT NOT NULL,
                    user_id TEXT,
                    action TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS daily_limits (
                    chat_id TEXT NOT NULL,
                    user_id TEXT,
                    date TEXT,
                    xp_earned INTEGER DEFAULT 0,
                    coins_earned INTEGER DEFAULT 0,
                    UNIQUE(chat_id, user_id, date)
                );

                CREATE TABLE IF NOT EXISTS device_fingerprints (
                    chat_id TEXT NOT NULL,
                    user_id TEXT,
                    fingerprint TEXT,
                    UNIQUE(chat_id, user_id, fingerprint)
                );

                CREATE TABLE IF NOT EXISTS bot_owners (
                    id SERIAL PRIMARY KEY,
                    chat_id TEXT NOT NULL UNIQUE,
                    owner_id TEXT NOT NULL,
                    assigned_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS bot_settings (
                    chat_id TEXT PRIMARY KEY,
                    profanity_filter BOOLEAN DEFAULT TRUE,
                    welcome_message BOOLEAN DEFAULT TRUE,
                    xp_system BOOLEAN DEFAULT TRUE,
                    auto_moderation BOOLEAN DEFAULT TRUE,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS quizzes (
                    id SERIAL PRIMARY KEY,
                    chat_id TEXT NOT NULL,
                    creator_id TEXT NOT NULL,
                    question TEXT,
                    options TEXT,
                    correct_answer INTEGER,
                    started_at TIMESTAMP,
                    ends_at TIMESTAMP,
                    status TEXT DEFAULT 'active',
                    winners TEXT DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS quiz_answers (
                    id SERIAL PRIMARY KEY,
                    quiz_id INTEGER,
                    user_id TEXT,
                    answer INTEGER,
                    answered_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(quiz_id, user_id)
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


def get_user(chat_id, user_id):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM users WHERE chat_id=%s AND user_id=%s", (str(chat_id), str(user_id)))
            return cur.fetchone()


def ensure_user(chat_id, user_id, username=None):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO users (chat_id, user_id, username) VALUES (%s, %s, %s) ON CONFLICT (chat_id, user_id) DO NOTHING",
                (str(chat_id), str(user_id), username)
            )


def add_balance(chat_id, user_id, amount):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE users SET balance = balance + %s WHERE chat_id=%s AND user_id=%s",
                        (amount, str(chat_id), str(user_id)))


def spend(chat_id, user_id, amount):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE users SET balance = balance - %s WHERE chat_id=%s AND user_id=%s AND balance >= %s",
                        (amount, str(chat_id), str(user_id), amount))
            return cur.rowcount > 0


def add_xp(chat_id, user_id, amount):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE users SET xp = xp + %s WHERE chat_id=%s AND user_id=%s",
                        (amount, str(chat_id), str(user_id)))


def add_reputation(chat_id, user_id, delta):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE users SET reputation = reputation + %s WHERE chat_id=%s AND user_id=%s",
                        (delta, str(chat_id), str(user_id)))


def set_role(chat_id, user_id, role):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE users SET rank=%s, rank_since=CURRENT_TIMESTAMP WHERE chat_id=%s AND user_id=%s",
                        (role, str(chat_id), str(user_id)))


def add_permission(chat_id, user_id, perm):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT permissions FROM users WHERE chat_id=%s AND user_id=%s", (str(chat_id), str(user_id)))
            row = cur.fetchone()
            perms = set((row["permissions"] or "").split(",")) - {""}
            perms.add(perm)
            cur.execute("UPDATE users SET permissions=%s WHERE chat_id=%s AND user_id=%s",
                        (",".join(perms), str(chat_id), str(user_id)))


def has_permission(chat_id, user_id, perm):
    """Проверяет, есть ли у пользователя разрешение."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT permissions FROM users WHERE chat_id=%s AND user_id=%s", (str(chat_id), str(user_id)))
            row = cur.fetchone()
            if not row:
                return False
            perms = set((row["permissions"] or "").split(",")) - {""}
            return perm in perms


def get_all_users(chat_id):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM users WHERE chat_id=%s", (str(chat_id),))
            return cur.fetchall()


def save_message(chat_id, user_id, text):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO messages (chat_id, user_id, text) VALUES (%s, %s, %s)",
                        (str(chat_id), str(user_id), text))


def get_voters_for_promotion(chat_id):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT user_id, username FROM users 
                WHERE chat_id=%s AND rank IN ('mod', 'sr_mod', 'admin', 'head_admin')
            """, (str(chat_id),))
            return cur.fetchall()


def create_promotion_vote(chat_id, candidate_id, target_rank, ends_at):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO votes (chat_id, candidate_id, target_rank, started_at, ends_at, status)
                VALUES (%s, %s, %s, %s, %s, 'active')
                RETURNING id
            """, (str(chat_id), str(candidate_id), target_rank, datetime.now(), ends_at))
            return cur.fetchone()["id"]


def get_active_promotion_vote(chat_id, candidate_id):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT * FROM votes 
                WHERE chat_id=%s AND candidate_id=%s AND status='active' AND target_rank IS NOT NULL
                ORDER BY started_at DESC LIMIT 1
            """, (str(chat_id), str(candidate_id)))
            return cur.fetchone()


def cast_promotion_vote(vote_id, voter_id, choice):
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
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT choice, COUNT(*) AS count 
                FROM vote_ballots WHERE vote_id=%s GROUP BY choice
            """, (vote_id,))
            results = {row["choice"]: row["count"] for row in cur.fetchall()}
            return results.get("yes", 0), results.get("no", 0), results.get("yes", 0) + results.get("no", 0)


def close_vote(vote_id, result):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE votes SET status='closed', result=%s WHERE id=%s", (result, vote_id))


def get_all_active_votes():
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM votes WHERE status='active'")
            return cur.fetchall()


def set_promotion_cooldown(chat_id, user_id, until):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE users SET promotion_cooldown=%s WHERE chat_id=%s AND user_id=%s",
                        (until, str(chat_id), str(user_id)))


def get_bot_owner(chat_id):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT owner_id FROM bot_owners WHERE chat_id=%s", (str(chat_id),))
            result = cur.fetchone()
            return result["owner_id"] if result else None


def set_bot_owner(chat_id, owner_id):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO bot_owners (chat_id, owner_id) 
                VALUES (%s, %s)
                ON CONFLICT (chat_id) DO UPDATE SET owner_id = %s
            """, (str(chat_id), str(owner_id), str(owner_id)))


def is_bot_owner(user_id, chat_id):
    owner_id = get_bot_owner(chat_id)
    return owner_id == str(user_id)


def get_bot_settings(chat_id):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM bot_settings WHERE chat_id=%s", (str(chat_id),))
            result = cur.fetchone()
            if result:
                return dict(result)
            cur.execute("INSERT INTO bot_settings (chat_id) VALUES (%s) RETURNING *", (str(chat_id),))
            return dict(cur.fetchone())


def update_bot_setting(chat_id, setting, value):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(f"""
                UPDATE bot_settings SET {setting} = %s, updated_at = CURRENT_TIMESTAMP WHERE chat_id = %s
            """, (value, str(chat_id)))


def get_chat_statistics(chat_id):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS count FROM users WHERE chat_id=%s", (str(chat_id),))
            total_users = cur.fetchone()["count"]

            cur.execute("""
                SELECT COUNT(DISTINCT user_id) AS count
                FROM messages WHERE chat_id=%s AND created_at > NOW() - INTERVAL '7 days'
            """, (str(chat_id),))
            active_week = cur.fetchone()["count"]

            cur.execute("""
                SELECT COUNT(*) AS count FROM messages 
                WHERE chat_id=%s AND created_at > CURRENT_DATE
            """, (str(chat_id),))
            messages_today = cur.fetchone()["count"]

            cur.execute("""
                SELECT user_id, username, xp, rank FROM users 
                WHERE chat_id=%s ORDER BY xp DESC LIMIT 5
            """, (str(chat_id),))
            top_xp = cur.fetchall()

            cur.execute("""
                SELECT user_id, username, invites_total FROM users 
                WHERE chat_id=%s AND invites_total > 0 ORDER BY invites_total DESC LIMIT 5
            """, (str(chat_id),))
            top_invites = cur.fetchall()

            return {
                "total_users": total_users,
                "active_week": active_week,
                "messages_today": messages_today,
                "top_xp": top_xp,
                "top_invites": top_invites
            }


# ⬇️ НОВОЕ: Функции для викторин

def create_quiz(chat_id, creator_id, question, options, correct_answer, ends_at):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO quizzes (chat_id, creator_id, question, options, correct_answer, started_at, ends_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                RETURNING id
            """, (str(chat_id), str(creator_id), question, options, correct_answer, datetime.now(), ends_at))
            return cur.fetchone()["id"]


def get_active_quiz(chat_id):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT * FROM quizzes 
                WHERE chat_id=%s AND status='active'
                ORDER BY started_at DESC LIMIT 1
            """, (str(chat_id),))
            return cur.fetchone()


def submit_quiz_answer(quiz_id, user_id, answer):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM quiz_answers WHERE quiz_id=%s AND user_id=%s",
                        (quiz_id, str(user_id)))
            if cur.fetchone():
                return False
            cur.execute("INSERT INTO quiz_answers (quiz_id, user_id, answer) VALUES (%s, %s, %s)",
                        (quiz_id, str(user_id), answer))
            return True


def get_quiz_winners(quiz_id, correct_answer):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT user_id FROM quiz_answers 
                WHERE quiz_id=%s AND answer=%s
                ORDER BY answered_at ASC
            """, (quiz_id, correct_answer))
            return [row["user_id"] for row in cur.fetchall()]


def close_quiz(quiz_id, winners_str):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE quizzes SET status='closed', winners=%s WHERE id=%s",
                        (winners_str, quiz_id))


def get_all_active_quizzes():
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM quizzes WHERE status='active'")
            return cur.fetchall()