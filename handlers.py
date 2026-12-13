from database import (get_user, ensure_user, add_balance, spend, add_xp, set_role,
                      add_permission, save_message, parse_datetime, get_conn, add_reputation,
                      cast_promotion_vote, get_vote_results, close_vote, set_promotion_cooldown)
from economy import try_promote, buy_specialization
from achievements import check_achievements, ACHIEVEMENTS
from antifarm import AntiFarm
from profanity import check_profanity, get_penalty
from config import RANKS, SPECIALIZATIONS, RANK_ORDER, VOTE_SETTINGS
from datetime import datetime, timedelta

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
        [{"type": "callback", "text": "📊 Мой прогресс", "payload": "progress"}]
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
    """Команда /повысить — возвращает сообщение или данные для голосования."""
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

        if api_delete_func and message_id and chat_id:
            api_delete_func(chat_id, message_id)

        warning_text = f"""{penalty['message']}

⭐ Репутация: **{penalty['rep_penalty']}**
🗑️ Сообщение удалено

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

    response_text = f"🎉 Добро пожаловать, новый участник! "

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


# ⬇️ НОВОЕ: Обработка голосования за повышение

def handle_promotion_vote(user_id, vote_id, choice, api_send_func=None):
    """Обрабатывает голос модератора за/против повышения."""
    vote_result = cast_promotion_vote(vote_id, user_id, choice)

    if not vote_result:
        return "❌ Ты уже проголосовал в этом голосовании"

    choice_name = "✅ ЗА" if choice == "yes" else "❌ ПРОТИВ"
    return f"✅ Твой голос ({choice_name}) учтён. Спасибо за участие!"


def finalize_promotion_vote(vote_id, api_send_func=None, chat_id=None):
    """Завершает голосование и обрабатывает результат."""
    from database import get_all_active_votes, get_voters_for_promotion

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

            # Исключаем самого кандидата из числа голосующих, если он модератор
            if any(v["user_id"] == str(candidate_id) for v in voters):
                total_voters -= 1

            threshold = VOTE_SETTINGS["threshold"]
            quorum = VOTE_SETTINGS["quorum"]

            # Условия принятия:
            # 1. Проголосовало >= 50% модераторов
            # 2. Из них >= 2/3 проголосовали "за"
            quorum_met = total >= total_voters * quorum if total_voters > 0 else False
            threshold_met = (yes_count / total >= threshold) if total > 0 else False

            candidate = get_user(candidate_id)
            candidate_name = candidate["username"] if candidate else "Неизвестный"
            rank_name = RANKS[target_rank]["name"]

            if quorum_met and threshold_met:
                # ✅ ПОВЫШЕНИЕ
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

                # Уведомляем кандидата
                if api_send_func and chat_id:
                    api_send_func(chat_id, result_text)

                return result_text
            else:
                # ❌ ОТКАЗ
                close_vote(vote_id, "rejected")

                # Устанавливаем кулдаун
                cooldown_until = datetime.now() + timedelta(days=VOTE_SETTINGS["cooldown_days"])
                set_promotion_cooldown(candidate_id, cooldown_until)

                reason = ""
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


def handle_callback(user_id, callback_data):
    if callback_data == "shop": return cmd_shop(user_id)
    if callback_data == "promote": return cmd_promote(user_id)
    if callback_data == "achievements": return cmd_achievements(user_id)
    if callback_data == "progress": return cmd_progress(user_id)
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