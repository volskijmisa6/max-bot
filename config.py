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

# ⬇️ НОВОЕ: Ранги, для которых требуется голосование модераторов
RANKS_REQUIRING_VOTE = ["mod", "sr_mod", "admin", "head_admin"]

# ⬇️ НОВОЕ: Настройки голосования
VOTE_SETTINGS = {
    "duration_hours": 24,        # Длительность голосования
    "threshold": 0.67,           # Нужно 2/3 голосов "за"
    "quorum": 0.5,               # Должно проголосовать минимум 50% модераторов
    "cooldown_days": 7,          # Кулдаун после отказа
    "min_voters": 2,             # Минимум голосующих (если модераторов меньше 4)
}

# Лимиты должностей
RANK_LIMITS = {
    "jr_mod":     (0.08, 2),
    "mod":        (0.05, 1),
    "sr_mod":     (0.02, 1),
    "admin":      (0.01, 1),
    "head_admin": (0.00, 1),
}

# Специализации с описаниями
SPECIALIZATIONS = {
    "judge": {
        "name": "Судья",
        "price": 400,
        "min_rank": "jr_mod",
        "perm": "mute",
        "description": "Имеет право выдавать муты нарушителям на срок до 24 часов. Помогает модераторам поддерживать порядок.",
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
    "eventer": {
        "name": "Ивентолог",
        "price": 500,
        "min_rank": "mod",
        "perm": "events",
        "description": "Может создавать и проводить официальные мероприятия в чате (викторины, конкурсы).",
        "icon": "🎉"
    },
    "treasurer": {
        "name": "Казначей",
        "price": 700,
        "min_rank": "sr_mod",
        "perm": "finance",
        "description": "Имеет доступ к финансовым операциям: может выдавать награды за активность.",
        "icon": "💰"
    },
}

# Награды за действия
XP_REWARDS = {
    "message":      1,
    "invite":       50,
    "help_newbie":  10,
    "event_join":   30,
    "daily_login":  5,
}

# Штрафы репутации
REP_PENALTIES = {
    "spam":         -5,
    "insult":       -10,
    "abuse_power":  -20,
    "inactive_7d":  -2,
}

# Штрафы за мат (только репутация)
PROFANITY_SETTINGS = {
    "light":  {"rep_penalty": -3,  "message": "⚠️ Лёгкое нарушение. Избегай грубых выражений!"},
    "medium": {"rep_penalty": -7,  "message": "🚫 Среднее нарушение. Следи за языком!"},
    "heavy":  {"rep_penalty": -15, "message": "❌ Серьёзное нарушение! Мат в чате запрещён."},
}

# Анти-фарм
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

# MAX API
MAX_API_TOKEN = "YOUR_TOKEN_HERE"
MAX_WEBHOOK_URL = "https://yourdomain.com/webhook"
CHAT_ID = "-81561236299954"