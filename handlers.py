from database import (get_user, ensure_user, add_balance, spend, add_reputation,
                      set_rank, set_mute, remove_mute, update_decor,
                      record_message_and_rep, check_auto_mute, get_all_users,
                      has_perm, parse_datetime, get_conn, update_username)
from config import RANKS, DECOR_SHOP, MUTE_SETTINGS, ECONOMY
from profanity import check_profanity, get_penalty
from datetime import datetime, timedelta
import logging

logger = logging.getLogger(__name__)


def get_display_name(user):
    """Формирует красивый ник с декором. Если имени нет — показывает ID."""
    name = user.get("username")
    if not name:
        name = f"Пользователь (ID: {user.get('user_id', '?')})"
    if user.get("decor_frame"):
        name = f"『{name}』"
    if user.get("decor_title"):
        title_map = {
            "title_creator": "✨ Создатель",
            "title_legend": "🌟 Легенда",
            "title_god": "👽 Бог"
        }
        title = title_map.get(user["decor_title"], user["decor_title"])
        name += f"\n_{title}_"
    return name


def get_user_name(user):
    """Возвращает имя пользователя или fallback."""
    name = user.get("username") if user else None
    if not name:
        return f"Пользователь (ID: {user.get('user_id', '?') if user else '?'})"
    return name


def get_rank_data(rank_name):
    """Возвращает данные ранга по имени."""
    for r in RANKS:
        if r["name"] == rank_name:
            return r
    return RANKS[0]


def check_and_promote_rank(chat_id, user_id):
    """Автоматически повышает ранг, если выполнены условия."""
    user = get_user(chat_id, user_id)
    if not user:
        return None

    current_rank = get_rank_data(user["rank"])
    current_id = current_rank["id"]

    for next_rank in RANKS[current_id + 1:]:
        if (user["invites_total"] >= next_rank["min_invites"] and
                user["reputation"] >= next_rank["min_rep"]):
            set_rank(chat_id, user_id, next_rank["name"])
            return next_rank

    return None


def cmd_start(chat_id, user_id, username):
    ensure_user(chat_id, user_id, username)
    if username:
        update_username(chat_id, user_id, username)
    user = get_user(chat_id, user_id)
    rank_data = get_rank_data(user["rank"])
    display_name = get_display_name(user)

    text = f"""👋 **Привет, {display_name}!**

💰 Баланс: **{user['balance']}** монет
⭐ Репутация: **{user['reputation']}**
{rank_data['icon']} Ранг: **{user['rank']}**
🤝 Приглашений: **{user['invites_total']}**

Выбери действие:"""
    buttons = [
        [{"type": "callback", "text": "🛍 Магазин декора", "payload": "shop"}],
        [{"type": "callback", "text": "👤 Мой профиль", "payload": "profile"}],
        [{"type": "callback", "text": "📖 Помощь", "payload": "help"}]
    ]
    return {"text": text, "buttons": buttons}


def cmd_profile(chat_id, user_id):
    user = get_user(chat_id, user_id)
    if not user:
        return "❌ Пользователь не найден"

    rank_data = get_rank_data(user["rank"])
    display_name = get_display_name(user)
    next_rank = RANKS[rank_data["id"] + 1] if rank_data["id"] < len(RANKS) - 1 else None

    text = f"""👤 **Профиль пользователя**

{rank_data['icon']} **{display_name}**
🏅 Ранг: **{user['rank']}**
💰 Монеты: **{user['balance']}**
⭐ Репутация: **{user['reputation']}**
🤝 Приглашено друзей: **{user['invites_total']}**
🎁 Ежедневный бонус: **{rank_data['daily_coins']}** монет"""

    if user.get("mute_until") and parse_datetime(user["mute_until"]) > datetime.now():
        until = parse_datetime(user["mute_until"])
        text += f"\n\n🚫 **В муте до {until.strftime('%H:%M %d.%m')}**"

    if next_rank:
        invites_needed = max(0, next_rank["min_invites"] - user["invites_total"])
        rep_needed = max(0, next_rank["min_rep"] - user["reputation"])
        text += f"\n\n📈 **До следующего ранга ({next_rank['icon']} {next_rank['name']}):**"
        text += f"\n• Приглашений: {invites_needed} ещё"
        text += f"\n• Репутации: {rep_needed} ещё"
    else:
        text += "\n\n👑 Ты достиг максимального ранга!"

    return {"text": text, "buttons": [[{"type": "callback", "text": "🔙 Назад", "payload": "back_to_start"}]]}


def cmd_shop(chat_id, user_id):
    user = get_user(chat_id, user_id)
    rank_data = get_rank_data(user["rank"])
    rank_id = rank_data["id"]

    text = f"""🛍 **Магазин декора**
💰 Твой баланс: **{user['balance']}** монет
{rank_data['icon']} Твой ранг: **{user['rank']}**

Выбери предмет:"""

    buttons = []
    for item_id, item in DECOR_SHOP.items():
        owned = user.get(f"decor_{item['type']}") == item_id
        can_buy = rank_id >= item["min_rank"] and user["balance"] >= item["price"]

        if owned:
            status = "✅"
        elif rank_id < item["min_rank"]:
            req_rank = RANKS[item["min_rank"]]["name"]
            status = f"🔒 {req_rank}"
        else:
            status = f"💎 {item['price']}"

        buttons.append([{"type": "callback", "text": f"{item['name']} — {status}", "payload": f"decor_info_{item_id}"}])

    buttons.append([{"type": "callback", "text": "🔙 Назад", "payload": "back_to_start"}])
    return {"text": text, "buttons": buttons}


def cmd_decor_info(chat_id, user_id, item_id):
    if item_id not in DECOR_SHOP:
        return "❌ Предмет не найдено"

    item = DECOR_SHOP[item_id]
    user = get_user(chat_id, user_id)
    rank_data = get_rank_data(user["rank"])
    rank_id = rank_data["id"]
    owned = user.get(f"decor_{item['type']}") == item_id

    req_rank = RANKS[item["min_rank"]]

    text = f"""🎨 **{item['name']}**

💰 Цена: **{item['price']}** монет
{req_rank['icon']} Требуемый ранг: **{req_rank['name']}**

💰 Твой баланс: **{user['balance']}** монет
{rank_data['icon']} Твой ранг: **{user['rank']}**"""

    buttons = []
    if owned:
        text += "\n\n✅ У тебя уже есть этот предмет!"
        buttons.append([{"type": "callback", "text": "🔙 К магазину", "payload": "shop"}])
    elif rank_id < item["min_rank"]:
        text += f"\n\n❌ Нужен ранг **{req_rank['name']}** или выше"
        buttons.append([{"type": "callback", "text": "🔙 К магазину", "payload": "shop"}])
    elif user["balance"] < item["price"]:
        text += f"\n\n❌ Недостаточно монет (нужно ещё {item['price'] - user['balance']})"
        buttons.append([{"type": "callback", "text": "🔙 К магазину", "payload": "shop"}])
    else:
        buttons.append(
            [{"type": "callback", "text": f"✅ Купить за {item['price']} монет", "payload": f"buy_decor_{item_id}"}])
        buttons.append([{"type": "callback", "text": "🔙 К магазину", "payload": "shop"}])

    return {"text": text, "buttons": buttons}


def cmd_buy_decor(chat_id, user_id, item_id):
    if item_id not in DECOR_SHOP:
        return "❌ Предмет не найден"

    item = DECOR_SHOP[item_id]
    user = get_user(chat_id, user_id)
    rank_data = get_rank_data(user["rank"])
    rank_id = rank_data["id"]

    if user.get(f"decor_{item['type']}") == item_id:
        return "❌ У тебя уже есть этот предмет!"

    if rank_id < item["min_rank"]:
        req_rank = RANKS[item["min_rank"]]["name"]
        return f"❌ Нужен ранг **{req_rank}** или выше!"

    if user["balance"] < item["price"]:
        return f"❌ Недостаточно монет! Нужно ещё {item['price'] - user['balance']}"

    if spend(chat_id, user_id, item["price"]):
        update_decor(chat_id, user_id, item["type"], item_id)
        return f"✅ Ты купил **{item['name']}** за {item['price']} монет!"
    return "❌ Ошибка покупки"


def cmd_help(chat_id, user_id):
    user = get_user(chat_id, user_id)
    rank_data = get_rank_data(user["rank"])

    text = f"""📖 **Помощь**

👤 **Основные команды:**
• `/старт` — Главное меню
• `/профиль` — Твой профиль
• `/магазин` — Магазин декора
• `/помощь` — Это меню

💰 **Как заработать:**
• 💬 За сообщение: **+1 монета** и **+1 репутация** (лимит 20/день)
• 🤝 За приглашение друга: **+100 монет** и **+5 репутации**
• 🎁 Ежедневный бонус по рангу: **+{rank_data['daily_coins']} монет**

🛡️ **Правила:**
• За мат снимается репутация
• При репутации ниже **{MUTE_SETTINGS['auto_mute_threshold']}** — автоматический мут на **{MUTE_SETTINGS['auto_mute_duration_hours']} час**
• Мут снимается автоматически при восстановлении репутации до **{MUTE_SETTINGS['unmute_rep_threshold']}**"""

    if has_perm(chat_id, user_id, "mute_1h"):
        text += """

━━━━━━━━━━━━━━━━━━
👮 **Команды модераторов:**
• `/мут <user_id> <часы>` — Замутить (1/6/24 часа)
• `/размут <user_id>` — Снять мут"""

    from database import is_bot_owner
    if is_bot_owner(user_id, chat_id):
        text += """

━━━━━━━━━━━━━━━━━━
👑 **Команды владельца:**
• `/выдать <user_id> монеты <сумма>` — Выдать монеты
• `/выдать <user_id> репутация <сумма>` — Выдать репутацию
• `/забрать <user_id> монеты <сумма>` — Забрать монеты
• `/забрать <user_id> репутация <сумма>` — Забрать репутацию
• `/назначить <user_id> <роль>` — Назначить роль
• `/статистика` — Статистика чата
• `/кто <ник>` — Найти пользователя"""

    text += "\n\n💡 Используй `/кто <ник>` чтобы узнать ID пользователя"

    buttons = [[{"type": "callback", "text": "🔙 Назад", "payload": "back_to_start"}]]
    return {"text": text, "buttons": buttons}


def cmd_mute(chat_id, user_id, target_id, hours_str):
    if not has_perm(chat_id, user_id, "mute_1h"):
        return "❌ У тебя нет прав использовать эту команду!"

    try:
        hours = int(hours_str.replace('h', '').replace('ч', ''))
    except:
        return "❌ Формат: `/мут <user_id> <часы>`\nПример: `/мут 12345 1`"

    if hours > 1 and not has_perm(chat_id, user_id, "mute_6h"):
        return "❌ Ты можешь мутить максимум на **1 час**!"
    if hours > 6 and not has_perm(chat_id, user_id, "mute_24h"):
        return "❌ Ты можешь мутить максимум на **6 часов**!"
    if hours > 24:
        return "❌ Максимальный мут — **24 часа**!"

    target_user = get_user(chat_id, target_id)
    if not target_user:
        return "❌ Пользователь не найден в этом чате."

    until = set_mute(chat_id, target_id, hours)
    target_name = get_user_name(target_user)
    return f"🚫 **{target_name}** получил мут до **{until.strftime('%H:%M %d.%m')}** ({hours} ч.)"


def cmd_unmute(chat_id, user_id, target_id):
    if not has_perm(chat_id, user_id, "mute_1h"):
        return "❌ У тебя нет прав снимать муты!"

    remove_mute(chat_id, target_id)
    target_user = get_user(chat_id, target_id)
    if target_user:
        target_name = get_user_name(target_user)
        return f"✅ Мут с пользователя **{target_name}** снят."
    return "❌ Пользователь не найден"


def normalize_search(text):
    """Нормализует текст для поиска: ё→е, нижний регистр."""
    if not text:
        return ""
    text = text.lower()
    text = text.replace('ё', 'е').replace('й', 'и')
    return text


def cmd_who_is(chat_id, query):
    """Поиск пользователя по нику или ID."""
    query = query.strip()

    if query.isdigit():
        user = get_user(chat_id, query)
        if user:
            rank_data = get_rank_data(user['rank'])
            user_name = get_user_name(user)
            return f"""🔍 **Пользователь найден по ID!**

👤 **Имя:** {user_name}
🆔 **ID:** `{user['user_id']}`
{rank_data['icon']} **Ранг:** {user['rank']}
💰 **Монеты:** {user['balance']}
⭐ **Репутация:** {user['reputation']}
🤝 **Приглашений:** {user['invites_total']}"""
        else:
            return f"❌ Пользователь с ID **{query}** не найден в этом чате"

    query_normalized = normalize_search(query)

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT user_id, username, rank, balance, reputation, invites_total
                FROM users WHERE chat_id=%s
            """, (str(chat_id),))
            all_users = cur.fetchall()

    total_users = len(all_users)

    matches = []
    for user in all_users:
        username = user.get('username') or ''
        username_normalized = normalize_search(username)

        if query_normalized in username_normalized:
            matches.append(user)

    if not matches:
        return f"""❌ Пользователь с ником **{query}** не найден

📊 Всего пользователей в базе: **{total_users}**

💡 **Подсказки:**
• Попробуй написать часть ника
• Используй ID пользователя: `/кто 68361211`
• Если пользователь новый, он появится в базе после первого сообщения"""

    if len(matches) == 1:
        user = matches[0]
        rank_data = get_rank_data(user['rank'])
        user_name = get_user_name(user)
        return f"""🔍 **Пользователь найден!**

👤 **Имя:** {user_name}
🆔 **ID:** `{user['user_id']}`
{rank_data['icon']} **Ранг:** {user['rank']}
💰 **Монеты:** {user['balance']}
⭐ **Репутация:** {user['reputation']}
🤝 **Приглашений:** {user['invites_total']}"""
    else:
        text = f"🔍 **Найдено {len(matches)} пользователей по запросу '{query}':**\n\n"
        for i, user in enumerate(matches[:10], 1):
            rank_data = get_rank_data(user['rank'])
            user_name = get_user_name(user)
            text += f"{i}. **{user_name}** (ID: `{user['user_id']}`) — {rank_data['icon']} {user['rank']}\n"
        if len(matches) > 10:
            text += f"\n... и ещё {len(matches) - 10}"
        return text


def cmd_statistics(chat_id, requester_id):
    """Статистика чата с информацией о запросившем."""
    requester = get_user(chat_id, requester_id)
    requester_name = get_user_name(requester) if requester else "Неизвестный"

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS count FROM users WHERE chat_id=%s", (str(chat_id),))
            total_users = cur.fetchone()['count']

            cur.execute("""
                SELECT rank, COUNT(*) AS count FROM users 
                WHERE chat_id=%s GROUP BY rank ORDER BY count DESC
            """, (str(chat_id),))
            ranks_stats = cur.fetchall()

            cur.execute("""
                SELECT user_id, username, invites_total FROM users 
                WHERE chat_id=%s AND invites_total > 0
                ORDER BY invites_total DESC LIMIT 5
            """, (str(chat_id),))
            top_inviters = cur.fetchall()

            cur.execute("""
                SELECT user_id, username, balance FROM users 
                WHERE chat_id=%s AND balance > 0
                ORDER BY balance DESC LIMIT 5
            """, (str(chat_id),))
            top_balances = cur.fetchall()

    text = f"""📊 **Статистика чата**
📝 Запрос от: **{requester_name}**

👥 Всего пользователей: **{total_users}**

🏆 **Распределение по ролям:**
"""
    for row in ranks_stats:
        rank_data = get_rank_data(row['rank'])
        text += f"{rank_data['icon']} {row['rank']}: **{row['count']}**\n"

    if top_inviters:
        text += "\n🤝 **Топ-5 по приглашениям:**\n"
        for i, user in enumerate(top_inviters, 1):
            name = get_user_name(user)
            text += f"{i}. {name} (ID: `{user['user_id']}`) — **{user['invites_total']}** приглашений\n"

    if top_balances:
        text += "\n💰 **Топ-5 по монетам:**\n"
        for i, user in enumerate(top_balances, 1):
            name = get_user_name(user)
            text += f"{i}. {name} (ID: `{user['user_id']}`) — **{user['balance']}** монет\n"

    buttons = [[{"type": "callback", "text": "🔙 Назад", "payload": "back_to_start"}]]
    return {"text": text, "buttons": buttons}


def on_message(chat_id, user_id, text, username=None, message_id=None, api_send_func=None, api_delete_func=None):
    """Обработка обычного сообщения с железобетонной проверкой мута."""
    ensure_user(chat_id, user_id, username)
    if username:
        update_username(chat_id, user_id, username)

    user = get_user(chat_id, user_id)
    if not user:
        return None

    user_name = get_user_name(user)

    # ⬇️ 1. ЖЕЛЕЗОБЕТОННАЯ ПРОВЕРКА МУТА + УДАЛЕНИЕ СООБЩЕНИЯ
    if user.get("mute_until"):
        mute_time = parse_datetime(user["mute_until"])
        if mute_time and mute_time > datetime.now():
            # МГНОВЕННО УДАЛЯЕМ СООБЩЕНИЕ НАРУШИТЕЛЯ
            if api_delete_func and message_id:
                api_delete_func(chat_id, message_id)

            if api_send_func:
                api_send_func(chat_id,
                              f"🚫 **{user_name}**, вы находитесь в муте до **{mute_time.strftime('%H:%M %d.%m')}**. Ваше сообщение было удалено.")

            return None

    # ⬇️ 2. ПРОВЕРКА НА МАТ (только сильные ругательства)
    has_profanity, count = check_profanity(text)
    if has_profanity:
        base_penalty = get_penalty()["rep_penalty"]
        total_penalty = base_penalty * count

        add_reputation(chat_id, user_id, total_penalty)
        user = get_user(chat_id, user_id)
        user_name = get_user_name(user)

        is_muted = check_auto_mute(chat_id, user_id)

        if is_muted:
            warning = f"""🚫 **{user_name}** отправлен в мут на **{MUTE_SETTINGS['auto_mute_duration_hours']} часа**!

Причина: Критически низкая репутация ({user['reputation']}).
Соблюдайте правила чата! 🙏"""
        else:
            warning = f"""⚠️ **{user_name}, нарушение правил!**

Запрещённых слов: **{count}**
Штраф: **{total_penalty}** репутации
Текущая репутация: **{user['reputation']}**"""

            if 20 <= user['reputation'] < 30:
                warning += f"\n\n⚠️ **Внимание!** Твоя репутация критически низка! Ещё одно нарушения — и ты получишь мут!"

        if api_send_func:
            api_send_func(chat_id, warning)
        return None

    # ⬇️ 3. НАЧИСЛЕНИЕ XP/REP (только если не мат и не мут)
    result = record_message_and_rep(chat_id, user_id)

    if result == "unmuted" and api_send_func:
        api_send_func(chat_id, f"✅ **{user_name}**, твой мут автоматически снят! Репутация восстановлена. 🎉")

    new_rank = check_and_promote_rank(chat_id, user_id)
    if new_rank and api_send_func:
        api_send_func(chat_id, f"""🎉 **Поздравляем, {user_name}!**

Ты повышен до ранга {new_rank['icon']} **{new_rank['name']}**!
🎁 Ежедневный бонус: **+{new_rank['daily_coins']} монет**""")

    return None


def on_invite(chat_id, inviter_id, new_id, inviter_username=None, new_username=None, api_send_func=None):
    """Обработка приглашения нового участника."""
    ensure_user(chat_id, str(new_id), new_username)
    ensure_user(chat_id, str(inviter_id), inviter_username)
    if new_username:
        update_username(chat_id, str(new_id), new_username)
    if inviter_username:
        update_username(chat_id, str(inviter_id), inviter_username)

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT id FROM invites 
                WHERE chat_id=%s AND inviter_id=%s AND invitee_id=%s
            """, (str(chat_id), str(inviter_id), str(new_id)))
            if cur.fetchone():
                return None

            cur.execute("""
                INSERT INTO invites (chat_id, inviter_id, invitee_id) 
                VALUES (%s, %s, %s)
            """, (str(chat_id), str(inviter_id), str(new_id)))

            cur.execute("""
                UPDATE users SET invites_total = invites_total + 1 
                WHERE chat_id=%s AND user_id=%s
            """, (str(chat_id), str(inviter_id)))

    add_balance(chat_id, str(inviter_id), ECONOMY["invite_coins"])
    add_reputation(chat_id, str(inviter_id), ECONOMY["invite_rep"])

    inviter = get_user(chat_id, str(inviter_id))
    inviter_name = get_user_name(inviter)

    new_rank = check_and_promote_rank(chat_id, str(inviter_id))

    response_text = f"""🎉 **Добро пожаловать, новый участник!**

🤝 **{inviter_name}** получил награду:
💰 **+{ECONOMY['invite_coins']} монет**
⭐ **+{ECONOMY['invite_rep']} репутации**"""

    if new_rank and api_send_func:
        api_send_func(chat_id, f"""🎉 **Поздравляем, {inviter_name}!**

Благодаря приглашениям ты повышен до ранга {new_rank['icon']} **{new_rank['name']}**!

🎁 Ежедневный бонус: **+{new_rank['daily_coins']} монет**""")

    return response_text


def handle_callback(chat_id, user_id, callback_data):
    """Обработка нажатий на кнопки."""
    if callback_data == "shop":
        return cmd_shop(chat_id, user_id)
    if callback_data == "profile":
        return cmd_profile(chat_id, user_id)
    if callback_data == "help":
        return cmd_help(chat_id, user_id)
    if callback_data == "back_to_start":
        user = get_user(chat_id, user_id)
        return cmd_start(chat_id, user_id, user.get("username"))

    if callback_data.startswith("decor_info_"):
        item_id = callback_data.replace("decor_info_", "")
        return cmd_decor_info(chat_id, user_id, item_id)
    if callback_data.startswith("buy_decor_"):
        item_id = callback_data.replace("buy_decor_", "")
        return cmd_buy_decor(chat_id, user_id, item_id)

    return "❓ Неизвестная команда"