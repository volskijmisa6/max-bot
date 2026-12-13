from database import (get_user, ensure_user, add_balance, spend, add_xp, set_role,
                      add_permission, save_message, parse_datetime, get_conn, add_reputation,
                      cast_promotion_vote, get_vote_results, close_vote, set_promotion_cooldown,
                      get_bot_owner, set_bot_owner, is_bot_owner, get_bot_settings,
                      update_bot_setting, get_chat_statistics)
from economy import try_promote, buy_specialization
from achievements import check_achievements, ACHIEVEMENTS
from antifarm import AntiFarm
from profanity import check_profanity, get_penalty
from config import RANKS, SPECIALIZATIONS, RANK_ORDER, VOTE_SETTINGS
from datetime import datetime, timedelta
import logging

logger = logging.getLogger(__name__)
antifarm = AntiFarm()


def cmd_start(user_id, username):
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
        [{"type": "callback", "text": "📊 Мой прогресс", "payload": "progress"}],
        [{"type": "callback", "text": "📖 Помощь", "payload": "help"}]
    ]
    return {"text": text, "buttons": buttons}


def cmd_shop(user_id):
    user = get_user(user_id)
    user_rank_index = RANK_ORDER.index(user["rank"])
    text = f"""🛍 **Магазин специализаций**

💰 Твой баланс: **{user['balance']}** монет

Выбери специализацию:"""
    buttons = []
    for spec_id, spec in SPECIALIZATIONS.items():
        min_rank_index = RANK_ORDER.index(spec["min_rank"])
        can_buy = user_rank_index >= min_rank_index and user["balance"] >= spec["price"]
        has_spec = spec_id in (user["specializations"] or "").split(",")
        status = "✅" if has_spec else (f"💎 {spec['price']}" if can_buy else "🔒")
        buttons.append([{"type": "callback", "text": f"{spec['icon']} **{spec['name']}** — {status}",
                         "payload": f"shop_info_{spec_id}"}])
    buttons.append([{"type": "callback", "text": "🔙 Назад", "payload": "back_to_start"}])
    return {"text": text, "buttons": buttons}


def cmd_buy(user_id, item):
    return buy_specialization(user_id, item)


def cmd_promote(user_id):
    return try_promote(user_id)


def cmd_achievements(user_id):
    user = get_user(user_id)
    unlocked = set((user["achievements"] or "").split(",")) - {""}
    text = "🏆 **Достижения**\n\n"
    for key, ach in ACHIEVEMENTS.items():
        status = "✅" if key in unlocked else "⬜"
        text += f"{status} {ach['icon']} **{ach['name']}** — {ach['desc']}\n"
    return {"text": text, "buttons": [[{"type": "callback", "text": "🔙 Назад", "payload": "back_to_start"}]]}


def cmd_progress(user_id):
    user = get_user(user_id)
    rank_name = RANKS[user["rank"]]["name"]
    current_index = RANK_ORDER.index(user["rank"])
    if current_index < len(RANK_ORDER) - 1:
        next_rank = RANK_ORDER[current_index + 1]
        next_req = RANKS[next_rank]
        days_in_chat = (datetime.now() - parse_datetime(user["joined_at"])).days
        text = f"""📊 **Твой прогресс**

🏅 Текущий ранг: **{rank_name}**
⭐ XP: **{user['xp']}** / {next_req['xp']}
📅 Дней в чате: {days_in_chat} / {next_req['days']}
🤝 Приглашений: **{user['invites_total']}** / {next_req['invites']}
⭐ Репутация: **{user['reputation']}** / {next_req['rep']}

До ранга **{next_req['name']}** осталось немного! 🚀"""
    else:
        text = f"""📊 **Твой прогресс**

🏅 Текущий ранг: **{rank_name}**
🎉 Ты достиг максимального ранга! Поздравляю! 👑"""
    return {"text": text, "buttons": [[{"type": "callback", "text": "🔙 Назад", "payload": "back_to_start"}]]}


# ⬇️ НОВОЕ: Команда помощи с умным меню
def cmd_help(user_id, chat_id):
    """Показывает список команд. Для владельца — расширенный список."""
    is_owner = is_bot_owner(user_id, chat_id)

    text = """📖 **Список команд**

👤 **Основные команды:**
• `/старт` — Приветствие и главное меню
• `/магазин` — Магазин специализаций
• `/купить <название>` — Купить специализацию
• `/повысить` — Попытаться повысить ранг
• `/достижения` — Список достижений
• `/прогресс` — Прогресс до следующего ранга
• `/кто <ник>` — Найти пользователя по имени
• `/помощь` — Это меню

💡 **Совет:** Используй кнопки в главном меню для быстрого доступа!"""

    if is_owner:
        text += """

━━━━━━━━━━━━━━━━━━
👑 **Команды владельца:**
• `/админ_панель` — Панель управления ботом
• `/статистика` — Статистика чата
• `/выдать <user_id> <тип> <сумма>` — Выдать валюту
  Типы: `монеты`, `опыт`, `репутация`
• `/назначить_модератора <user_id> <ранг>` — Прямое повышение
• `/снять_модератора <user_id>` — Понизить модератора
• `/передать_владение <user_id>` — Передать права владельца

💡 **Пример:** `/выдать 68361211 монеты 100`
💡 Используй `/кто <ник>` чтобы узнать ID пользователя"""
    else:
        text += """

━━━━━━━━━━━━━━━━━━
💡 Хочешь стать владельцем бота? Напиши `/назначить_владельца` (если владелец ещё не назначен)"""

    buttons = [[{"type": "callback", "text": "🔙 Назад", "payload": "back_to_start"}]]
    return {"text": text, "buttons": buttons}


def on_message(user_id, text, fingerprint=None, message_id=None, api_send_func=None, api_delete_func=None,
               chat_id=None):
    ensure_user(user_id)
    save_message(user_id, text)

    if fingerprint:
        antifarm.record_fingerprint(user_id, fingerprint)

    has_profanity, severity = check_profanity(text)
    if has_profanity:
        penalty = get_penalty(severity)
        add_reputation(user_id, penalty["rep_penalty"])

        warning_text = f"""⚠️ **Нарушение правил!**

{penalty['message']}

⭐ Репутация: **{penalty['rep_penalty']}**

Будь вежливее в следующих сообщениях! 🙏"""

        if api_send_func and chat_id:
            api_send_func(chat_id, warning_text)
        return None

    xp, status = antifarm.get_message_xp(user_id, text)
    if xp > 0:
        add_xp(user_id, xp)

    new_achs = check_achievements(user_id)
    if new_achs and api_send_func and chat_id:
        for ach in new_achs:
            achievement_text = f"""🏆 **Новое достижение!**

{ach['icon']} **{ach['name']}**
_{ach['desc']}_

💰 Награда: **+{ach['reward']['coins']}** монет
⭐ XP: **+{ach['reward']['xp']}**"""
            if ach['reward'].get('title'):
                achievement_text += f"\n🎖️ Титул: **{ach['reward']['title']}**"
            api_send_func(chat_id, achievement_text)

    return None


def on_invite(inviter_id, new_id, fingerprint=None, api_send_func=None, chat_id=None):
    ensure_user(str(new_id))
    ensure_user(str(inviter_id))

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT rewarded FROM invites WHERE inviter_id=%s AND invitee_id=%s",
                        (str(inviter_id), str(new_id)))
            if cur.fetchone():
                return None
            cur.execute(
                "INSERT INTO invites (inviter_id, invitee_id, rewarded) VALUES (%s, %s, 1)",
                (str(inviter_id), str(new_id))
            )
            cur.execute(
                "UPDATE users SET invites_total = invites_total + 1 WHERE user_id = %s",
                (str(inviter_id),)
            )

    add_xp(str(inviter_id), 50)

    new_achs = check_achievements(str(inviter_id))

    response_text = "🎉 Добро пожаловать, новый участник! "

    if new_achs and api_send_func and chat_id:
        for ach in new_achs:
            achievement_text = f"""🏆 **Новое достижение!**

{ach['icon']} **{ach['name']}**
_{ach['desc']}_

💰 Награда: **+{ach['reward']['coins']}** монет
⭐ XP: **+{ach['reward']['xp']}**"""
            if ach['reward'].get('title'):
                achievement_text += f"\n🎖️ Титул: **{ach['reward']['title']}**"
            api_send_func(chat_id, achievement_text)
        response_text += "Пригласивший получил достижение и 50 XP! 🚀"
    else:
        response_text += "Пригласивший получил 50 XP!"

    return response_text


def handle_promotion_vote(user_id, vote_id, choice, api_send_func=None):
    vote_result = cast_promotion_vote(vote_id, user_id, choice)
    if not vote_result:
        return "❌ Ты уже проголосовал в этом голосовании"
    choice_name = "✅ ЗА" if choice == "yes" else "❌ ПРОТИВ"
    return f"✅ Твой голос ({choice_name}) учтён. Спасибо за участие!"


def finalize_promotion_vote(vote_id, api_send_func=None, chat_id=None):
    from database import get_voters_for_promotion

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM votes WHERE id=%s", (vote_id,))
            vote = cur.fetchone()

            if not vote or vote["status"] != "active":
                return None

            candidate_id = vote["candidate_id"]
            target_rank = vote["target_rank"]

            yes_count, no_count, total = get_vote_results(vote_id)
            voters = get_voters_for_promotion()
            total_voters = len(voters)

            if any(v["user_id"] == str(candidate_id) for v in voters):
                total_voters -= 1

            threshold = VOTE_SETTINGS["threshold"]
            quorum = VOTE_SETTINGS["quorum"]

            quorum_met = total >= total_voters * quorum if total_voters > 0 else False
            threshold_met = (yes_count / total >= threshold) if total > 0 else False

            candidate = get_user(candidate_id)
            candidate_name = candidate["username"] if candidate else "Неизвестный"
            rank_name = RANKS[target_rank]["name"]

            if quorum_met and threshold_met:
                set_role(candidate_id, target_rank)
                close_vote(vote_id, "approved")

                result_text = f"""🎉 **Голосование завершено!**

👤 Кандидат: **{candidate_name}**
🏅 Новый ранг: **{rank_name}**

📊 Результаты:
✅ За: {yes_count}
❌ Против: {no_count}
👥 Проголосовало: {total}/{total_voters}

✅ **Решение: ПОВЫШЕН!** Поздравляем! 🎊"""

                if api_send_func and chat_id:
                    api_send_func(chat_id, result_text)

                return result_text
            else:
                close_vote(vote_id, "rejected")

                cooldown_until = datetime.now() + timedelta(days=VOTE_SETTINGS["cooldown_days"])
                set_promotion_cooldown(candidate_id, cooldown_until)

                if not quorum_met:
                    reason = f"Не достигнут кворум (проголосовало {total}/{total_voters}, нужно {int(total_voters * quorum) + 1})"
                else:
                    percent = (yes_count / total * 100) if total > 0 else 0
                    reason = f"Недостаточно голосов 'За' ({percent:.0f}%, нужно {int(threshold * 100)}%)"

                result_text = f"""📋 **Голосование завершено**

👤 Кандидат: **{candidate_name}**
🏅 Запрашиваемый ранг: **{rank_name}**

📊 Результаты:
✅ За: {yes_count}
❌ Против: {no_count}
👥 Проголосовало: {total}/{total_voters}

❌ **Решение: ОТКАЗАНО**
📝 Причина: {reason}
⏳ Повторная подача через {VOTE_SETTINGS['cooldown_days']} дней"""

                if api_send_func and chat_id:
                    api_send_func(chat_id, result_text)

                return result_text


def cmd_assign_owner(user_id, chat_id):
    current_owner = get_bot_owner(chat_id)
    if current_owner:
        return f"❌ Владелец уже назначен: ID {current_owner}"
    set_bot_owner(chat_id, user_id)
    return "✅ Теперь ты владелец бота в этом чате! Используй /админ_панель для управления."


def cmd_transfer_ownership(user_id, chat_id, new_owner_id):
    if not is_bot_owner(user_id, chat_id):
        return "❌ Только текущий владелец может передать права"
    set_bot_owner(chat_id, new_owner_id)
    return f"✅ Права владельца переданы пользователю ID {new_owner_id}"


def cmd_admin_panel(user_id, chat_id):
    if not is_bot_owner(user_id, chat_id):
        return "❌ Только владелец бота может использовать эту команду"

    settings = get_bot_settings(chat_id)

    text = f"""⚙️ **Панель управления ботом**

📊 Текущие настройки:
• Фильтр мата: {'✅ Вкл' if settings['profanity_filter'] else '❌ Выкл'}
• Приветственные сообщения: {'✅ Вкл' if settings['welcome_message'] else '❌ Выкл'}
• Система XP: {'✅ Вкл' if settings['xp_system'] else '❌ Выкл'}
• Автомодерация: {'✅ Вкл' if settings['auto_moderation'] else '❌ Выкл'}

Выбери действие:"""

    buttons = [
        [{"type": "callback", "text": "📊 Статистика чата", "payload": "admin_stats"}],
        [{"type": "callback", "text": "💰 Выдать валюту", "payload": "admin_give_currency"}],
        [{"type": "callback", "text": "🔧 Фильтр мата", "payload": "admin_toggle_profanity"}],
        [{"type": "callback", "text": "💬 Приветствия", "payload": "admin_toggle_welcome"}],
        [{"type": "callback", "text": "⭐ Система XP", "payload": "admin_toggle_xp"}],
        [{"type": "callback", "text": "🛡️ Автомодерация", "payload": "admin_toggle_automod"}],
        [{"type": "callback", "text": "🔙 Назад", "payload": "back_to_start"}]
    ]

    return {"text": text, "buttons": buttons}


def cmd_statistics():
    stats = get_chat_statistics()

    text = f"""📊 **Статистика чата**

👥 Всего пользователей: **{stats['total_users']}**
🔥 Активных за неделю: **{stats['active_week']}**
💬 Сообщений сегодня: **{stats['messages_today']}**

🏆 **Топ-5 по XP:**
"""

    for i, user in enumerate(stats['top_xp'], 1):
        name = user['username'] or 'Без имени'
        rank_name = RANKS.get(user['rank'], {}).get('name', user['rank'])
        text += f"{i}. {name} (ID: `{user['user_id']}`) — {user['xp']} XP ({rank_name})\n"

    text += "\n🤝 **Топ-5 по приглашениям:**\n"

    for i, user in enumerate(stats['top_invites'], 1):
        name = user['username'] or 'Без имени'
        text += f"{i}. {name} (ID: `{user['user_id']}`) — {user['invites_total']} приглашений\n"

    text += "\n💡 **Подсказка:** Используй `/кто <ник>` чтобы найти ID пользователя"

    buttons = [[{"type": "callback", "text": "🔙 К панели", "payload": "admin_panel"}]]

    return {"text": text, "buttons": buttons}


def cmd_who_is(query):
    query_lower = query.lower().strip()

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT user_id, username, rank, balance, xp, reputation, invites_total
                FROM users 
                WHERE LOWER(username) LIKE %s 
                LIMIT 10
            """, (f"%{query_lower}%",))
            results = cur.fetchall()

    if not results:
        return f"❌ Пользователь с ником **{query}** не найден"

    if len(results) == 1:
        user = results[0]
        rank_name = RANKS.get(user['rank'], {}).get('name', user['rank'])
        text = f"""🔍 **Пользователь найден!**

👤 **Имя:** {user['username']}
🆔 **ID:** `{user['user_id']}`
🏅 **Ранг:** {rank_name}
💰 **Баланс:** {user['balance']} монет
⭐ **XP:** {user['xp']}
⭐ **Репутация:** {user['reputation']}
🤝 **Приглашений:** {user['invites_total']}"""
        return text
    else:
        text = f"🔍 **Найдено несколько пользователей по запросу '{query}':**\n\n"
        for i, user in enumerate(results, 1):
            rank_name = RANKS.get(user['rank'], {}).get('name', user['rank'])
            text += f"{i}. **{user['username']}** (ID: `{user['user_id']}`) — {rank_name}\n"
        text += "\n💡 Уточни запрос или используй ID напрямую"
        return text


def cmd_promote_direct(user_id, chat_id, target_id, new_rank):
    if not is_bot_owner(user_id, chat_id):
        return "❌ Только владелец бота может повышать без голосования"

    target_user = get_user(target_id)
    if not target_user:
        return "❌ Пользователь не найден"

    if new_rank not in RANK_ORDER:
        return f"❌ Некорректный ранг. Доступные: {', '.join(RANK_ORDER)}"

    set_role(target_id, new_rank)
    rank_name = RANKS[new_rank]["name"]
    return f"✅ Пользователь **{target_user['username']}** повышен до ранга **{rank_name}**"


def cmd_demote(user_id, chat_id, target_id):
    if not is_bot_owner(user_id, chat_id):
        return "❌ Только владелец бота может снимать модераторов"

    target_user = get_user(target_id)
    if not target_user:
        return "❌ Пользователь не найден"

    current_rank_index = RANK_ORDER.index(target_user['rank'])
    mod_index = RANK_ORDER.index('mod')

    if current_rank_index < mod_index:
        return "❌ Этот пользователь не является модератором или выше"

    set_role(target_id, 'activist')
    return f"✅ Пользователь **{target_user['username']}** понижен до ранга **Активист**"


def cmd_give_currency(user_id, chat_id, target_id, currency_type, amount):
    if not is_bot_owner(user_id, chat_id):
        return "❌ Только владелец бота может выдавать валюту"

    target_user = get_user(target_id)
    if not target_user:
        return "❌ Пользователь не найден"

    try:
        amount = int(amount)
    except ValueError:
        return "❌ Сумма должна быть числом"

    if currency_type == "монеты":
        add_balance(target_id, amount)
        return f"✅ Пользователю **{target_user['username']}** выдано **{amount}** монет"
    elif currency_type == "опыт":
        add_xp(target_id, amount)
        return f"✅ Пользователю **{target_user['username']}** выдано **{amount}** XP"
    elif currency_type == "репутация":
        add_reputation(target_id, amount)
        return f"✅ Пользователю **{target_user['username']}** выдано **{amount}** репутации"
    else:
        return "❌ Неизвестный тип валюты. Доступные: монеты, опыт, репутация"


def handle_admin_callback(user_id, chat_id, callback_data):
    if not is_bot_owner(user_id, chat_id):
        return "❌ Только владелец бота может использовать эти функции"

    settings = get_bot_settings(chat_id)

    if callback_data == "admin_stats":
        return cmd_statistics()

    elif callback_data == "admin_panel":
        return cmd_admin_panel(user_id, chat_id)

    elif callback_data == "admin_give_currency":
        text = """💰 **Выдача валюты**

Используй команду:
`/выдать <user_id> <тип> <сумма>`

Примеры:
• `/выдать 68361211 монеты 100`
• `/выдать 68361211 опыт 50`
• `/выдать 68361211 репутация 10`

Доступные типы: монеты, опыт, репутация

💡 Используй `/кто <ник>` чтобы узнать ID пользователя"""
        buttons = [[{"type": "callback", "text": "🔙 К панели", "payload": "admin_panel"}]]
        return {"text": text, "buttons": buttons}

    elif callback_data == "admin_toggle_profanity":
        new_value = not settings['profanity_filter']
        update_bot_setting(chat_id, 'profanity_filter', new_value)
        status = "✅ Включён" if new_value else "❌ Выключен"
        return f"🔧 Фильтр мата: {status}"

    elif callback_data == "admin_toggle_welcome":
        new_value = not settings['welcome_message']
        update_bot_setting(chat_id, 'welcome_message', new_value)
        status = "✅ Включены" if new_value else "❌ Выключены"
        return f"💬 Приветственные сообщения: {status}"

    elif callback_data == "admin_toggle_xp":
        new_value = not settings['xp_system']
        update_bot_setting(chat_id, 'xp_system', new_value)
        status = "✅ Включена" if new_value else "❌ Выключена"
        return f"⭐ Система XP: {status}"

    elif callback_data == "admin_toggle_automod":
        new_value = not settings['auto_moderation']
        update_bot_setting(chat_id, 'auto_moderation', new_value)
        status = "✅ Включена" if new_value else "❌ Выключена"
        return f"🛡️ Автомодерация: {status}"

    return None


def handle_callback(user_id, chat_id, callback_data):
    if callback_data == "shop": return cmd_shop(user_id)
    if callback_data == "promote": return cmd_promote(user_id)
    if callback_data == "achievements": return cmd_achievements(user_id)
    if callback_data == "progress": return cmd_progress(user_id)
    if callback_data == "help": return cmd_help(user_id, chat_id)
    if callback_data == "back_to_start":
        user = get_user(user_id)
        return cmd_start(user_id, user["username"])
    if callback_data.startswith("shop_info_"):
        return show_spec_info(user_id, callback_data.replace("shop_info_", ""))
    if callback_data.startswith("buy_"):
        return cmd_buy(user_id, callback_data.replace("buy_", ""))
    return "❓ Неизвестная команда"


def show_spec_info(user_id, spec_id):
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
            reason = f"\n\n❌ Нужен ранг **{RANKS[spec['min_rank']]['name']}** или выше" if user_rank_index < min_rank_index else f"\n\n❌ Недостаточно монет (нужно ещё {spec['price'] - user['balance']})"
            text += reason
            buttons = [[{"type": "callback", "text": "🔙 К магазину", "payload": "shop"}]]
    return {"text": text, "buttons": buttons}