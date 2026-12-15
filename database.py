import os
import psycopg2
from psycopg2.extras import RealDictCursor
from contextlib import contextmanager
from datetime import datetime, timedelta

DATABASE_URL = os.getenv("DATABASE_URL")
if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL не установлен!")


def parse_datetime(value):
    if value is None: return None
    if isinstance(value, datetime): return value
    try:
        return datetime.fromisoformat(str(value))
    except:
        return None


def init_db():
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    chat_id TEXT NOT NULL,
                    user_id TEXT NOT NULL,
                    username TEXT,
                    balance INTEGER DEFAULT 0,
                    rank TEXT DEFAULT 'Новичок',
                    reputation INTEGER DEFAULT 50,
                    invites_total INTEGER DEFAULT 0,
                    mute_until TIMESTAMP,
                    decor_color TEXT DEFAULT '',
                    decor_frame TEXT DEFAULT '',
                    decor_title TEXT DEFAULT '',
                    last_daily_claim DATE,
                    messages_today INTEGER DEFAULT 0,
                    last_message_at TIMESTAMP,
                    joined_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (chat_id, user_id)
                );

                CREATE TABLE IF NOT EXISTS invites (
                    id SERIAL PRIMARY KEY,
                    chat_id TEXT NOT NULL,
                    inviter_id TEXT,
                    invitee_id TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(chat_id, inviter_id, invitee_id)
                );

                CREATE TABLE IF NOT EXISTS bot_owners (
                    id SERIAL PRIMARY KEY,
                    chat_id TEXT NOT NULL UNIQUE,
                    owner_id TEXT NOT NULL,
                    assigned_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );

                -- НОВАЯ ТАБЛИЦА: Хранит ID последних сообщений для reply-мутов
                CREATE TABLE IF NOT EXISTS recent_messages (
                    id SERIAL PRIMARY KEY,
                    chat_id TEXT NOT NULL,
                    message_id TEXT NOT NULL,
                    user_id TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(chat_id, message_id)
                );

                CREATE INDEX IF NOT EXISTS idx_recent_messages_mid 
                ON recent_messages(chat_id, message_id);
            """)

            # Автоочистка сообщений старше 7 дней
            cur.execute("""
                DELETE FROM recent_messages 
                WHERE created_at < NOW() - INTERVAL '7 days'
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


def update_username(chat_id, user_id, username):
    if not username:
        return
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                UPDATE users SET username = %s 
                WHERE chat_id=%s AND user_id=%s AND (username IS NULL OR username != %s)
            """, (username, str(chat_id), str(user_id), username))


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


def add_reputation(chat_id, user_id, delta):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE users SET reputation = reputation + %s WHERE chat_id=%s AND user_id=%s",
                        (delta, str(chat_id), str(user_id)))


def set_rank(chat_id, user_id, rank_name):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE users SET rank=%s WHERE chat_id=%s AND user_id=%s",
                        (rank_name, str(chat_id), str(user_id)))


def set_mute(chat_id, user_id, hours):
    until = datetime.now() + timedelta(hours=hours)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE users SET mute_until=%s WHERE chat_id=%s AND user_id=%s",
                        (until, str(chat_id), str(user_id)))
    return until


def remove_mute(chat_id, user_id):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE users SET mute_until=NULL WHERE chat_id=%s AND user_id=%s",
                        (str(chat_id), str(user_id)))


def update_decor(chat_id, user_id, decor_type, decor_value):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(f"UPDATE users SET decor_{decor_type}=%s WHERE chat_id=%s AND user_id=%s",
                        (decor_value, str(chat_id), str(user_id)))


def record_message_and_rep(chat_id, user_id):
    """Начисляет репутацию за сообщение. Упрощённая версия без авто-мута."""
    from config import ECONOMY, ANTIFARM
    today = datetime.now().date().isoformat()
    now = datetime.now()

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM users WHERE chat_id=%s AND user_id=%s", (str(chat_id), str(user_id)))
            user = cur.fetchone()
            if not user: return "ok"

            # Проверка кулдауна
            if user["last_message_at"]:
                last_msg = parse_datetime(user["last_message_at"])
                if (now - last_msg).total_seconds() < ANTIFARM["message_rep_cd"]:
                    return "cooldown"

            # Сброс дневного счётчика
            if user.get("last_daily_claim") != today:
                cur.execute(
                    "UPDATE users SET messages_today = 0, last_daily_claim = %s WHERE chat_id=%s AND user_id=%s",
                    (today, str(chat_id), str(user_id)))
                user["messages_today"] = 0

            # Начисление репутации
            if user["messages_today"] < ANTIFARM["daily_message_rep_limit"]:
                cur.execute("""
                    UPDATE users SET 
                        reputation = reputation + %s,
                        messages_today = messages_today + 1,
                        last_message_at = %s
                    WHERE chat_id=%s AND user_id=%s
                """, (ECONOMY["message_rep"], now, str(chat_id), str(user_id)))
            else:
                cur.execute("UPDATE users SET last_message_at = %s WHERE chat_id=%s AND user_id=%s",
                            (now, str(chat_id), str(user_id)))

            return "ok"


# ⬇️ НОВЫЕ ФУНКЦИИ для reply-мутов

def save_recent_message(chat_id, message_id, user_id):
    """Сохраняет ID сообщения и его автора для возможности reply-мута."""
    if not message_id:
        return
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO recent_messages (chat_id, message_id, user_id)
                VALUES (%s, %s, %s)
                ON CONFLICT (chat_id, message_id) DO NOTHING
            """, (str(chat_id), str(message_id), str(user_id)))


def get_message_author(chat_id, message_id):
    """Возвращает user_id автора сообщения по его ID."""
    if not message_id:
        return None
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT user_id FROM recent_messages 
                WHERE chat_id=%s AND message_id=%s
            """, (str(chat_id), str(message_id)))
            result = cur.fetchone()
            return result["user_id"] if result else None


def get_all_users(chat_id):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM users WHERE chat_id=%s", (str(chat_id),))
            return cur.fetchall()


def has_perm(chat_id, user_id, perm):
    from config import RANKS
    user = get_user(chat_id, user_id)
    if not user: return False
    rank_data = next((r for r in RANKS if r["name"] == user["rank"]), RANKS[0])
    return perm in rank_data["perms"]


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