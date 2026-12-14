from database import (get_user, ensure_user, add_balance, spend, add_xp, set_role,
                      add_permission, save_message, parse_datetime, get_conn, add_reputation,
                      cast_promotion_vote, get_vote_results, close_vote, set_promotion_cooldown,
                      get_bot_owner, set_bot_owner, is_bot_owner, get_bot_settings,
                      update_bot_setting, get_chat_statistics, get_voters_for_promotion,
                      create_promotion_vote, get_active_promotion_vote, has_permission,
                      create_quiz, get_active_quiz, submit_quiz_answer, get_quiz_winners,
                      close_quiz)
from economy import try_promote, buy_specialization
from achievements import check_achievements, ACHIEVEMENTS
from antifarm import AntiFarm
from profanity import check_profanity, get_penalty
from config import RANKS, SPECIALIZATIONS, RANK_ORDER, VOTE_SETTINGS, QUIZ_SETTINGS
from datetime import datetime, timedelta
import logging
import json

logger = logging.getLogger(__name__)
antifarm = AntiFarm()


def cmd_start(chat_id, user_id, username):
    ensure_user(chat_id, user_id, username)
    user = get_user(chat_id, user_id)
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


def cmd_shop(chat_id, user_id):
    user = get_user(chat_id, user_id)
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


def cmd_buy(chat_id, user_id, item):
    return buy_specialization(chat_id, user_id, item)


def cmd_promote(chat_id, user_id):
    return try_promote(chat_id, user_id)


def cmd_achievements(chat_id, user_id):
    user = get_user(chat_id, user_id)
    unlocked = set((user["achievements"] or "").split(",")) - {""}
    text = "🏆 **Достижения**\n\n"
    for key, ach in ACHIEVEMENTS.items():
        status = "✅" if key in unlocked else "⬜"
        text += f"{status} {ach['icon']} **{ach['name']}** — {ach['desc']}\n"
    return {"text": text, "buttons": [[{"type": "callback", "text": "🔙 Назад", "payload": "back_to_start"}]]}


def cmd_progress(chat_id, user_id):
    user = get_user(chat_id, user_id)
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


def cmd_help(chat_id, user_id):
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

💡 **Специальные команды (по специализациям):**
• `/викторина <вопрос> | <вариант1> | <вариант2> | ... | <номер правильного>` — Создать викторину (нужен Ведущий)
• `/передать <user_id> <сумма>` — Передать монеты (нужен Благотворитель)"""

    if is_owner:
        text += """

━━━━━━━━━━━━━━━━━━
👑 **Команды владельца:**
• `/админ_панель` — Панель управления ботом
• `/статистика` — Статистика чата
• `/выдать <user_id> <тип> <сумма>` — Выдать валюту (монеты/опыт/репутация)
• `/забрать <user_id> <тип> <сумма>` — Забрать валюту у читера
• `/повысить_игрока <user_id> <ранг>` — Прямое повышение
• `/понизить <user_id>` — Понизить до Новичка
• `/снять_модератора <user_id>` — Понизить модератора до Активиста
• `/передать_владение <user_id>` — Передать права владельца

💡 **Пример:** `/выдать 68361211 монеты 100`
💡 Используй `/кто <ник>` чтобы узнать ID пользователя"""
    else:
        text += """

━━━━━━━━━━━━━━━━━━
💡 Хочешь стать владельцем бота? Напиши `/назначить_владельца` (если владелец ещё не назначен)"""

    buttons = [[{"type": "callback", "text": "🔙 Назад", "payload": "back_to_start"}]]
    return {"text": text, "buttons": buttons}


def on_message(chat_id, user_id, text, fingerprint=None, message_id=None, api_send_func=None, chat_id_param=None):
    ensure_user(chat_id, user_id)
    save_message(chat_id, user_id, text)

    if fingerprint:
        antifarm.record_fingerprint(chat_id, user_id, fingerprint)

    has_profanity, severity = check_profanity(text)
    if has_profanity:
        penalty = get_penalty(severity)
        add_reputation(chat_id, user_id, penalty["rep_penalty"])

        warning_text = f"""⚠️ **Нарушение правил!**

{penalty['message']}

⭐ Репутация: **{penalty['rep_penalty']}**

Будь вежливее в следующих сообщениях! 🙏"""

        if api_send_func and chat_id_param:
            api_send_func(chat_id_param, warning_text)
        return None

    xp, status = antifarm.get_message_xp(chat_id, user_id, text)
    if xp > 0:
        add_xp(chat_id, user_id, xp)

    new_achs = check_achievements(chat_id, user_id)
    if new_achs and api_send_func and chat_id_param:
        for ach in new_achs:
            achievement_text = f"""🏆 **Новое достижение!**

{ach['icon']} **{ach['name']}**
_{ach['desc']}_

💰 Награда: **+{ach['reward']['coins']}** монет
⭐ XP: **+{ach['reward']['xp']}**"""
            if ach['reward'].get('title'):
                achievement_text += f"\n🎖️ Титул: **{ach['reward']['title']}**"
            api_send_func(chat_id_param, achievement_text)

    return None


def on_invite(chat_id, inviter_id, new_id, api_send_func=None):
    ensure_user(chat_id, str(new_id))
    ensure_user(chat_id, str(inviter_id))

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT rewarded FROM invites WHERE chat_id=%s AND inviter_id=%s AND invitee_id=%s",
                        (str(chat_id), str(inviter_id), str(new_id)))
            if cur.fetchone():
                return None
            cur.execute(
                "INSERT INTO invites (chat_id, inviter_id, invitee_id, rewarded) VALUES (%s, %s, %s, 1)",
                (str(chat_id), str(inviter_id), str(new_id))
            )
            cur.execute(
                "UPDATE users SET invites_total = invites_total + 1 WHERE chat_id=%s AND user_id = %s",
                (str(chat_id), str(inviter_id))
            )

    # Проверяем, есть ли у пригласившего специализация "Рекрутер"
    bonus_xp = 100 if has_permission(chat_id, inviter_id, "invite_bonus") else 50
    add_xp(chat_id, str(inviter_id), bonus_xp)

    new_achs = check_achievements(chat_id, str(inviter_id))

    response_text = f"🎉 Добро пожаловать, новый участник! Пригласивший получил {bonus_xp} XP! "

    if new_achs and api_send_func:
        for ach in new_achs:
            achievement_text = f"""🏆 **Новое достижение!**

{ach['icon']} **{ach['name']}**
_{ach['desc']}_

💰 Награда: **+{ach['reward']['coins']}** монет
⭐ XP: **+{ach['reward']['xp']}**"""
            if ach['reward'].get('title'):
                achievement_text += f"\n🎖️ Титул: **{ach['reward']['title']}**"
            api_send_func(chat_id, achievement_text)

    return response_text


def handle_promotion_vote(chat_id, user_id, vote_id, choice):
    vote_result = cast_promotion_vote(vote_id, user_id, choice)
    if not vote_result:
        return "❌ Ты уже проголосовал в этом голосовании"
    choice_name = "✅ ЗА" if choice == "yes" else "❌ ПРОТИВ"
    return f"✅ Твой голос ({choice_name}) учтён. Спасибо за участие!"


def finalize_promotion_vote(vote_id, api_send_func=None):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM votes WHERE id=%s", (vote_id,))
            vote = cur.fetchone()

            if not vote or vote["status"] != "active":
                return None

            chat_id = vote["chat_id"]
            candidate_id = vote["candidate_id"]
            target_rank = vote["target_rank"]

            yes_count, no_count, total = get_vote_results(vote_id)
            voters = get_voters_for_promotion(chat_id)
            total_voters = len(voters)

            if any(v["user_id"] == str(candidate_id) for v in voters):
                total_voters -= 1

            threshold = VOTE_SETTINGS["threshold"]
            quorum = VOTE_SETTINGS["quorum"]

            quorum_met = total >= total_voters * quorum if total_voters > 0 else False
            threshold_met = (yes_count / total >= threshold) if total > 0 else False

            candidate = get_user(chat_id, candidate_id)
            candidate_name = candidate["username"] if candidate else "Неизвестный"
            rank_name = RANKS[target_rank]["name"]

            if quorum_met and threshold_met:
                set_role(chat_id, candidate_id, target_rank)
                close_vote(vote_id, "approved")

                result_text = f"""🎉 **Голосование завершено!**

👤 Кандидат: **{candidate_name}**
🏅 Новый ранг: **{rank_name}**

📊 Результаты:
✅ За: {yes_count}
❌ Против: {no_count}
👥 Проголосовало: {total}/{total_voters}

✅ **Решение: ПОВЫШЕН!** Поздравляем! 🎊"""

                if api_send_func:
                    api_send_func(chat_id, result_text)
                return result_text
            else:
                close_vote(vote_id, "rejected")
                cooldown_until = datetime.now() + timedelta(days=VOTE_SETTINGS["cooldown_days"])
                set_promotion_cooldown(chat_id, candidate_id, cooldown_until)

                if not quorum_met:
                    reason = f"Не достигнут кворум ({total}/{total_voters})"
                else:
                    percent = (yes_count / total * 100) if total > 0 else 0
                    reason = f"Недостаточно голосов 'За' ({percent:.0f}%)"

                result_text = f"""📋 **Голосование завершено**

👤 Кандидат: **{candidate_name}**
🏅 Запрашиваемый ранг: **{rank_name}**

📊 Результаты:
✅ За: {yes_count}
❌ Против: {no_count}

❌ **Решение: ОТКАЗАНО** ({reason})
⏳ Повторная подача через {VOTE_SETTINGS['cooldown_days']} дней"""

                if api_send_func:
                    api_send_func(chat_id, result_text)
                return result_text


def cmd_assign_owner(user_id, chat_id):
    current_owner = get_bot_owner(chat_id)
    if current_owner:
        return f"❌ Владелец уже назначен: ID {current_owner}"
    set_bot_owner(chat_id, user_id)
    return "✅ Теперь ты владелец бота! Используй /админ_панель."


def cmd_transfer_ownership(user_id, chat_id, new_owner_id):
    if not is_bot_owner(user_id, chat_id):
        return "❌ Только текущий владелец может передать права"
    set_bot_owner(chat_id, new_owner_id)
    return f"✅ Права переданы пользователю ID {new_owner_id}"


def cmd_admin_panel(user_id, chat_id):
    if not is_bot_owner(user_id, chat_id):
        return "❌ Только владелец бота может использовать эту команду"

    settings = get_bot_settings(chat_id)

    text = f"""⚙️ **Панель управления ботом**

📊 Текущие настройки:
• Фильтр мата: {'✅ Вкл' if settings['profanity_filter'] else '❌ Выкл'}
• Приветствия: {'✅ Вкл' if settings['welcome_message'] else '❌ Выкл'}
• Система XP: {'✅ Вкл' if settings['xp_system'] else '❌ Выкл'}
• Автомодерация: {'✅ Вкл' if settings['auto_moderation'] else '❌ Выкл'}"""

    buttons = [
        [{"type": "callback", "text": "📊 Статистика", "payload": "admin_stats"}],
        [{"type": "callback", "text": "💰 Выдать валюту", "payload": "admin_give_currency"}],
        [{"type": "callback", "text": "🔧 Фильтр мата", "payload": "admin_toggle_profanity"}],
        [{"type": "callback", "text": "⭐ Система XP", "payload": "admin_toggle_xp"}],
        [{"type": "callback", "text": "🔙 Назад", "payload": "back_to_start"}]
    ]

    return {"text": text, "buttons": buttons}


def cmd_statistics(chat_id):
    stats = get_chat_statistics(chat_id)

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
        text += f"{i}. {name} (ID: `{user['user_id']}`) — {user['invites_total']}\n"

    text += "\n💡 Используй `/кто <ник>` чтобы узнать ID"

    buttons = [[{"type": "callback", "text": "🔙 К панели", "payload": "admin_panel"}]]
    return {"text": text, "buttons": buttons}


def cmd_who_is(chat_id, query):
    query_lower = query.lower().strip()

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT user_id, username, rank, balance, xp, reputation, invites_total
                FROM users WHERE chat_id=%s AND LOWER(username) LIKE %s LIMIT 10
            """, (str(chat_id), f"%{query_lower}%"))
            results = cur.fetchall()

    if not results:
        return f"❌ Пользователь с ником **{query}** не найден"

    if len(results) == 1:
        user = results[0]
        rank_name = RANKS.get(user['rank'], {}).get('name', user['rank'])
        return f"""🔍 **Пользователь найден!**

👤 **Имя:** {user['username']}
🆔 **ID:** `{user['user_id']}`
🏅 **Ранг:** {rank_name}
💰 **Баланс:** {user['balance']} монет
⭐ **XP:** {user['xp']}
⭐ **Репутация:** {user['reputation']}
🤝 **Приглашений:** {user['invites_total']}"""
    else:
        text = f"🔍 **Найдено несколько пользователей по запросу '{query}':**\n\n"
        for i, user in enumerate(results, 1):
            rank_name = RANKS.get(user['rank'], {}).get('name', user['rank'])
            text += f"{i}. **{user['username']}** (ID: `{user['user_id']}`) — {rank_name}\n"
        return text


# ⬇️ НОВОЕ: Команды владельца для борьбы с читерами

def cmd_give_currency(chat_id, owner_id, target_id, currency_type, amount):
    if not is_bot_owner(owner_id, chat_id):
        return "❌ Только владелец бота может выдавать валюту"

    target_user = get_user(chat_id, target_id)
    if not target_user:
        return "❌ Пользователь не найден в этом чате"

    try:
        amount = int(amount)
    except ValueError:
        return "❌ Сумма должна быть числом"

    if currency_type == "монеты":
        add_balance(chat_id, target_id, amount)
        return f"✅ **{target_user['username']}** получил **{amount}** монет"
    elif currency_type == "опыт":
        add_xp(chat_id, target_id, amount)
        return f"✅ **{target_user['username']}** получил **{amount}** XP"
    elif currency_type == "репутация":
        add_reputation(chat_id, target_id, amount)
        return f"✅ **{target_user['username']}** получил **{amount}** репутации"
    else:
        return "❌ Доступные типы: монеты, опыт, репутация"


def cmd_take_currency(chat_id, owner_id, target_id, currency_type, amount):
    """Забирает валюту у пользователя (для борьбы с читерами)."""
    if not is_bot_owner(owner_id, chat_id):
        return "❌ Только владелец бота может забирать валюту"

    target_user = get_user(chat_id, target_id)
    if not target_user:
        return "❌ Пользователь не найден в этом чате"

    try:
        amount = int(amount)
    except ValueError:
        return "❌ Сумма должна быть числом"

    if amount <= 0:
        return "❌ Сумма должна быть положительной"

    if currency_type == "монеты":
        add_balance(chat_id, target_id, -amount)
        return f"🚫 У **{target_user['username']}** изъято **{amount}** монет"
    elif currency_type == "опыт":
        add_xp(chat_id, target_id, -amount)
        return f"🚫 У **{target_user['username']}** изъято **{amount}** XP"
    elif currency_type == "репутация":
        add_reputation(chat_id, target_id, -amount)
        return f"🚫 У **{target_user['username']}** изъято **{amount}** репутации"
    else:
        return "❌ Доступные типы: монеты, опыт, репутация"


def cmd_promote_direct(chat_id, owner_id, target_id, new_rank):
    if not is_bot_owner(owner_id, chat_id):
        return "❌ Только владелец бота может повышать без голосования"

    target_user = get_user(chat_id, target_id)
    if not target_user:
        return "❌ Пользователь не найден в этом чате"

    if new_rank not in RANK_ORDER:
        return f"❌ Некорректный ранг. Доступные: {', '.join(RANK_ORDER)}"

    set_role(chat_id, target_id, new_rank)
    rank_name = RANKS[new_rank]["name"]
    return f"✅ **{target_user['username']}** повышен до ранга **{rank_name}**"


def cmd_demote(chat_id, owner_id, target_id):
    """Понижает пользователя до Новичка (для борьбы с читерами)."""
    if not is_bot_owner(owner_id, chat_id):
        return "❌ Только владелец бота может понижать пользователей"

    target_user = get_user(chat_id, target_id)
    if not target_user:
        return "❌ Пользователь не найден в этом чате"

    set_role(chat_id, target_id, 'newbie')
    # Обнуляем достижения и специализации
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                UPDATE users SET achievements='', specializations='', permissions='', title=''
                WHERE chat_id=%s AND user_id=%s
            """, (str(chat_id), str(target_id)))

    return f"🚫 **{target_user['username']}** понижен до ранга **Новичок**. Достижения и специализации сброшены."


def cmd_demote_mod(chat_id, owner_id, target_id):
    if not is_bot_owner(owner_id, chat_id):
        return "❌ Только владелец бота может снимать модераторов"

    target_user = get_user(chat_id, target_id)
    if not target_user:
        return "❌ Пользователь не найден"

    current_rank_index = RANK_ORDER.index(target_user['rank'])
    mod_index = RANK_ORDER.index('mod')

    if current_rank_index < mod_index:
        return "❌ Этот пользователь не является модератором или выше"

    set_role(chat_id, target_id, 'activist')
    return f"✅ **{target_user['username']}** понижен до ранга **Активист**"


# ⬇️ НОВОЕ: Команды для новых специализаций

def cmd_create_quiz(chat_id, user_id, text_input, api_send_func=None):
    """Создание викторины. Формат: /викторина <вопрос> | <вар1> | <вар2> | ... | <номер правильного>"""
    if not has_permission(chat_id, user_id, "events"):
        return "❌ Создавать викторины могут только **Ведущие**! Купи специализацию в магазине."

    # Проверяем, нет ли уже активной викторины
    existing = get_active_quiz(chat_id)
    if existing:
        return "❌ В чате уже идёт викторина! Дождись её окончания."

    parts = [p.strip() for p in text_input.split("|")]
    if len(parts) < 3:
        return "❌ Формат: `/викторина <вопрос> | <вариант1> | <вариант2> | ... | <номер правильного>`\nПример: `/викторина Столица Франции? | Москва | Париж | Лондон | 2`"

    try:
        correct = int(parts[-1]) - 1  # Пользователь вводит номер начиная с 1
        options = parts[1:-1]
        question = parts[0]
    except ValueError:
        return "❌ Последний параметр должен быть номером правильного ответа (число)"

    if correct < 0 or correct >= len(options):
        return f"❌ Номер правильного ответа должен быть от 1 до {len(options)}"

    if len(options) > QUIZ_SETTINGS["max_options"]:
        return f"❌ Максимум {QUIZ_SETTINGS['max_options']} вариантов ответа"

    ends_at = datetime.now() + timedelta(minutes=QUIZ_SETTINGS["duration_minutes"])
    quiz_id = create_quiz(chat_id, user_id, question, json.dumps(options), correct, ends_at)

    # Формируем сообщение с кнопками
    options_text = "\n".join([f"{i + 1}. {opt}" for i, opt in enumerate(options)])
    text = f"""🎉 **Викторина!**

❓ **{question}**

{options_text}

⏰ У вас **{QUIZ_SETTINGS['duration_minutes']} минута**!
💰 Награда: **+{QUIZ_SETTINGS['xp_reward']}** XP, **+{QUIZ_SETTINGS['coins_reward']}** монет"""

    buttons = []
    for i, opt in enumerate(options):
        buttons.append([{"type": "callback", "text": f"{i + 1}. {opt[:20]}", "payload": f"quiz_{quiz_id}_{i}"}])

    return {"text": text, "buttons": buttons}


def handle_quiz_answer(chat_id, user_id, quiz_id, answer):
    """Обработка ответа на викторину."""
    result = submit_quiz_answer(quiz_id, user_id, answer)
    if not result:
        return "❌ Ты уже ответил на эту викторину"
    return "✅ Твой ответ принят! Ожидай результатов."


def finalize_quiz(quiz_id, api_send_func=None):
    """Завершает викторину и награждает победителей."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM quizzes WHERE id=%s", (quiz_id,))
            quiz = cur.fetchone()

            if not quiz or quiz["status"] != "active":
                return None

            chat_id = quiz["chat_id"]
            correct_answer = quiz["correct_answer"]

            winners = get_quiz_winners(quiz_id, correct_answer)

            options = json.loads(quiz["options"])
            correct_text = options[correct_answer]

            # Награждаем победителей
            for winner_id in winners:
                add_xp(chat_id, winner_id, QUIZ_SETTINGS["xp_reward"])
                add_balance(chat_id, winner_id, QUIZ_SETTINGS["coins_reward"])

            close_quiz(quiz_id, ",".join(winners))

            if winners:
                winners_text = ", ".join([f"<@{w}>" for w in winners[:5]])
                result_text = f"""🏆 **Викторина завершена!**

❓ Вопрос: {quiz['question']}
✅ Правильный ответ: **{correct_text}**

🎉 Победители ({len(winners)}): {winners_text}
💰 Награда: **+{QUIZ_SETTINGS['xp_reward']}** XP, **+{QUIZ_SETTINGS['coins_reward']}** монет каждому!"""
            else:
                result_text = f"""🏆 **Викторина завершена!**

❓ Вопрос: {quiz['question']}
✅ Правильный ответ: **{correct_text}**

😔 К сожалению, никто не ответил правильно. В следующий раз повезёт!"""

            if api_send_func:
                api_send_func(chat_id, result_text)
            return result_text


def cmd_transfer_coins(chat_id, user_id, target_id, amount):
    """Передача монет другому пользователю (только для Благотворителей)."""
    if not has_permission(chat_id, user_id, "transfer"):
        return "❌ Передавать монеты могут только **Благотворители**! Купи специализацию в магазине."

    target_user = get_user(chat_id, target_id)
    if not target_user:
        return "❌ Получатель не найден в этом чате"

    if str(target_id) == str(user_id):
        return "❌ Нельзя передавать монеты самому себе"

    try:
        amount = int(amount)
    except ValueError:
        return "❌ Сумма должна быть числом"

    if amount <= 0:
        return "❌ Сумма должна быть положительной"

    sender = get_user(chat_id, user_id)
    if sender["balance"] < amount:
        return f"❌ Недостаточно монет (у тебя {sender['balance']})"

    # Списываем у отправителя и начисляем получателю
    add_balance(chat_id, user_id, -amount)
    add_balance(chat_id, target_id, amount)

    return f"💝 Ты передал **{amount}** монет пользователю **{target_user['username']}**"


def handle_admin_callback(chat_id, user_id, callback_data):
    if not is_bot_owner(user_id, chat_id):
        return "❌ Только владелец бота может использовать эти функции"

    settings = get_bot_settings(chat_id)

    if callback_data == "admin_stats":
        return cmd_statistics(chat_id)
    elif callback_data == "admin_panel":
        return cmd_admin_panel(user_id, chat_id)
    elif callback_data == "admin_give_currency":
        text = """💰 **Управление валютой**

**Выдать:** `/выдать <user_id> <тип> <сумма>`
**Забрать:** `/забрать <user_id> <тип> <сумма>`

Типы: `монеты`, `опыт`, `репутация`

💡 Используй `/кто <ник>` чтобы узнать ID"""
        buttons = [[{"type": "callback", "text": "🔙 К панели", "payload": "admin_panel"}]]
        return {"text": text, "buttons": buttons}
    elif callback_data == "admin_toggle_profanity":
        new_value = not settings['profanity_filter']
        update_bot_setting(chat_id, 'profanity_filter', new_value)
        return f"🔧 Фильтр мата: {'✅ Вкл' if new_value else '❌ Выкл'}"
    elif callback_data == "admin_toggle_xp":
        new_value = not settings['xp_system']
        update_bot_setting(chat_id, 'xp_system', new_value)
        return f"⭐ Система XP: {'✅ Вкл' if new_value else '❌ Выкл'}"

    return None


def handle_callback(chat_id, user_id, callback_data):
    if callback_data == "shop": return cmd_shop(chat_id, user_id)
    if callback_data == "promote": return cmd_promote(chat_id, user_id)
    if callback_data == "achievements": return cmd_achievements(chat_id, user_id)
    if callback_data == "progress": return cmd_progress(chat_id, user_id)
    if callback_data == "help": return cmd_help(chat_id, user_id)
    if callback_data == "back_to_start":
        user = get_user(chat_id, user_id)
        return cmd_start(chat_id, user_id, user["username"])
    if callback_data.startswith("shop_info_"):
        return show_spec_info(chat_id, user_id, callback_data.replace("shop_info_", ""))
    if callback_data.startswith("buy_"):
        return cmd_buy(chat_id, user_id, callback_data.replace("buy_", ""))
    if callback_data.startswith("quiz_"):
        # Обработка ответа на викторину: quiz_<id>_<answer>
        parts = callback_data.split("_")
        if len(parts) == 3:
            quiz_id = int(parts[1])
            answer = int(parts[2])
            return handle_quiz_answer(chat_id, user_id, quiz_id, answer)
    return "❓ Неизвестная команда"


def show_spec_info(chat_id, user_id, spec_id):
    if spec_id not in SPECIALIZATIONS:
        return "❌ Специализация не найдена"
    spec = SPECIALIZATIONS[spec_id]
    user = get_user(chat_id, user_id)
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