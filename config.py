# Настройки экономики
ECONOMY = {
    "message_coins": 1,
    "invite_coins": 500,
    "invite_royalty_per_rank": 50,
}

# Отчёт «Пока тебя не было»: пассивный доход за время отсутствия
AWAY_REPORT = {
    "min_minutes": 15,  # с какого отсутствия показывать отчёт при сообщении в чат
}

# Базовые наборы прав модерации (накапливаются по рангам 9–14)
_MOD_PERMS = ["warn", "delete_msg"]
_ADMIN_PERMS = _MOD_PERMS + ["unwarn"]
_MAIN_ADMIN_PERMS = _ADMIN_PERMS + ["clean_messages", "stopwords", "journal"]
# Бан и разбан — только с ранга «Ультра администратор» (12) и выше.
_ULTRA_PERMS = _MAIN_ADMIN_PERMS + ["ban", "pin_msg", "stats"]
_IMMORTAL_PERMS = _ULTRA_PERMS + ["title_creator",
                                  "edit_chat_title", "edit_chat_desc", "edit_chat_icon"]
_GOD_PERMS = _IMMORTAL_PERMS + ["announce", "chat_admins", "assign_roles"]

# Права модерации (ранги 9–14)
MODERATION = {
    # самые длинные муты: первое совпадение по правам ранга
    "mute_hours": [("mute_30d", 720), ("mute_7d", 168), ("mute_72h", 72),
                   ("mute_24h", 24), ("mute_6h", 6), ("mute_1h", 1)],
    "daily_limits": {9: 20, 10: 40, 11: 80, 12: 150, 13: 300},  # БОГ (14) — без лимита
    "warn_automute": 3,        # столько активных варнов → автомул
    "warn_automute_hours": 1,
    "clean_default": 50,       # /очистить без числа — последние N сообщений
    "clean_max": 100,
    "journal_default": 10,
    "journal_max": 30,
}

# 15 Ролей
RANKS = [
    {"id": 0,  "name": "Новичок",              "icon": "🌱", "min_invites": 0,   "daily_coins": 0,   "perms": [], "work_multiplier": 1.0, "unlocked_jobs": ["kurier"]},
    {"id": 1,  "name": "Ученик",               "icon": "📚", "min_invites": 1,   "daily_coins": 25,  "perms": [], "work_multiplier": 1.1, "unlocked_jobs": ["kurier"]},
    {"id": 2,  "name": "Стажер",               "icon": "🎓", "min_invites": 2,   "daily_coins": 50,  "perms": [], "work_multiplier": 1.2, "unlocked_jobs": ["kurier", "tutor"]},
    {"id": 3,  "name": "Помощник",             "icon": "🤝", "min_invites": 3,   "daily_coins": 75,  "perms": [], "work_multiplier": 1.3, "unlocked_jobs": ["kurier", "tutor"]},
    {"id": 4,  "name": "Специалист",           "icon": "💼", "min_invites": 5,   "daily_coins": 100, "perms": [], "work_multiplier": 1.5, "unlocked_jobs": ["kurier", "tutor", "programmer"]},
    {"id": 5,  "name": "Эксперт",              "icon": "🏆", "min_invites": 7,   "daily_coins": 125, "perms": [], "work_multiplier": 1.7, "unlocked_jobs": ["kurier", "tutor", "programmer"]},
    {"id": 6,  "name": "Мастер",               "icon": "⭐", "min_invites": 10,  "daily_coins": 150, "perms": [], "work_multiplier": 2.0, "unlocked_jobs": ["kurier", "tutor", "programmer", "streamer"]},
    {"id": 7,  "name": "Гуру",                 "icon": "🧙", "min_invites": 15,  "daily_coins": 175, "perms": [], "work_multiplier": 2.2, "unlocked_jobs": ["kurier", "tutor", "programmer", "streamer"]},
    {"id": 8,  "name": "Легенда",              "icon": "🌟", "min_invites": 20,  "daily_coins": 200, "perms": [], "work_multiplier": 2.5, "unlocked_jobs": ["kurier", "tutor", "programmer", "streamer"]},
    {"id": 9,  "name": "Модератор",            "icon": "👮", "min_invites": 30,  "daily_coins": 250, "perms": ["mute_1h"] + _MOD_PERMS, "work_multiplier": 3.0, "unlocked_jobs": ["kurier", "tutor", "programmer", "streamer", "business"]},
    {"id": 10, "name": "Администратор",        "icon": "🏛️", "min_invites": 45,  "daily_coins": 300, "perms": ["mute_1h", "mute_6h"] + _ADMIN_PERMS, "work_multiplier": 3.5, "unlocked_jobs": ["kurier", "tutor", "programmer", "streamer", "business"]},
    {"id": 11, "name": "Главный администратор","icon": "🏰", "min_invites": 60,  "daily_coins": 400, "perms": ["mute_1h", "mute_6h", "mute_24h"] + _MAIN_ADMIN_PERMS, "work_multiplier": 4.0, "unlocked_jobs": ["kurier", "tutor", "programmer", "streamer", "business"]},
    {"id": 12, "name": "Ультра администратор", "icon": "⚡", "min_invites": 80,  "daily_coins": 500, "perms": ["title_creator", "mute_1h", "mute_6h", "mute_24h", "mute_72h"] + _ULTRA_PERMS, "work_multiplier": 5.0, "unlocked_jobs": ["kurier", "tutor", "programmer", "streamer", "business"]},
    {"id": 13, "name": "Бессмертный",          "icon": "👻", "min_invites": 100, "daily_coins": 750, "perms": ["mute_1h", "mute_6h", "mute_24h", "mute_72h", "mute_7d"] + _IMMORTAL_PERMS, "work_multiplier": 6.0, "unlocked_jobs": ["kurier", "tutor", "programmer", "streamer", "business"]},
    {"id": 14, "name": "БОГ",                  "icon": "👑", "min_invites": 150, "daily_coins": 1000,"perms": ["mute_1h", "mute_6h", "mute_24h", "mute_72h", "mute_7d", "mute_30d"] + _GOD_PERMS, "work_multiplier": 8.0, "unlocked_jobs": ["kurier", "tutor", "programmer", "streamer", "business"]},
]

# Цена замены квеста по ID ранга
QUEST_REPLACE_PRICE = {
    0: 50, 1: 75, 2: 100, 3: 150, 4: 200,
    5: 250, 6: 300, 7: 400, 8: 500, 9: 600,
    10: 800, 11: 1000, 12: 1500, 13: 2000, 14: 3000,
}

# Магазин рангов
RANK_SHOP = {
    "rank_mod":      {"name": "👮 Ранг Модератор",             "price": 50000,  "rank_name": "Модератор"},
    "rank_admin":    {"name": "🏛️ Ранг Администратор",         "price": 125000, "rank_name": "Администратор"},
    "rank_main":     {"name": "🏰 Ранг Главный администратор", "price": 250000, "rank_name": "Главный администратор"},
}

# Профессии
JOBS = {
    "kurier":     {"name": "📦 Курьер",       "base_pay": 30,  "cooldown_hours": 1, "min_rank": 0},
    "tutor":      {"name": "📚 Репетитор",    "base_pay": 60,  "cooldown_hours": 1, "min_rank": 2},
    "programmer": {"name": "💻 Программист",  "base_pay": 100, "cooldown_hours": 1, "min_rank": 4},
    "streamer":   {"name": "🎥 Стример",      "base_pay": 150, "cooldown_hours": 1, "min_rank": 6},
    "business":   {"name": "💼 Бизнесмен",    "base_pay": 250, "cooldown_hours": 1, "min_rank": 9},
}

# Питомцы
PETS = {
    "hamster":  {"name": "🐹 Хомяк",     "price": 500,  "income_per_hour": 2,  "feed_cost": 20},
    "cat":      {"name": "🐱 Кот",       "price": 1500, "income_per_hour": 5,  "feed_cost": 50},
    "dog":      {"name": "🐶 Собака",    "price": 3000, "income_per_hour": 10, "feed_cost": 100},
    "dragon":   {"name": "🐉 Дракон",    "price": 10000,"income_per_hour": 30, "feed_cost": 300},
    "unicorn":  {"name": "🦄 Единорог",  "price": 25000,"income_per_hour": 75, "feed_cost": 750},
}

# Прокачка питомцев: уровень растёт от кормления (+XP), доход ×(1 + bonus×(уровень−1))
PET_LEVELS = {
    "max_level": 20,        # максимальный уровень
    "base_xp": 100,         # XP на 1→2 уровень
    "xp_step": 50,          # каждый следующий уровень дороже на +50 XP
    "feed_xp": 30,          # XP за одно кормление
    "income_bonus": 0.15,   # +15% дохода за каждый уровень выше 1-го
}

# Бусты (обновлённая линейка: дольше и с новым эффектом ×2 в казино)
BOOSTS = {
    "work_x2":    {"name": "💼 x2 Работа",           "price": 250, "duration_hours": 2, "effect": "work_multiplier", "value": 2.0},
    "msg_x2":     {"name": "💬 x2 Сообщения",        "price": 200, "duration_hours": 2, "effect": "message_multiplier", "value": 2.0},
    "pet_x2":     {"name": "🐾 x2 Питомцы",          "price": 350, "duration_hours": 4, "effect": "pet_multiplier", "value": 2.0},
    "no_limit":   {"name": "∞ Без лимита сообщений", "price": 300, "duration_hours": 4, "effect": "no_message_limit", "value": True},
    "casino_x2":  {"name": "🎰 x2 Казино",           "price": 300, "duration_hours": 2, "effect": "casino_multiplier", "value": 2.0},
}

# Ежедневные квесты
QUEST_POOL = [
    {"id": "msg10",   "desc": "Написать 10 сообщений",    "target": 10, "reward": 50},
    {"id": "msg50",   "desc": "Написать 50 сообщений",    "target": 50, "reward": 200},
    {"id": "invite1", "desc": "Пригласить 1 друга",       "target": 1,  "reward": 400},
    {"id": "work1",   "desc": "Сходить на работу",        "target": 1,  "reward": 100},
    {"id": "gift1",   "desc": "Сделать подарок другу",    "target": 1,  "reward": 75},
    {"id": "secret1", "desc": "Найти кодовое слово",      "target": 1,  "reward": 150},
    {"id": "casino1", "desc": "Сыграть в казино",         "target": 1,  "reward": 100},
    {"id": "feed1",   "desc": "Покормить питомца",        "target": 1,  "reward": 50},
    {"id": "boost1",  "desc": "Купить буст",              "target": 1,  "reward": 80},
]

# Бонусы за серии входов
STREAK_BONUSES = [
    (1, 10), (3, 30), (7, 100), (14, 250), (30, 600), (60, 1500), (100, 3000), (365, 10000)
]

# Казино (EV = 1.0x)
CASINO = {
    "min_bet": 10,
    "roulette_multipliers": [0, 2, 0, 3, 0, 0, 0, 0, 0, 5],
    "dice_multiplier": 6,
}

# Достижения
ACHIEVEMENTS = {
    "first_coin":    {"name": "Первая монета",       "desc": "Заработай первую монету",         "icon": "💰", "reward": 50},
    "rich_1k":       {"name": "Тысячник",            "desc": "Накопи 1000 монет",               "icon": "💎", "reward": 200},
    "rich_10k":      {"name": "Богач",               "desc": "Накопи 10000 монет",              "icon": "💎", "reward": 1000},
    "rich_100k":     {"name": "Магнат",              "desc": "Накопи 100000 монет",             "icon": "💎", "reward": 10000},
    "first_invite":  {"name": "Социальный",          "desc": "Пригласи первого друга",          "icon": "🤝", "reward": 300},
    "inviter_10":    {"name": "Рекрутер",            "desc": "Пригласи 10 друзей",              "icon": "🤝", "reward": 2000},
    "inviter_50":    {"name": "Вербовщик",           "desc": "Пригласи 50 друзей",              "icon": "🤝", "reward": 10000},
    "streak_7":      {"name": "Неделька",            "desc": "Серия входов 7 дней",             "icon": "🔥", "reward": 200},
    "streak_30":     {"name": "Месяц без пропусков", "desc": "Серия входов 30 дней",            "icon": "🔥", "reward": 1000},
    "streak_100":    {"name": "Железная воля",       "desc": "Серия входов 100 дней",           "icon": "🔥", "reward": 5000},
    "worker_10":     {"name": "Трудоголик",          "desc": "Сходи на работу 10 раз",          "icon": "💼", "reward": 300},
    "worker_100":    {"name": "Карьерист",           "desc": "Сходи на работу 100 раз",         "icon": "💼", "reward": 3000},
    "gambler_10":    {"name": "Азартный",            "desc": "Сыграй в казино 10 раз",          "icon": "🎰", "reward": 200},
    "gambler_100":   {"name": "Игрок",               "desc": "Сыграй в казино 100 раз",         "icon": "🎰", "reward": 2000},
    "pet_owner":     {"name": "Зоолов",              "desc": "Заведи первого питомца",          "icon": "🐾", "reward": 150},
    "pet_collector": {"name": "Ноев ковчег",         "desc": "Собери 5 разных питомцев",        "icon": "🐾", "reward": 5000},
    "pet_level_5":   {"name": "Питомец-любимец",     "desc": "Прокачай питомца до 5 уровня",    "icon": "🐾", "reward": 400},
    "pet_level_10":  {"name": "Легендарный питомец", "desc": "Прокачай питомца до 10 уровня",   "icon": "🐾", "reward": 1500},
    "gifter":        {"name": "Щедрая душа",         "desc": "Сделай 10 подарков",              "icon": "🎁", "reward": 500},

    "rank_5":        {"name": "Специалист",          "desc": "Достигни ранга Специалист",       "icon": "🏅", "reward": 500},
    "rank_10":       {"name": "Модератор",           "desc": "Достигни ранга Модератор",        "icon": "🏅", "reward": 2000},
    "boost_user":    {"name": "Ускоритель",          "desc": "Купи 5 бустов",                   "icon": "⚡", "reward": 300},
}

# Анти-фарм
ANTIFARM = {
    "daily_message_limit": 50,
    "message_cd": 5,
}

# === Механики удержания ===

# «Кодовое слово»: бот иногда пишет в чат слово — успевшие написать его первыми получают монеты
SECRET_WORD = {
    "enabled": True,
    "words": ["мандарин", "снежинка", "ёлка", "подарок", "хлопушка", "мишура",
              "гирлянда", "снеговик", "пряник", "салют", "сюрприз", "звезда"],
    "reward": 300,
    "max_winners": 3,          # сколько человек успевают получить награду
    "ttl_minutes": 120,        # слово живёт 2 часа
    "cooldown_minutes": 90,    # не чаще раза в 1,5 часа
    "chance": 0.10,            # шанс выпадения при плановой проверке
}

# Случайный дроп монет за активность в чате («счастливая монетка»)
LUCKY_DROP = {
    "enabled": True,
    "chance": 0.03,            # 3% на сообщение (при начислении монет за сообщение)
    "min_coins": 20,
    "max_coins": 150,
    "cooldown_minutes": 5,     # не чаще раза в 5 минут в чате
}

# «Золотой час»: x2 монеты за сообщения (часы по времени сервера)
GOLDEN_HOUR = {"start": 20, "end": 21, "multiplier": 2}

# Продвижение канала: выгоды для подписчиков
CHANNEL_PROMO = {
    "welcome_bonus": 2000,          # разово сразу за подписку (один раз за всё время)
    "daily_bonus": 1000,            # ежедневный бонус (CHANNEL_BONUS в handlers.py)
    "weekly_growth": 100,           # +100 к ежедневному бонусу за каждую полную неделю подписки
    "max_growth_weeks": 10,         # максимум +1000 (итого до 2000 в день)
    "secret_word_bonus_mult": 2,    # подписчикам — двойная награда за кодовое слово
    "weekly_draw_prize": 5000,      # еженедельный розыгрыш среди подписчиков
    "weekly_draw_weekday": 6,       # 0=пн ... 6=вс (воскресенье)
    "weekly_draw_hour": 20,         # во сколько (по серверу) в этот день проводить
}

# Железная защита от спама (antispam.py)
ANTISPAM = {
    "enabled": True,
    "flood_window_sec": 10,     # окно подсчёта флуда
    "flood_max": 6,             # больше 6 сообщений за 10 с → флуд
    "flood_kick_max": 15,       # больше 15 сообщений за 10 с → удаление из чата
    "dup_window_sec": 60,       # окно поиска повторов
    "dup_max": 3,               # 3 одинаковых сообщения за 60 с → спам
    "repeat_min_len": 10,       # минимальная длина «спам-текста» из повторов
    "repeat_dominant": 0.45,    # доля самого частого символа
    "sticker_max": 5,           # столько стикеров подряд за окно — спам стикерами (автомут)
    "sticker_window_sec": 30,   # окно подсчёта стикеров подряд
    "sticker_mute_minutes": 60, # мут за спам стикерами (сразу, без 2-го страйка)
    "link_min_rank_id": 3,      # с какого ID ранга разрешены ссылки
    "strike_reset_hours": 24,   # через сколько часов без нарушений страйки сгорают
    "strike_mutes": {2: 10, 3: 60, 4: 360},  # страйк → мут в минутах
    "kick_after_strikes": 5,    # на этом страйке — удаление из чата
    "kick_block": True,         # блокировать пользователя после удаления
    "kick_delete_limit": 100,   # сколько последних сообщений удалить при кике
    "delete_rate_sec": 0.6,     # пауза между удалениями (лимит MAX: 2 сообщения/сек)
    "user_cache_ttl_sec": 20,   # кэш строки пользователя в памяти (меньше запросов к БД)
}

# Развлечения (games.py)
GAMES = {
    "quiz_reward": 100,
    "quiz_ttl_sec": 180,
    "quiz_cooldown_sec": 180,   # пауза между викторинами в чате (анти-фарм)
    "quiz_daily_limit": 3,      # сколько наград за викторину может получить один игрок в день
    "quiz_hours": [19, 21],     # авто-викторина по расписанию (часы по времени сервера)
    "guess_reward": 150,
    "guess_ttl_min": 10,
    "guess_cooldown_sec": 300,  # пауза перед следующей игрой «Угадай число» (анти-фарм)
    "guess_daily_limit": 3,     # сколько игр в чате в день идут с наградой
    "slot_min_bet": 10,
    "slot_symbols": ["🍒", "🍋", "🍇", "🔔", "⭐", "💎"],
    "slot_payouts": {"🍒": 4, "🍋": 5, "🍇": 7, "🔔": 10, "⭐": 15, "💎": 25},
    "knb_min_bet": 10,
}

# Ненавязчивые подсказки про приглашения (hints.py)
INVITE_HINTS = {
    "interval_hours": 8,  # как часто напоминать в чате
    "night_start": 0,     # не писать с 00:00
    "night_end": 8,       # ... до 08:00
}

# Авто-рассылка /инфо (hints.py): раз в N минут, пока бот активен.
# Без фонового таймера (бот при простое может уснуть) и без ночной паузы:
# при первом входящем событии после сна/интервала /инфо уходит один раз.
# Текст тот же, что у /инфо: /инфо — ручной вызов рассылки, дублирование задумано.
PROMO = {
    "interval_minutes": 15,  # каждые 15 минут активности
}

MAX_API_TOKEN = "YOUR_TOKEN_HERE"
CHAT_ID = "-81561236299954"