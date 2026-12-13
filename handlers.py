from database import get_user, ensure_user, add_balance, spend, add_xp, set_role, add_permission, save_message
from economy import try_promote, buy_specialization
from achievements import check_achievements
from antifarm import AntiFarm
from config import RANKS, SPECIALIZATIONS, RANK_ORDER

antifarm = AntiFarm()


def cmd_start(user_id, username):
    """Приветствие с кнопками."""
    ensure_user(user_id, username)
    user = get_user(user_id)
    rank_name = RANKS[user["rank"]]["name"]

    text = f"""👋 **Привет, {username}!**

💰 Баланс: **{user['balance']}** монет
⭐ XP: **{user['xp']}**
🏅 Ранг: **{rank_name}**

Выбери действие:"""

    buttons = [
        [{"type": "callback", "text": "🛍 Магазин", "payload": "shop"}],
        [{"type": "callback", "text": "📈 Повысить ранг", "payload": "promote"}],
        [{"type": "callback", "text": "🏆 Достижения", "payload": "achievements"}],
        [{"type": "callback", "text": "📊 Мой прогресс", "payload": "progress"}]
    ]

    return {"text": text, "buttons": buttons}


def cmd_shop(user_id):
    """Магазин с кнопками и описаниями."""
    user = get_user(user_id)
    user_rank_index = RANK_ORDER.index(user["rank"])

    text = f"""🛍 **Магазин специализаций**

💰 Твой баланс: **{user['balance']}** монет

Выбери специализацию:"""

    buttons = []
    for spec_id, spec in SPECIALIZATIONS.items():
        min_rank_index = RANK_ORDER.index(spec["min_rank"])
        can_buy = user_rank_index >= min_rank_index and user["balance"] >= spec["price"]

        # Проверяем, есть ли уже эта специализация
        has_spec = spec_id in (user["specializations"] or "").split(",")

        if has_spec:
            status = "✅"
        elif can_buy:
            status = f"💎 {spec['price']}"
        else:
            status = "🔒"

        buttons.append([{"type": "callback", "text": f"{spec['icon']} {spec['name']} — {status}",
                         "payload": f"shop_info_{spec_id}"}])

    buttons.append([{"type": "callback", "text": "🔙 Назад", "payload": "back_to_start"}])

    return {"text": text, "buttons": buttons}


def cmd_buy(user_id, item):
    """Покупка специализации."""
    result = buy_specialization(user_id, item)
    return result


def cmd_promote(user_id):
    """Повышение ранга."""
    return try_promote(user_id)


def cmd_achievements(user_id):
    """Достижения с кнопкой назад."""
    user = get_user(user_id)
    unlocked = set((user["achievements"] or "").split(",")) - {""}

    text = "🏆 **Достижения**\n\n"
    from achievements import ACHIEVEMENTS
    for key, ach in ACHIEVEMENTS.items():
        status = "✅" if key in unlocked else "⬜"
        text += f"{status} {ach['icon']} **{ach['name']}** — {ach['desc']}\n"

    buttons = [[{"type": "callback", "text": "🔙 Назад", "payload": "back_to_start"}]]

    return {"text": text, "buttons": buttons}


def cmd_progress(user_id):
    """Прогресс с кнопкой назад."""
    user = get_user(user_id)
    rank_name = RANKS[user["rank"]]["name"]

    # Находим следующий ранг
    current_index = RANK_ORDER.index(user["rank"])
    if current_index < len(RANK_ORDER) - 1:
        next_rank = RANK_ORDER[current_index + 1]
        next_rank_name = RANKS[next_rank]["name"]
        next_req = RANKS[next_rank]

        text = f"""📊 **Твой прогресс**

🏅 Текущий ранг: **{rank_name}**
⭐ XP: **{user['xp']}** / {next_req['xp']}
📅 Дней в чате: {(datetime.now() - parse_datetime(user['joined_at'])).days} / {next_req['days']}
🤝 Приглашений: **{user['invites_total']}** / {next_req['invites']}
⭐ Репутация: **{user['reputation']}** / {next_req['rep']}

До ранга **{next_rank_name}** осталось немного! Продолжай в том же духе! 🚀"""
    else:
        text = f"""📊 **Твой прогресс**

🏅 Текущий ранг: **{rank_name}**
🎉 Ты достиг максимального ранга! Поздравляю! 👑"""

    buttons = [[{"type": "callback", "text": "🔙 Назад", "payload": "back_to_start"}]]

    return {"text": text, "buttons": buttons}


def on_message(user_id, text, fingerprint=None):
    """Обработка обычного сообщения."""
    ensure_user(user_id)
    save_message(user_id, text)

    if fingerprint:
        antifarm.record_fingerprint(user_id, fingerprint)

    # Начисление XP
    xp, status = antifarm.get_message_xp(user_id, text)
    if xp > 0:
        add_xp(user_id, xp)

    # Проверка достижений
    new_achs = check_achievements(user_id)

    return None


def on_invite(inviter_id, new_id, fingerprint=None):
    """Обработка приглашения."""
    ensure_user(new_id)
    add_xp(inviter_id, 50)
    return f"🎉 Добро пожаловать! Ты получил 50 XP за приглашение друга!"


def handle_callback(user_id, callback_data):
    """Обработка нажатий на кнопки."""
    if callback_data == "shop":
        return cmd_shop(user_id)
    elif callback_data == "promote":
        return cmd_promote(user_id)
    elif callback_data == "achievements":
        return cmd_achievements(user_id)
    elif callback_data == "progress":
        return cmd_progress(user_id)
    elif callback_data == "back_to_start":
        user = get_user(user_id)
        return cmd_start(user_id, user["username"])
    elif callback_data.startswith("shop_info_"):
        spec_id = callback_data.replace("shop_info_", "")
        return show_spec_info(user_id, spec_id)
    elif callback_data.startswith("buy_"):
        spec_id = callback_data.replace("buy_", "")
        return cmd_buy(user_id, spec_id)

    return "❓ Неизвестная команда"


def show_spec_info(user_id, spec_id):
    """Показывает подробную информацию о специализации."""
    if spec_id not in SPECIALIZATIONS:
        return "❌ Специализация не найдена"

    spec = SPECIALIZATIONS[spec_id]
    user = get_user(user_id)
    user_rank_index = RANK_ORDER.index(user["rank"])
    min_rank_index = RANK_ORDER.index(spec["min_rank"])

    has_spec = spec_id in (user["specializations"] or "").split(",")

    if has_spec:
        text = f"""{spec['icon']} **{spec['name']}**

{spec['description']}

✅ У тебя уже есть эта специализация!"""
        buttons = [[{"type": "callback", "text": "🔙 К магазину", "payload": "shop"}]]
    else:
        can_buy = user_rank_index >= min_rank_index and user["balance"] >= spec["price"]

        text = f"""{spec['icon']} **{spec['name']}**

{spec['description']}

💰 Цена: **{spec['price']}** монет
🏅 Требуемый ранг: **{RANKS[spec['min_rank']]['name']}**

💰 Твой баланс: **{user['balance']}** монет"""

        if can_buy:
            buttons = [
                [{"type": "callback", "text": f"✅ Купить за {spec['price']} монет", "payload": f"buy_{spec_id}"}],
                [{"type": "callback", "text": "🔙 К магазину", "payload": "shop"}]
            ]
        else:
            reason = ""
            if user_rank_index < min_rank_index:
                reason = f"\n\n❌ Нужен ранг **{RANKS[spec['min_rank']]['name']}** или выше"
            elif user["balance"] < spec["price"]:
                reason = f"\n\n❌ Недостаточно монет (нужно ещё {spec['price'] - user['balance']})"

            text += reason
            buttons = [[{"type": "callback", "text": "🔙 К магазину", "payload": "shop"}]]

    return {"text": text, "buttons": buttons}