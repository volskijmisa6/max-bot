# Настройки экономики
ECONOMY = {
    "salary_newbie": 0,
    "salary_member": 0,
    "salary_activist": 5,
    "salary_jr_mod": 15,
    "salary_mod": 35,
    "salary_sr_mod": 70,
    "salary_admin": 150,
    "salary_head_admin": 300,
}

# Ранги и требования
RANKS = {
    "newbie":       {"name": "Новичок",           "days": 0,    "xp": 0,      "invites": 0,   "rep": 0,    "salary": 0,    "vote": False},
    "member":       {"name": "Участник",          "days": 3,    "xp": 50,     "invites": 0,   "rep": 0,    "salary": 0,    "vote": False},
    "activist":     {"name": "Активист",          "days": 7,    "xp": 200,    "invites": 2,   "rep": 50,   "salary": 5,    "vote": False},
    "jr_mod":       {"name": "Мл. модератор",     "days": 14,   "xp": 500,    "invites": 5,   "rep": 80,   "salary": 15,   "vote": False},
    "mod":          {"name": "Модератор",         "days": 30,   "xp": 1500,   "invites": 10,  "rep": 90,   "salary": 35,   "vote": True},
    "sr_mod":       {"name": "Ст. модератор",     "days": 60,   "xp": 4000,   "invites": 20,  "rep": 95,   "salary": 70,   "vote": True},
    "admin":        {"name": "Администратор",     "days": 90,   "xp": 10000,  "invites": 40,  "rep": 98,   "salary": 150,  "vote": True},
    "head_admin":   {"name": "Главный админ",     "days": 180,  "xp": 25000,  "invites": 80,  "rep": 100,  "salary": 300,  "vote": True},
}

RANK_ORDER = ["newbie", "member", "activist", "jr_mod", "mod", "sr_mod", "admin", "head_admin"]

RANKS_REQUIRING_VOTE = ["mod", "sr_mod", "admin", "head_admin"]

VOTE_SETTINGS = {
    "duration_hours": 24,
    "threshold": 0.67,
    "quorum": 0.5,
    "cooldown_days": 7,
    "min_voters": 2,
}

RANK_LIMITS = {
    "jr_mod":     (0.08, 2),
    "mod":        (0.05, 1),
    "sr_mod":     (0.02, 1),
    "admin":      (0.01, 1),
    "head_admin": (0.00, 1),
}

# ⬇️ ОБНОВЛЁННЫЕ специализации с реальной пользой
SPECIALIZATIONS = {
    "judge": {
        "name": "Судья",
        "price": 400,
        "min_rank": "jr_mod",
        "perm": "mute",
        "description": "Имеет право выдавать муты нарушителям. Помогает модераторам поддерживать порядок.",
        "icon": "⚖️"
    },
    "recruiter": {
        "name": "Рекрутер",
        "price": 300,
        "min_rank": "activist",
        "perm": "invite_bonus",
        "description": "Получает двойную награду (100 XP вместо 50) за каждого приглашённого друга.",
        "icon": "🤝"
    },
    "host": {
        "name": "Ведущий",
        "price": 500,
        "min_rank": "mod",
        "perm": "events",
        "description": "Может создавать викторины в чате командой /викторина. Участники отвечают кнопками, победители получают бонусный XP!",
        "icon": "🎉"
    },
    "philanthropist": {
        "name": "Благотворитель",
        "price": 700,
        "min_rank": "sr_mod",
        "perm": "transfer",
        "description": "Может передавать свои монеты другим пользователям командой /передать. Также видит скрытую статистику.",
        "icon": "💝"
    },
}

XP_REWARDS = {
    "message":      1,
    "invite":       50,
    "help_newbie":  10,
    "event_join":   30,
    "daily_login":  5,
}

REP_PENALTIES = {
    "spam":         -5,
    "insult":       -10,
    "abuse_power":  -20,
    "inactive_7d":  -2,
}

PROFANITY_SETTINGS = {
    "light":  {"rep_penalty": -3,  "message": "⚠️ Лёгкое нарушение. Избегай грубых выражений!"},
    "medium": {"rep_penalty": -7,  "message": "🚫 Среднее нарушение. Следи за языком!"},
    "heavy":  {"rep_penalty": -15, "message": "❌ Серьёзное нарушение! Мат в чате запрещён."},
}

ANTIFARM = {
    "daily_xp_cap": 200,
    "daily_coins_cap": 500,
    "message_xp_cd": 30,
    "help_cooldown": 300,
    "message_decay": 0.9,
    "min_message_xp": 0.1,
    "max_same_messages": 5,
    "alt_detection": {
        "same_device_threshold": 3,
        "mutual_like_threshold": 10,
    },
}

# ⬇️ НОВОЕ: Настройки викторин
QUIZ_SETTINGS = {
    "duration_minutes": 1,      # Длительность викторины
    "xp_reward": 20,            # XP победителю
    "coins_reward": 10,         # Монет победителю
    "max_options": 4,           # Максимум вариантов ответа
}

MAX_API_TOKEN = "YOUR_TOKEN_HERE"
MAX_WEBHOOK_URL = "https://yourdomain.com/webhook"
CHAT_ID = "-81561236299954"