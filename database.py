import os
import psycopg2
from psycopg2.extras import RealDictCursor
from contextlib import contextmanager
from datetime import datetime, timedelta
import random
import json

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
                    invites_total INTEGER DEFAULT 0,
                    mute_until TIMESTAMP,
                    last_daily_claim DATE,
                    messages_today INTEGER DEFAULT 0,
                    last_message_at TIMESTAMP,
                    streak INTEGER DEFAULT 0,
                    last_streak_date DATE,
                    work_count INTEGER DEFAULT 0,
                    last_work_at TIMESTAMP,
                    casino_plays INTEGER DEFAULT 0,
                    chests_opened INTEGER DEFAULT 0,
                    gifts_sent INTEGER DEFAULT 0,
                    boosts_count INTEGER DEFAULT 0,
                    achievements TEXT DEFAULT '',
                    daily_quests TEXT DEFAULT '',
                    daily_quests_progress TEXT DEFAULT '',
                    quests_reset_date TEXT DEFAULT '',
                    quests_claimed INTEGER DEFAULT 0,
                    boosts TEXT DEFAULT '{}',
                    lottery_wins INTEGER DEFAULT 0,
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

                CREATE TABLE IF NOT EXISTS recent_messages (
                    id SERIAL PRIMARY KEY,
                    chat_id TEXT NOT NULL,
                    message_id TEXT NOT NULL,
                    user_id TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(chat_id, message_id)
                );
                CREATE INDEX IF NOT EXISTS idx_recent_messages_mid ON recent_messages(chat_id, message_id);

                CREATE TABLE IF NOT EXISTS pets (
                    id SERIAL PRIMARY KEY,
                    chat_id TEXT NOT NULL,
                    user_id TEXT NOT NULL,
                    pet_type TEXT NOT NULL,
                    name TEXT,
                    last_fed TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(chat_id, user_id, pet_type)
                );

                CREATE TABLE IF NOT EXISTS lottery_tickets (
                    id SERIAL PRIMARY KEY,
                    chat_id TEXT NOT NULL,
                    user_id TEXT NOT NULL,
                    date TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS lottery_draws (
                    chat_id TEXT NOT NULL,
                    date TEXT NOT NULL,
                    drawn_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (chat_id, date)
                );

                CREATE TABLE IF NOT EXISTS spam_strikes (
                    chat_id TEXT NOT NULL,
                    user_id TEXT NOT NULL,
                    strikes INTEGER DEFAULT 0,
                    last_strike_at TIMESTAMP,
                    PRIMARY KEY (chat_id, user_id)
                );

                CREATE TABLE IF NOT EXISTS warns (
                    id SERIAL PRIMARY KEY,
                    chat_id TEXT NOT NULL,
                    user_id TEXT NOT NULL,
                    moderator_id TEXT,
                    reason TEXT,
                    active BOOLEAN DEFAULT TRUE,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
                CREATE INDEX IF NOT EXISTS idx_warns_chat_user ON warns(chat_id, user_id);

                CREATE TABLE IF NOT EXISTS stopwords (
                    chat_id TEXT NOT NULL,
                    word TEXT NOT NULL,
                    added_by TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (chat_id, word)
                );

                CREATE TABLE IF NOT EXISTS mod_journal (
                    id SERIAL PRIMARY KEY,
                    chat_id TEXT NOT NULL,
                    actor_id TEXT,
                    action TEXT NOT NULL,
                    target_id TEXT,
                    details TEXT,
                    amount INTEGER DEFAULT 0,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
                CREATE INDEX IF NOT EXISTS idx_mod_journal_chat ON mod_journal(chat_id, created_at DESC);
            """)

            cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS channel_bonus_date DATE")
            cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS channel_subscribed BOOLEAN DEFAULT FALSE")
            cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS channel_first_bonus BOOLEAN DEFAULT FALSE")
            # Отчёт «Пока тебя не было»: последняя активность и накопленные бонусы
            cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS last_seen_at TIMESTAMP")
            cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS channel_bonus_pending INTEGER DEFAULT 0")
            # Ежедневный бонус ранга (daily_coins): когда начислен за сегодня и сколько накоплено для отчёта
            cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS rank_bonus_date DATE")
            cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS rank_bonus_pending INTEGER DEFAULT 0")
            # Ежедневный бесплатный «Сундук дня»
            cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS daily_chest_date DATE")
            # Недельный лидерборд: сообщения за текущую неделю и дата начала недели (понедельник)
            cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS week_messages INTEGER DEFAULT 0")
            cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS week_start DATE")
            # Титул (линейка привилегий): title_creator / title_legend / title_god
            cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS title TEXT")
            cur.execute("""UPDATE users SET last_seen_at = COALESCE(last_message_at, joined_at, NOW())
                WHERE last_seen_at IS NULL""")
            cur.execute("DELETE FROM recent_messages WHERE created_at < NOW() - INTERVAL '7 days'")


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
    if not username: return
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""UPDATE users SET username = %s 
                WHERE chat_id=%s AND user_id=%s AND (username IS NULL OR username != %s)""",
                        (username, str(chat_id), str(user_id), username))


def touch_user(chat_id, user_id, username=None):
    """Один запрос вместо ensure_user + update_username + get_user (экономия трафика).
    Создаёт пользователя, если его нет, обновляет ник и возвращает строку пользователя."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO users (chat_id, user_id, username) VALUES (%s, %s, %s)
                ON CONFLICT (chat_id, user_id) DO UPDATE
                    SET username = COALESCE(NULLIF(EXCLUDED.username, ''), users.username)
                RETURNING *""",
                        (str(chat_id), str(user_id), username or None))
            return cur.fetchone()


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


def subscribe_channel(chat_id, user_id):
    """Отметить подписку на канал. Возвращает True, если подписка отмечена впервые."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""UPDATE users SET channel_subscribed = TRUE
                WHERE chat_id=%s AND user_id=%s
                  AND (channel_subscribed IS NULL OR channel_subscribed = FALSE)""",
                        (str(chat_id), str(user_id)))
            return cur.rowcount > 0


def unsubscribe_channel(chat_id, user_id):
    """Снять отметку подписки на канал (ежедневные 1000 перестанут начисляться)."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE users SET channel_subscribed = FALSE WHERE chat_id=%s AND user_id=%s",
                        (str(chat_id), str(user_id)))


def grant_daily_channel_bonus(amount=1000):
    """Автоматически начисляет ежедневный бонус всем подписанным на канал (не чаще раза в день).
    Сумма копится в channel_bonus_pending — чтобы игрок увидел отчёт «Пока тебя не было».
    Возвращает число пользователей, которым начислено."""
    today = datetime.now().date().isoformat()
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""UPDATE users SET balance = balance + %s, channel_bonus_date = %s,
                channel_bonus_pending = COALESCE(channel_bonus_pending, 0) + %s
                WHERE channel_subscribed = TRUE
                  AND (channel_bonus_date IS NULL OR channel_bonus_date::text <> %s)""",
                        (amount, today, amount, today))
            return cur.rowcount


def touch_last_seen(chat_id, user_id):
    """Запоминает время последней активности игрока (для отчёта «Пока тебя не было»)."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE users SET last_seen_at = %s WHERE chat_id=%s AND user_id=%s",
                        (datetime.now(), str(chat_id), str(user_id)))


def claim_channel_bonus_pending(chat_id, user_id):
    """Возвращает накопленный ежедневный бонус канала и обнуляет счётчик."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT channel_bonus_pending FROM users
                WHERE chat_id=%s AND user_id=%s FOR UPDATE""",
                        (str(chat_id), str(user_id)))
            row = cur.fetchone()
            pending = (row["channel_bonus_pending"] if row else 0) or 0
            if pending > 0:
                cur.execute("UPDATE users SET channel_bonus_pending = 0 WHERE chat_id=%s AND user_id=%s",
                            (str(chat_id), str(user_id)))
            return pending


def grant_daily_rank_bonus():
    """Ежедневно начисляет бонус ранга (daily_coins из RANKS) всем, кому он положен.
    Сумма копится в rank_bonus_pending — для отчёта «Пока тебя не было».
    Возвращает число пользователей, которым начислено."""
    from config import RANKS
    today = datetime.now().date().isoformat()
    total = 0
    with get_conn() as conn:
        with conn.cursor() as cur:
            for r in RANKS:
                amount = r.get("daily_coins") or 0
                if amount <= 0:
                    continue
                cur.execute("""UPDATE users SET balance = balance + %s, rank_bonus_date = %s,
                    rank_bonus_pending = COALESCE(rank_bonus_pending, 0) + %s
                    WHERE rank = %s
                      AND (rank_bonus_date IS NULL OR rank_bonus_date::text <> %s)""",
                            (amount, today, amount, r["name"], today))
                total += cur.rowcount
    return total


def claim_rank_bonus_pending(chat_id, user_id):
    """Возвращает накопленный бонус ранга и обнуляет счётчик."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT rank_bonus_pending FROM users
                WHERE chat_id=%s AND user_id=%s FOR UPDATE""",
                        (str(chat_id), str(user_id)))
            row = cur.fetchone()
            pending = (row["rank_bonus_pending"] if row else 0) or 0
            if pending > 0:
                cur.execute("UPDATE users SET rank_bonus_pending = 0 WHERE chat_id=%s AND user_id=%s",
                            (str(chat_id), str(user_id)))
            return pending


def open_daily_chest(chat_id, user_id):
    """Бесплатный «Сундук дня» (одно открытие в сутки).
    Возвращает награду в монетах или 0, если сундук сегодня уже открыт."""
    from config import DAILY_CHEST
    today = datetime.now().date().isoformat()
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""UPDATE users SET daily_chest_date = %s
                WHERE chat_id=%s AND user_id=%s
                  AND (daily_chest_date IS NULL OR daily_chest_date::text <> %s)
                RETURNING user_id""",
                        (today, str(chat_id), str(user_id), today))
            if not cur.fetchone():
                return 0
    reward = random.randint(DAILY_CHEST["min"] // 10, DAILY_CHEST["max"] // 10) * 10
    add_balance(chat_id, user_id, reward)
    return reward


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


def add_spam_strike(chat_id, user_id):
    """Увеличивает счётчик страйков за спам. Если прошло больше суток
    без нарушений — начинает счёт заново. Возвращает новый счётчик."""
    from config import ANTISPAM
    now = datetime.now()
    reset_hours = ANTISPAM.get("strike_reset_hours", 24)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT strikes, last_strike_at FROM spam_strikes WHERE chat_id=%s AND user_id=%s",
                        (str(chat_id), str(user_id)))
            row = cur.fetchone()
            if row is None:
                strikes = 1
                cur.execute("""INSERT INTO spam_strikes (chat_id, user_id, strikes, last_strike_at)
                    VALUES (%s, %s, %s, %s)""",
                            (str(chat_id), str(user_id), strikes, now))
            else:
                prev = row["strikes"] or 0
                last = parse_datetime(row["last_strike_at"])
                if last and (now - last).total_seconds() > reset_hours * 3600:
                    prev = 0
                strikes = prev + 1
                cur.execute("""UPDATE spam_strikes SET strikes=%s, last_strike_at=%s
                    WHERE chat_id=%s AND user_id=%s""",
                            (strikes, now, str(chat_id), str(user_id)))
            return strikes


def reset_spam_strikes(chat_id, user_id):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM spam_strikes WHERE chat_id=%s AND user_id=%s",
                        (str(chat_id), str(user_id)))


def update_streak(chat_id, user_id):
    from config import STREAK_BONUSES
    today = datetime.now().date().isoformat()
    yesterday = (datetime.now() - timedelta(days=1)).date().isoformat()

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT streak, last_streak_date FROM users WHERE chat_id=%s AND user_id=%s",
                        (str(chat_id), str(user_id)))
            user = cur.fetchone()
            if not user: return 0, 0

            current_streak = user["streak"] or 0
            last_date = user["last_streak_date"]

            if str(last_date) == today:
                return current_streak, 0

            if str(last_date) == yesterday:
                new_streak = current_streak + 1
            else:
                new_streak = 1

            bonus = 0
            for days, reward in STREAK_BONUSES:
                if new_streak == days:
                    bonus = reward
                    break

            cur.execute("""UPDATE users SET streak = %s, last_streak_date = %s 
                          WHERE chat_id=%s AND user_id=%s""",
                        (new_streak, today, str(chat_id), str(user_id)))

            if bonus > 0:
                cur.execute("UPDATE users SET balance = balance + %s WHERE chat_id=%s AND user_id=%s",
                            (bonus, str(chat_id), str(user_id)))

            return new_streak, bonus


def record_message(chat_id, user_id, user=None):
    """Начисляет монеты за сообщение. Экономит трафик:
    • если передана готовая строка пользователя (из touch_user) — не делает SELECT;
    • бусты читаются из строки пользователя, без дополнительных запросов;
    • один UPDATE ... RETURNING вместо SELECT+UPDATE+сброс лимита.
    Возвращает (coins, обновлённая_строка_пользователя)."""
    from config import ECONOMY, ANTIFARM, GOLDEN_HOUR
    today = datetime.now().date().isoformat()
    now = datetime.now()

    if user is None:
        user = get_user(chat_id, user_id)
    if not user:
        return 0, None

    if user["last_message_at"]:
        last_msg = parse_datetime(user["last_message_at"])
        if last_msg and (now - last_msg).total_seconds() < ANTIFARM["message_cd"]:
            return 0, user

    messages_today = user["messages_today"] or 0
    if str(user.get("last_daily_claim") or "") != today:
        messages_today = 0

    active_boosts = {}
    try:
        raw = user.get("boosts") or "{}"
        for bid, end in json.loads(raw).items():
            dt = parse_datetime(end)
            if dt and dt > now:
                active_boosts[bid] = True
    except Exception:
        pass

    if "no_limit" not in active_boosts and messages_today >= ANTIFARM["daily_message_limit"]:
        return 0, user

    coins = ECONOMY["message_coins"] * (2 if "msg_x2" in active_boosts else 1)

    # 🔥 Золотой час: x2 монеты за сообщения
    if GOLDEN_HOUR.get("start", 20) <= now.hour < GOLDEN_HOUR.get("end", 21):
        coins *= GOLDEN_HOUR.get("multiplier", 2)

    # 📅 Недельный лидерборд: счётчик сообщений за текущую неделю (с понедельника)
    monday = (now.date() - timedelta(days=now.weekday())).isoformat()
    week_messages = user.get("week_messages") or 0
    if str(user.get("week_start") or "") != monday:
        week_messages = 0

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""UPDATE users SET 
                balance = balance + %s,
                messages_today = %s,
                last_daily_claim = %s,
                last_message_at = %s,
                week_messages = %s,
                week_start = %s
                WHERE chat_id=%s AND user_id=%s
                RETURNING *""",
                        (coins, messages_today + 1, today, now, week_messages + 1, monday,
                         str(chat_id), str(user_id)))
            updated = cur.fetchone()
            return coins, updated


def save_recent_message(chat_id, message_id, user_id):
    if not message_id: return
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""INSERT INTO recent_messages (chat_id, message_id, user_id)
                VALUES (%s, %s, %s) ON CONFLICT (chat_id, message_id) DO NOTHING""",
                        (str(chat_id), str(message_id), str(user_id)))


def get_message_author(chat_id, message_id):
    if not message_id: return None
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT user_id FROM recent_messages WHERE chat_id=%s AND message_id=%s",
                        (str(chat_id), str(message_id)))
            result = cur.fetchone()
            return result["user_id"] if result else None


def get_user_message_ids(chat_id, user_id, limit=100):
    """ID последних известных боту сообщений пользователя (для удаления при кике)."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT message_id FROM recent_messages
                WHERE chat_id=%s AND user_id=%s ORDER BY id DESC LIMIT %s""",
                        (str(chat_id), str(user_id), int(limit)))
            return [row["message_id"] for row in cur.fetchall()]


def clear_user_recent_messages(chat_id, user_id):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM recent_messages WHERE chat_id=%s AND user_id=%s",
                        (str(chat_id), str(user_id)))


def has_perm(chat_id, user_id, perm):
    from config import RANKS
    if is_bot_owner(user_id, chat_id):
        return True
    user = get_user(chat_id, user_id)
    if not user: return False
    rank_data = next((r for r in RANKS if r["name"] == user["rank"]), RANKS[0])
    return perm in rank_data["perms"]


# === ПРАВА МОДЕРАЦИИ: варны, стоп-слова, журнал ===

def add_warn(chat_id, user_id, moderator_id, reason=""):
    """Добавляет предупреждение. Возвращает число активных предупреждений."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""INSERT INTO warns (chat_id, user_id, moderator_id, reason)
                VALUES (%s, %s, %s, %s)""",
                        (str(chat_id), str(user_id), str(moderator_id), reason or ""))
            cur.execute("SELECT COUNT(*) AS c FROM warns WHERE chat_id=%s AND user_id=%s AND active=TRUE",
                        (str(chat_id), str(user_id)))
            return cur.fetchone()["c"]


def get_active_warns(chat_id, user_id):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT * FROM warns WHERE chat_id=%s AND user_id=%s AND active=TRUE
                ORDER BY created_at DESC""", (str(chat_id), str(user_id)))
            return cur.fetchall()


def count_active_warns(chat_id, user_id):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS c FROM warns WHERE chat_id=%s AND user_id=%s AND active=TRUE",
                        (str(chat_id), str(user_id)))
            return cur.fetchone()["c"]


def remove_active_warn(chat_id, user_id):
    """Снимает последнее активное предупреждение. True — если что-то снято."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""UPDATE warns SET active=FALSE WHERE id = (
                SELECT id FROM warns WHERE chat_id=%s AND user_id=%s AND active=TRUE
                ORDER BY created_at DESC LIMIT 1) RETURNING id""", (str(chat_id), str(user_id)))
            return cur.fetchone() is not None


def clear_active_warns(chat_id, user_id):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""UPDATE warns SET active=FALSE
                WHERE chat_id=%s AND user_id=%s AND active=TRUE""", (str(chat_id), str(user_id)))


def add_stopword(chat_id, word, added_by=None):
    word = (word or "").strip().lower()
    if not word: return False
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""INSERT INTO stopwords (chat_id, word, added_by) VALUES (%s, %s, %s)
                ON CONFLICT (chat_id, word) DO NOTHING RETURNING word""",
                        (str(chat_id), word, str(added_by)))
            return cur.fetchone() is not None


def remove_stopword(chat_id, word):
    word = (word or "").strip().lower()
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM stopwords WHERE chat_id=%s AND word=%s RETURNING word",
                        (str(chat_id), word))
            return cur.fetchone() is not None


def get_stopwords(chat_id):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT word FROM stopwords WHERE chat_id=%s ORDER BY word", (str(chat_id),))
            return [row["word"] for row in cur.fetchall()]


def find_stopword(chat_id, text, words=None):
    """Возвращает запрещённое слово, найденное в тексте (или None).
    Слово в конце со звёздочкой («мат*») — совпадение по началу слова.
    words — заранее загруженный список (экономия запроса к БД)."""
    if not text: return None
    import re
    if words is None:
        words = get_stopwords(chat_id)
    lowered = text.lower().replace("ё", "е")
    for word in words:
        pattern = word.replace("ё", "е")
        if pattern.endswith("*"):
            if re.search(r'(?<!\w)' + re.escape(pattern[:-1]), lowered):
                return word
        else:
            if re.search(r'(?<!\w)' + re.escape(pattern) + r'(?!\w)', lowered):
                return word
    return None


def log_mod_action(chat_id, actor_id, action, target_id=None, details="", amount=0):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""INSERT INTO mod_journal (chat_id, actor_id, action, target_id, details, amount)
                VALUES (%s, %s, %s, %s, %s, %s)""",
                        (str(chat_id), str(actor_id), action,
                         str(target_id) if target_id is not None else None,
                         details or "", int(amount or 0)))


def get_mod_journal(chat_id, limit=10):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT * FROM mod_journal WHERE chat_id=%s
                ORDER BY created_at DESC, id DESC LIMIT %s""", (str(chat_id), int(limit)))
            return cur.fetchall()


def count_mod_actions_today(chat_id, actor_id):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT COUNT(*) AS c FROM mod_journal
                WHERE chat_id=%s AND actor_id=%s AND created_at >= CURRENT_DATE""",
                        (str(chat_id), str(actor_id)))
            return cur.fetchone()["c"]


def sum_mod_amount_today(chat_id, actor_id, action):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT COALESCE(SUM(amount), 0) AS total FROM mod_journal
                WHERE chat_id=%s AND actor_id=%s AND action=%s AND created_at >= CURRENT_DATE""",
                        (str(chat_id), str(actor_id), action))
            return cur.fetchone()["total"] or 0


def get_bot_owner(chat_id):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT owner_id FROM bot_owners WHERE chat_id=%s", (str(chat_id),))
            result = cur.fetchone()
            return result["owner_id"] if result else None


def set_bot_owner(chat_id, owner_id):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""INSERT INTO bot_owners (chat_id, owner_id) VALUES (%s, %s)
                ON CONFLICT (chat_id) DO UPDATE SET owner_id = %s""",
                        (str(chat_id), str(owner_id), str(owner_id)))


def is_bot_owner(user_id, chat_id):
    owner_id = get_bot_owner(chat_id)
    return owner_id == str(user_id)


# === ИСПРАВЛЕННАЯ СИСТЕМА КВЕСТОВ ===

def init_daily_quests(chat_id, user_id):
    """Инициализирует ежедневные квесты. Сбрасывает их раз в день."""
    from config import QUEST_POOL
    today = datetime.now().date().isoformat()

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT quests_reset_date, daily_quests, daily_quests_progress, quests_claimed 
                FROM users WHERE chat_id=%s AND user_id=%s""",
                        (str(chat_id), str(user_id)))
            user = cur.fetchone()

            if not user:
                return

            # Проверяем, нужно ли сбрасывать квесты
            reset_date = user.get("quests_reset_date") or ""

            # Если сегодня квесты уже инициализированы — выходим
            if str(reset_date) == today:
                return

            # Генерируем 3 новых случайных квеста
            new_quests = random.sample(QUEST_POOL, 3)
            quest_ids = ",".join([q["id"] for q in new_quests])
            progress = ",".join(["0"] * 3)

            cur.execute("""UPDATE users SET daily_quests = %s, daily_quests_progress = %s, 
                quests_reset_date = %s, quests_claimed = 0
                WHERE chat_id=%s AND user_id=%s""",
                        (quest_ids, progress, today, str(chat_id), str(user_id)))


def get_user_quests(chat_id, user_id):
    """Возвращает текущие квесты пользователя с прогрессом."""
    from config import QUEST_POOL

    # Сначала инициализируем квесты (если нужно)
    init_daily_quests(chat_id, user_id)

    # Получаем пользователя заново
    user = get_user(chat_id, user_id)
    if not user:
        return []

    quest_ids_str = user.get("daily_quests") or ""
    progress_str = user.get("daily_quests_progress") or "0,0,0"
    quests_claimed = user.get("quests_claimed") or 0

    if not quest_ids_str:
        return []

    quest_ids = quest_ids_str.split(",")
    progress = progress_str.split(",")

    quests = []
    for i, qid in enumerate(quest_ids):
        quest_data = next((q for q in QUEST_POOL if q["id"] == qid), None)
        if quest_data:
            prog = int(progress[i]) if i < len(progress) else 0
            quests.append({
                **quest_data,
                "index": i,
                "progress": prog,
                "completed": prog >= quest_data["target"] and prog > 0,
                "claimed": quests_claimed == 1
            })
    return quests


def update_quest_progress(chat_id, user_id, quest_id, amount=1):
    """Обновляет прогресс конкретного квеста."""
    from config import QUEST_POOL
    user = get_user(chat_id, user_id)
    if not user or not user.get("daily_quests"): return None

    quest_ids = (user["daily_quests"] or "").split(",")
    progress = (user["daily_quests_progress"] or "0,0,0").split(",")

    if quest_id not in quest_ids: return None

    idx = quest_ids.index(quest_id)
    quest_data = next((q for q in QUEST_POOL if q["id"] == quest_id), None)
    if not quest_data: return None

    current = int(progress[idx]) if idx < len(progress) else 0
    if current < 0: return None  # Уже заменён

    new_progress = min(current + amount, quest_data["target"])
    progress[idx] = str(new_progress)

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""UPDATE users SET daily_quests_progress = %s WHERE chat_id=%s AND user_id=%s""",
                        (",".join(progress), str(chat_id), str(user_id)))

    return new_progress == quest_data["target"] and current < quest_data["target"]


def replace_quest(chat_id, user_id, quest_idx):
    """Заменяет квест на новый случайный. Возвращает (success, message)."""
    from config import QUEST_POOL, RANKS, QUEST_REPLACE_PRICE

    user = get_user(chat_id, user_id)
    if not user: return False, "❌ Пользователь не найден"

    # Если награда уже забрана — нельзя заменять
    if user.get("quests_claimed") == 1:
        return False, "❌ Награда уже забрана, новые квесты будут завтра"

    quest_ids = (user["daily_quests"] or "").split(",")
    progress = (user["daily_quests_progress"] or "0,0,0").split(",")

    if quest_idx >= len(quest_ids):
        return False, "❌ Неверный индекс квеста"

    # Нельзя заменить уже выполненный квест
    current_progress = int(progress[quest_idx]) if quest_idx < len(progress) else 0
    current_quest_id = quest_ids[quest_idx]
    current_quest = next((q for q in QUEST_POOL if q["id"] == current_quest_id), None)
    if current_quest and current_progress >= current_quest["target"]:
        return False, "❌ Нельзя заменить выполненный квест"

    # Цена замены зависит от ранга
    rank_data = next((r for r in RANKS if r["name"] == user["rank"]), RANKS[0])
    price = QUEST_REPLACE_PRICE.get(rank_data["id"], 50)

    if user["balance"] < price:
        return False, f"❌ Недостаточно монет! Нужно **{price}** монет"

    # Выбираем новый квест, не повторяющий текущие
    available = [q for q in QUEST_POOL if q["id"] not in quest_ids]
    if not available:
        return False, "❌ Нет доступных квестов для замены"

    new_quest = random.choice(available)
    quest_ids[quest_idx] = new_quest["id"]
    progress[quest_idx] = "0"

    if not spend(chat_id, user_id, price):
        return False, "❌ Ошибка списания монет"

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""UPDATE users SET daily_quests = %s, daily_quests_progress = %s 
                WHERE chat_id=%s AND user_id=%s""",
                        (",".join(quest_ids), ",".join(progress), str(chat_id), str(user_id)))

    return True, f"✅ Квест заменён на: **{new_quest['desc']}** (💰 {price} монет)"


def claim_all_quests_reward(chat_id, user_id):
    """Забирает общую награду за все выполненные квесты."""
    from config import RANKS, QUEST_POOL

    user = get_user(chat_id, user_id)
    if not user: return False, "❌ Пользователь не найден"

    if user.get("quests_claimed") == 1:
        return False, "❌ Награда уже забрана"

    quest_ids = (user["daily_quests"] or "").split(",")
    progress = (user["daily_quests_progress"] or "0,0,0").split(",")

    total_reward = 0
    completed_count = 0

    for i, qid in enumerate(quest_ids):
        quest_data = next((q for q in QUEST_POOL if q["id"] == qid), None)
        if not quest_data: continue
        prog = int(progress[i]) if i < len(progress) else 0
        if prog >= quest_data["target"]:
            total_reward += quest_data["reward"]
            completed_count += 1

    if completed_count == 0:
        return False, "❌ Нет выполненных квестов"

    # Множитель ранга
    rank_data = next((r for r in RANKS if r["name"] == user["rank"]), RANKS[0])
    multiplier = rank_data["work_multiplier"]
    final_reward = int(total_reward * multiplier)

    add_balance(chat_id, user_id, final_reward)

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""UPDATE users SET quests_claimed = 1 WHERE chat_id=%s AND user_id=%s""",
                        (str(chat_id), str(user_id)))

    return True, {
        "total_base": total_reward,
        "multiplier": multiplier,
        "final_reward": final_reward,
        "completed_count": completed_count
    }


def get_user_pets(chat_id, user_id):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM pets WHERE chat_id=%s AND user_id=%s", (str(chat_id), str(user_id)))
            return cur.fetchall()


def buy_pet(chat_id, user_id, pet_type, pet_name):
    from config import PETS
    if pet_type not in PETS: return False, "Питомец не найден"

    pet = PETS[pet_type]
    if not spend(chat_id, user_id, pet["price"]):
        return False, "Недостаточно монет"

    with get_conn() as conn:
        with conn.cursor() as cur:
            try:
                cur.execute("""INSERT INTO pets (chat_id, user_id, pet_type, name) 
                    VALUES (%s, %s, %s, %s)""",
                            (str(chat_id), str(user_id), pet_type, pet_name or pet["name"]))
                return True, "Питомец куплен!"
            except psycopg2.IntegrityError:
                add_balance(chat_id, user_id, pet["price"])
                return False, "У тебя уже есть такой питомец"


def feed_pet(chat_id, user_id, pet_type):
    from config import PETS
    if pet_type not in PETS: return False, "Питомец не найден"

    pet = PETS[pet_type]
    if not spend(chat_id, user_id, pet["feed_cost"]):
        return False, "Недостаточно монет"

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""UPDATE pets SET last_fed = CURRENT_TIMESTAMP 
                WHERE chat_id=%s AND user_id=%s AND pet_type=%s""",
                        (str(chat_id), str(user_id), pet_type))
            if cur.rowcount == 0:
                add_balance(chat_id, user_id, pet["feed_cost"])
                return False, "У тебя нет такого питомца"
    return True, "Питомец накормлен!"


def collect_pet_income(chat_id, user_id):
    from config import PETS
    pets = get_user_pets(chat_id, user_id)
    if not pets: return 0

    total_income = 0
    now = datetime.now()

    pet_multiplier = 1.0
    try:
        if has_active_boost(chat_id, user_id, "pet_x2"):
            pet_multiplier = 2.0
    except:
        pass

    with get_conn() as conn:
        with conn.cursor() as cur:
            for pet in pets:
                pet_data = PETS.get(pet["pet_type"])
                if not pet_data: continue

                last_fed = parse_datetime(pet["last_fed"])
                if not last_fed: continue

                hours = (now - last_fed).total_seconds() / 3600
                if hours < 0: continue
                if hours > 24: hours = 24

                income = int(pet_data["income_per_hour"] * hours * pet_multiplier)
                if income > 0:
                    total_income += income
                    cur.execute("""UPDATE pets SET last_fed = CURRENT_TIMESTAMP 
                        WHERE chat_id=%s AND user_id=%s AND pet_type=%s""",
                                (str(chat_id), str(user_id), pet["pet_type"]))

    if total_income > 0:
        add_balance(chat_id, user_id, total_income)

    return total_income


# === БУСТЫ ===
def get_user_boosts(chat_id, user_id):
    user = get_user(chat_id, user_id)
    if not user or not user.get("boosts"):
        return {}

    try:
        boosts = json.loads(user["boosts"])
    except:
        return {}

    now = datetime.now()
    active_boosts = {}
    for boost_id, end_time in boosts.items():
        if parse_datetime(end_time) > now:
            active_boosts[boost_id] = end_time

    return active_boosts


def add_boost(chat_id, user_id, boost_id, duration_hours):
    boosts = get_user_boosts(chat_id, user_id)
    end_time = datetime.now() + timedelta(hours=duration_hours)
    boosts[boost_id] = end_time.isoformat()

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE users SET boosts = %s, boosts_count = boosts_count + 1 WHERE chat_id=%s AND user_id=%s",
                        (json.dumps(boosts), str(chat_id), str(user_id)))


def has_active_boost(chat_id, user_id, boost_id):
    boosts = get_user_boosts(chat_id, user_id)
    return boost_id in boosts


# === ЛОТЕРЕЯ ===
def buy_lottery_ticket(chat_id, user_id):
    from config import LOTTERY
    if not spend(chat_id, user_id, LOTTERY["ticket_price"]):
        return False, "Недостаточно монет"

    today = datetime.now().date().isoformat()
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""INSERT INTO lottery_tickets (chat_id, user_id, date)
                VALUES (%s, %s, %s)""", (str(chat_id), str(user_id), today))

    return True, "Билет куплен!"


def get_lottery_info(chat_id):
    from config import LOTTERY
    today = datetime.now().date().isoformat()

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT COUNT(*) AS count FROM lottery_tickets 
                WHERE chat_id=%s AND date=%s""", (str(chat_id), today))
            tickets_sold = cur.fetchone()['count']

            cur.execute("""SELECT COUNT(DISTINCT user_id) AS count 
                FROM lottery_tickets WHERE chat_id=%s AND date=%s""", (str(chat_id), today))
            unique_players = cur.fetchone()['count']

    bank = tickets_sold * LOTTERY["ticket_price"]

    return {
        "tickets_sold": tickets_sold,
        "unique_players": unique_players,
        "bank": bank,
        "next_draw": f"сегодня в {LOTTERY['draw_hour']}:00"
    }


def draw_lottery(chat_id):
    from config import LOTTERY
    today = datetime.now().date().isoformat()

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT DISTINCT user_id FROM lottery_tickets 
                WHERE chat_id=%s AND date=%s""", (str(chat_id), today))
            players = cur.fetchall()

            if not players:
                return None

            cur.execute("""SELECT COUNT(*) AS count FROM lottery_tickets 
                WHERE chat_id=%s AND date=%s""", (str(chat_id), today))
            tickets_sold = cur.fetchone()['count']

            bank = tickets_sold * LOTTERY["ticket_price"]

            winners = []
            remaining_players = list(players)

            if remaining_players:
                winner = random.choice(remaining_players)
                prize = int(bank * LOTTERY["winner_percent"] / 100)
                winners.append((winner['user_id'], prize))
                remaining_players = [p for p in remaining_players if p['user_id'] != winner['user_id']]

            if remaining_players:
                winner = random.choice(remaining_players)
                prize = int(bank * LOTTERY["second_place_percent"] / 100)
                winners.append((winner['user_id'], prize))
                remaining_players = [p for p in remaining_players if p['user_id'] != winner['user_id']]

            if remaining_players:
                winner = random.choice(remaining_players)
                prize = int(bank * LOTTERY["third_place_percent"] / 100)
                winners.append((winner['user_id'], prize))

            for user_id, prize in winners:
                add_balance(chat_id, user_id, prize)
                cur.execute("UPDATE users SET lottery_wins = lottery_wins + 1 WHERE chat_id=%s AND user_id=%s",
                            (str(chat_id), str(user_id)))

            return winners


def set_user_title(chat_id, user_id, title):
    """Собственный титул пользователя (пустая строка — убрать)."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE users SET title=%s WHERE chat_id=%s AND user_id=%s",
                        (title or "", str(chat_id), str(user_id)))


def get_lottery_chats_to_draw():
    """Чаты, где за сегодня есть купленные билеты, а розыгрыш ещё не проводился."""
    today = datetime.now().date().isoformat()
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT DISTINCT t.chat_id FROM lottery_tickets t
                WHERE t.date = %s AND NOT EXISTS (
                    SELECT 1 FROM lottery_draws d WHERE d.chat_id = t.chat_id AND d.date = %s)""",
                        (today, today))
            return [row["chat_id"] for row in cur.fetchall()]


def mark_lottery_drawn(chat_id):
    """Отмечает, что розыгрыш лотереи за сегодня в этом чате уже проведён."""
    today = datetime.now().date().isoformat()
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""INSERT INTO lottery_draws (chat_id, date) VALUES (%s, %s)
                ON CONFLICT (chat_id, date) DO NOTHING""", (str(chat_id), today))


# === ДОСТИЖЕНИЯ ===
def check_achievements(chat_id, user_id, user=None):
    from config import ACHIEVEMENTS
    if user is None:
        user = get_user(chat_id, user_id)
    if not user: return []

    unlocked = set((user["achievements"] or "").split(",")) - {""}
    newly = []
    pets_count = None

    for key, ach in ACHIEVEMENTS.items():
        if key in unlocked: continue
        if key in ("pet_owner", "pet_collector"):
            # один запрос на питомцев вместо двух на каждую проверку
            if pets_count is None:
                pets_count = len(get_user_pets(chat_id, user_id))
            ok = pets_count >= (1 if key == "pet_owner" else 5)
        else:
            ok = check_achievement_condition(chat_id, user_id, key, user)
        if ok:
            unlock_achievement(chat_id, user_id, key, ach)
            newly.append((key, ach))

    return newly


def check_achievement_condition(chat_id, user_id, key, user):
    if key == "first_coin": return user["balance"] >= 1
    if key == "rich_1k": return user["balance"] >= 1000
    if key == "rich_10k": return user["balance"] >= 10000
    if key == "rich_100k": return user["balance"] >= 100000
    if key == "first_invite": return user["invites_total"] >= 1
    if key == "inviter_10": return user["invites_total"] >= 10
    if key == "inviter_50": return user["invites_total"] >= 50
    if key == "streak_7": return (user["streak"] or 0) >= 7
    if key == "streak_30": return (user["streak"] or 0) >= 30
    if key == "streak_100": return (user["streak"] or 0) >= 100
    if key == "worker_10": return (user["work_count"] or 0) >= 10
    if key == "worker_100": return (user["work_count"] or 0) >= 100
    if key == "gambler_10": return (user["casino_plays"] or 0) >= 10
    if key == "gambler_100": return (user["casino_plays"] or 0) >= 100
    if key == "pet_owner": return len(get_user_pets(chat_id, user_id)) >= 1
    if key == "pet_collector": return len(get_user_pets(chat_id, user_id)) >= 5
    if key == "chest_opener": return (user["chests_opened"] or 0) >= 10
    if key == "gifter": return (user["gifts_sent"] or 0) >= 10
    if key == "boost_user": return (user["boosts_count"] or 0) >= 5
    if key == "lottery_winner": return (user["lottery_wins"] or 0) >= 1
    if key == "rank_5":
        return _rank_index(user.get("rank")) >= 4
    if key == "rank_10":
        return _rank_index(user.get("rank")) >= 9
    return False


def _rank_index(rank_name):
    """Безопасный индекс ранга: неизвестный/пустой ранг из старых чатов не роняет бота."""
    from config import RANKS
    for i, r in enumerate(RANKS):
        if r["name"] == rank_name:
            return i
    return -1


def unlock_achievement(chat_id, user_id, key, ach):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT achievements FROM users WHERE chat_id=%s AND user_id=%s",
                        (str(chat_id), str(user_id)))
            row = cur.fetchone()
            achs = set((row["achievements"] or "").split(",")) - {""}
            achs.add(key)
            cur.execute("""UPDATE users SET achievements=%s, balance=balance+%s 
                WHERE chat_id=%s AND user_id=%s""",
                        (",".join(achs), ach["reward"], str(chat_id), str(user_id)))


def get_all_users(chat_id):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM users WHERE chat_id=%s", (str(chat_id),))
            return cur.fetchall()