from database import get_user, ensure_user, add_balance, spend, add_xp, set_role, add_permission, save_message, \
    parse_datetime, get_conn, add_reputation
from economy import try_promote, buy_specialization
from achievements import check_achievements, ACHIEVEMENTS
from antifarm import AntiFarm
from profanity import check_profanity, get_penalty
from config import RANKS, SPECIALIZATIONS, RANK_ORDER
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
        buttons.append([{"type": "callback", "text": f"{spec['icon']} {spec['name']} — {status}",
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

        # ⬇️ УДАЛЯЕМ МАТНОЕ СООБЩЕНИЕ
        if api_delete_func and message_id and chat_id:
            api_delete_func(chat_id, message_id)

        warning_text = f"""{penalty['message']}

⭐ Репутация: **{penalty['rep_penalty']}**
🗑️ Сообщение удалено модератором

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


# ⬇️ НОВОЕ: СИСТЕМА ГОЛОСОВАНИЙ

def cmd_vote(user_id, question):
    """Создаёт новое голосование. Доступно только модераторам и выше."""
    user = get_user(user_id)
    user_rank_index = RANK_ORDER.index(user["rank"])
    mod_index = RANK_ORDER.index("mod")

    if user_rank_index < mod_index:
        return "❌ Создавать голосования могут только **Модераторы** и выше!"

    # Закрываем предыдущее активное голосование, если есть
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE votes SET status='closed' WHERE status='active'")

            # Создаём новое голосование (действует 24 часа)
            ends_at = datetime.now() + timedelta(hours=24)
            cur.execute("""
                INSERT INTO votes (candidate_id, rank, started_at, ends_at, status)
                VALUES (%s, %s, %s, %s, 'active')
                RETURNING id
            """, (str(user_id), question, datetime.now(), ends_at))
            vote_id = cur.fetchone()["id"]

    text = f"""🗳️ **Новое голосование!**

📝 **Вопрос:** {question}

👤 Автор: {user['username']}
⏰ Голосование действует 24 часа

Выбери свой вариант:"""

    buttons = [
        [{"type": "callback", "text": "✅ За", "payload": f"vote_yes_{vote_id}"}],
        [{"type": "callback", "text": "❌ Против", "payload": f"vote_no_{vote_id}"}],
        [{"type": "callback", "text": "🤷 Воздержался", "payload": f"vote_abstain_{vote_id}"}]
    ]

    return {"text": text, "buttons": buttons}


def handle_vote_callback(user_id, callback_data, chat_id):
    """Обрабатывает нажатие кнопок голосования."""
    # Парсим: vote_yes_123, vote_no_123, vote_abstain_123
    parts = callback_data.split("_")
    if len(parts) != 3:
        return "❌ Некорректные данные голосования"

    _, choice, vote_id = parts

    try:
        vote_id = int(vote_id)
    except ValueError:
        return "❌ Ошибка ID голосования"

    with get_conn() as conn:
        with conn.cursor() as cur:
            # Проверяем, активно ли голосование
            cur.execute("SELECT * FROM votes WHERE id=%s", (vote_id,))
            vote = cur.fetchone()

            if not vote:
                return "❌ Голосование не найдено"

            if vote["status"] != "active":
                return "❌ Это голосование уже завершено"

            if parse_datetime(vote["ends_at"]) < datetime.now():
                cur.execute("UPDATE votes SET status='closed' WHERE id=%s", (vote_id,))
                return "❌ Время голосования истекло"

            # Проверяем, голосовал ли уже этот пользователь
            cur.execute("SELECT choice FROM vote_ballots WHERE vote_id=%s AND voter_id=%s", (vote_id, str(user_id)))
            existing = cur.fetchone()

            if existing:
                old_choice = existing["choice"]
                if old_choice == choice:
                    return "❌ Ты уже проголосовал за этот вариант"
                # Меняем голос
                cur.execute("UPDATE vote_ballots SET choice=%s WHERE vote_id=%s AND voter_id=%s",
                            (choice, vote_id, str(user_id)))
                choice_name = {"yes": "✅ За", "no": "❌ Против", "abstain": "🤷 Воздержался"}[choice]
                return f"🔄 Ты изменил свой голос на **{choice_name}**"
            else:
                # Новый голос
                cur.execute("INSERT INTO vote_ballots (vote_id, voter_id, choice) VALUES (%s, %s, %s)",
                            (vote_id, str(user_id), choice))
                choice_name = {"yes": "✅ За", "no": "❌ Против", "abstain": "🤷 Воздержался"}[choice]
                return f"✅ Твой голос **{choice_name}** учтён!"


def cmd_vote_results():
    """Показывает результаты текущего голосования."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM votes WHERE status='active' ORDER BY started_at DESC LIMIT 1")
            vote = cur.fetchone()

            if not vote:
                return "📭 Сейчас нет активных голосований"

            vote_id = vote["id"]
            question = vote["rank"]  # Используем поле rank как текст вопроса
            ends_at = parse_datetime(vote["ends_at"])

            # Считаем голоса
            cur.execute("""
                SELECT choice, COUNT(*) AS count 
                FROM vote_ballots 
                WHERE vote_id=%s 
                GROUP BY choice
            """, (vote_id,))
            results = {row["choice"]: row["count"] for row in cur.fetchall()}

            yes_count = results.get("yes", 0)
            no_count = results.get("no", 0)
            abstain_count = results.get("abstain", 0)
            total = yes_count + no_count + abstain_count

            time_left = ends_at - datetime.now()
            hours_left = int(time_left.total_seconds() // 3600)
            minutes_left = int((time_left.total_seconds() % 3600) // 60)

            text = f"""📊 **Результаты голосования**

📝 **Вопрос:** {question}

✅ **За:** {yes_count}
❌ **Против:** {no_count}
🤷 **Воздержались:** {abstain_count}

👥 Всего проголосовало: **{total}**
⏰ Осталось времени: **{hours_left}ч {minutes_left}мин**"""

            return {"text": text, "buttons": [[{"type": "callback", "text": "🔙 Назад", "payload": "back_to_start"}]]}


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