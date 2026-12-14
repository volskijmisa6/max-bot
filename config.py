# Настройки экономики
ECONOMY = {
    "message_xp": 0,          # XP убрали, осталась только репутация
    "message_rep": 1,         # +1 репутация за сообщение
    "message_rep_limit": 20,  # Лимит репутации за сообщения в день
    "invite_coins": 100,      # +100 монет за приглашение
    "invite_rep": 5,          # +5 репутации за приглашение
}

# 15 Ролей с привилегиями
RANKS = [
    {"id": 0,  "name": "Новичок",       "icon": "🌱", "min_invites": 0,   "min_rep": 0,   "daily_coins": 0,   "perms": []},
    {"id": 1,  "name": "Ученик",        "icon": "📚", "min_invites": 1,   "min_rep": 10,  "daily_coins": 25,  "perms": ["color_gray"]},
    {"id": 2,  "name": "Школьник",      "icon": "🎒", "min_invites": 2,   "min_rep": 20,  "daily_coins": 50,  "perms": ["color_gray", "frame_basic"]},
    {"id": 3,  "name": "Отличник",      "icon": "📝", "min_invites": 3,   "min_rep": 35,  "daily_coins": 75,  "perms": ["color_blue", "play_games"]},
    {"id": 4,  "name": "Староста",      "icon": "🏫", "min_invites": 5,   "min_rep": 50,  "daily_coins": 100, "perms": ["color_green", "create_poll"]},
    {"id": 5,  "name": "Выпускник",     "icon": "🎓", "min_invites": 7,   "min_rep": 70,  "daily_coins": 125, "perms": ["color_green", "custom_status", "play_games"]},
    {"id": 6,  "name": "Активист",      "icon": "🎪", "min_invites": 10,  "min_rep": 90,  "daily_coins": 150, "perms": ["color_purple", "create_event"]},
    {"id": 7,  "name": "Голос чата",    "icon": "🎤", "min_invites": 15,  "min_rep": 110, "daily_coins": 175, "perms": ["color_purple", "frame_star", "priority_bot"]},
    {"id": 8,  "name": "Защитник",      "icon": "🛡️", "min_invites": 20,  "min_rep": 130, "daily_coins": 200, "perms": ["color_purple", "frame_star", "report_user"]},
    {"id": 9,  "name": "Модератор",     "icon": "👮", "min_invites": 30,  "min_rep": 150, "daily_coins": 250, "perms": ["color_purple", "frame_star", "mute_1h", "view_stats"]},
    {"id": 10, "name": "Судья",         "icon": "⚖️", "min_invites": 45,  "min_rep": 170, "daily_coins": 300, "perms": ["color_gold", "frame_fire", "mute_6h", "view_logs"]},
    {"id": 11, "name": "Администратор", "icon": "🏛️", "min_invites": 60,  "min_rep": 190, "daily_coins": 400, "perms": ["color_rainbow", "frame_fire", "mute_24h", "ban_user"]},
    {"id": 12, "name": "Владелец",      "icon": "👑", "min_invites": 80,  "min_rep": 220, "daily_coins": 500, "perms": ["color_rainbow", "title_creator", "give_coins", "full_control"]},
    {"id": 13, "name": "Легенда",       "icon": "🌟", "min_invites": 100, "min_rep": 250, "daily_coins": 750, "perms": ["color_rainbow", "frame_gold", "title_legend", "secret_commands"]},
    {"id": 14, "name": "Бог чата",      "icon": "👽", "min_invites": 150, "min_rep": 300, "daily_coins": 1000,"perms": ["color_rainbow", "frame_gold", "title_god", "assign_roles", "absolute_power"]}
]

# Магазин декора
DECOR_SHOP = {
    "color_blue":     {"name": "Синий ник",       "price": 100,  "min_rank": 3,  "type": "color"},
    "color_green":    {"name": "Зелёный ник",     "price": 200,  "min_rank": 4,  "type": "color"},
    "color_gold":     {"name": "Золотой ник",     "price": 500,  "min_rank": 10, "type": "color"},
    "color_rainbow":  {"name": "Радужный ник",    "price": 1500, "min_rank": 11, "type": "color"},
    "frame_star":     {"name": "Рамка 'Звезда'",  "price": 300,  "min_rank": 7,  "type": "frame"},
    "frame_fire":     {"name": "Рамка 'Огонь'",   "price": 600,  "min_rank": 10, "type": "frame"},
    "frame_gold":     {"name": "Золотая рамка",   "price": 1200, "min_rank": 13, "type": "frame"},
    "title_legend":   {"name": "Титул 'Легенда'", "price": 1000, "min_rank": 13, "type": "title"},
    "title_god":      {"name": "Титул 'Бог'",     "price": 3000, "min_rank": 14, "type": "title"},
}

# Настройки мутов и репутации
MUTE_SETTINGS = {
    "auto_mute_threshold": 20,      # Репутация ниже этой = авто-мут
    "auto_mute_duration_hours": 1,  # Длительность авто-мута (1 час)
    "unmute_rep_threshold": 25,     # Репутация для автоснятия мута
    "rep_recovery_amount": 1,       # Сколько репутации восстанавливается
    "rep_recovery_interval_mins": 30, # Интервал восстановления (30 минут)
    "profanity_light_penalty": -5,
    "profanity_heavy_penalty": -15,
}

# Анти-фарм
ANTIFARM = {
    "daily_message_rep_limit": 20,
    "message_rep_cd": 30, # Секунд между начислением репутации за сообщения
}

MAX_API_TOKEN = "YOUR_TOKEN_HERE"
CHAT_ID = "-81561236299954"