from database import get_conn, get_user, parse_datetime
from datetime import datetime
from config import RANK_ORDER

ACHIEVEMENTS = {
    "first_message": {
        "name": "Первый голос",
        "desc": "Написать первое сообщение в чате",
        "icon": "💬", "tier": "green",
        "check": lambda u, s: s["messages_total"] >= 1,
        "reward": {"coins": 50, "xp": 10}
    },
    "first_invite": {
        "name": "Зовущий",
        "desc": "Пригласить первого друга",
        "icon": "🤝", "tier": "green",
        "check": lambda u, s: s["invites_total"] >= 1,
        "reward": {"coins": 50, "xp": 10}
    },
    "week_in_chat": {
        "name": "Не здесь впервые",
        "desc": "Провести в чате 7 дней",
        "icon": "📅", "tier": "green",
        "check": lambda u, s: s["days_in_chat"] >= 7,
        "reward": {"coins": 50, "xp": 10}
    },
    "social_butterfly": {
        "name": "Социальная бабочка",
        "desc": "Пригласить 10 человек",
        "icon": "🦋", "tier": "blue",
        "check": lambda u, s: s["invites_total"] >= 10,
        "reward": {"coins": 150, "xp": 30}
    },
    "mentor": {
        "name": "Наставник",
        "desc": "5 ваших приглашённых стали активистами",
        "icon": "🎓", "tier": "blue",
        "check": lambda u, s: s["mentees_activated"] >= 5,
        "reward": {"coins": 150, "xp": 30}
    },
    "marathoner": {
        "name": "Марафонец",
        "desc": "Заходить 30 дней подряд",
        "icon": "🔥", "tier": "purple",
        "check": lambda u, s: s["login_streak"] >= 30,
        "reward": {"coins": 400, "xp": 80, "title": "Неутомимый"}
    },
    "voice_of_chat": {
        "name": "Голос чата",
        "desc": "Написать 1000 сообщений",
        "icon": "📢", "tier": "purple",
        "check": lambda u, s: s["messages_total"] >= 1000,
        "reward": {"coins": 400, "xp": 80, "title": "Красноречивый"}
    },
    "legend": {
        "name": "Легенда чата",
        "desc": "Достичь ранга «Администратор»",
        "icon": "👑", "tier": "gold",
        "check": lambda u, s: s["rank_index"] >= 6,
        "reward": {"coins": 1000, "xp": 200, "title": "Легенда"}
    },
    "night_owl": {
        "name": "Ночной страж",
        "desc": "???",
        "icon": "🦉", "tier": "red", "secret": True,
        "check": lambda u, s: s["night_messages"] >= 100,
        "reward": {"coins": 300, "xp": 100, "title": "Ночной"}
    },
}


def get_user_stats(user_id):
    """Собирает статистику пользователя."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT
                    COUNT(*) AS messages_total,
                    SUM(CASE WHEN EXTRACT(HOUR FROM created_at) BETWEEN 2 AND 4 THEN 1 ELSE 0 END) AS night_msgs
                FROM messages WHERE user_id = %s
            """, (str(user_id),))
            row = cur.fetchone()

            cur.execute("SELECT * FROM users WHERE user_id=%s", (str(user_id),))
            user = cur.fetchone()

            cur.execute("SELECT COUNT(*) FROM invites WHERE inviter_id=%s", (str(user_id),))
            invites = cur.fetchone()[0]

            cur.execute("""
                SELECT COUNT(*) FROM invites i
                JOIN users u ON u.user_id = i.invitee_id
                WHERE i.inviter_id=%s AND u.rank IN ('activist','jr_mod','mod','sr_mod','admin','head_admin')
            """, (str(user_id),))
            mentees = cur.fetchone()[0]

            return {
                "messages_total": row["messages_total"] or 0,
                "invites_total": invites,
                "mentees_activated": mentees,
                "days_in_chat": (datetime.now() - parse_datetime(user["joined_at"])).days,
                "login_streak": user["login_streak"],
                "night_messages": row["night_msgs"] or 0,
                "rank_index": RANK_ORDER.index(user["rank"]),
            }


def check_achievements(user_id):
    """Проверяет все достижения и выдаёт новые."""
    user = get_user(user_id)
    stats = get_user_stats(user_id)
    unlocked = set((user["achievements"] or "").split(",")) - {""}
    newly = []
    for key, ach in ACHIEVEMENTS.items():
        if key in unlocked:
            continue
        try:
            if ach["check"](user, stats):
                unlock_achievement(user_id, key, ach)
                newly.append(ach)
        except Exception:
            pass
    return newly


def unlock_achievement(user_id, key, ach):
    """Выдаёт достижение и награду."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT achievements FROM users WHERE user_id=%s", (str(user_id),))
            row = cur.fetchone()
            achs = set((row["achievements"] or "").split(",")) - {""}
            achs.add(key)
            cur.execute("""
                UPDATE users
                SET achievements=%s, balance=balance+%s, xp=xp+%s, title=%s
                WHERE user_id=%s
            """, (",".join(achs), ach["reward"]["coins"], ach["reward"]["xp"],
                  ach["reward"].get("title", ""), str(user_id)))