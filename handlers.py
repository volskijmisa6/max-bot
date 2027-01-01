from database import (get_user, touch_user, ensure_user, add_balance, spend, set_rank, set_mute, remove_mute,
                      record_message, get_message_author, has_perm, parse_datetime,
                      get_conn, update_username, update_streak,
                      init_daily_quests, get_user_quests, update_quest_progress,
                      replace_quest, claim_all_quests_reward,
                      get_user_pets, feed_pet, collect_pet_income,
                      pet_xp_needed, pet_level_multiplier,
                      check_achievements,
                      get_user_boosts, add_boost, has_active_boost,
                      is_bot_owner, set_bot_owner,
                      reset_spam_strikes, subscribe_channel, unsubscribe_channel,
                      grant_channel_welcome_bonus, get_channel_subscribers_count, get_user_channel_info,
                      claim_channel_bonus_pending, claim_rank_bonus_pending,
                      log_mod_action, add_warn, get_active_warns, count_active_warns, remove_active_warn,
                      clear_active_warns, add_stopword, remove_stopword, get_stopwords,
                      get_mod_journal, count_mod_actions_today,
                      set_user_title,
                      get_active_secret_word, start_secret_word, claim_secret_word,
                      get_spouse, create_marriage, delete_marriage)
from config import (RANKS, ECONOMY, JOBS, PETS, PET_LEVELS, CASINO,
                    ACHIEVEMENTS, BOOSTS, ANTIFARM, RANK_SHOP, QUEST_REPLACE_PRICE, GAMES,
                    AWAY_REPORT, GOLDEN_HOUR, MODERATION, SECRET_WORD, LUCKY_DROP, CHANNEL_PROMO)
from datetime import datetime, timedelta
import logging
import random
import time
import games
from hints import invite_hint_for
from antispam import antispam

logger = logging.getLogger(__name__)

CHANNEL_URL = "https://max.ru/channel_novogod32"
CHANNEL_BONUS = 1000         # базовый ежедневный бонус подписчикам (растёт со стажем)
CHANNEL_WELCOME_BONUS = CHANNEL_PROMO.get("welcome_bonus", 2000)  # разово сразу за подписку


def _channel_daily_bonus(subscribed_days):
    """Ежедневный бонус канала с учётом стажа подписки (+100 за каждую полную неделю)."""
    weeks = int((subscribed_days or 0) // 7)
    growth = CHANNEL_PROMO.get("weekly_growth", 100) * min(weeks, CHANNEL_PROMO.get("max_growth_weeks", 10))
    return CHANNEL_BONUS + growth


def _channel_subscribe_button():
    """Кнопка-ссылка «Подписаться на канал» (одно нажатие)."""
    return [{"type": "link", "text": f"📢 Подписаться — +{CHANNEL_WELCOME_BONUS} сразу",
             "url": CHANNEL_URL}]


def _channel_promo_line():
    return (f"📢 **Подпишись на канал** — +{CHANNEL_WELCOME_BONUS} монет сразу "
            f"и +{CHANNEL_BONUS} каждый день (бонус растёт со стажем)!")


# ⬇️ УНИВЕРСАЛЬНАЯ ФУНКЦИЯ: добавляет кнопку "Назад" к любому тексту
def with_back(text, back_payload="back_to_start"):
    """Оборачивает текст в словарь с кнопкой 'Назад'."""
    return {
        "text": text,
        "buttons": [[{"type": "callback", "text": "🔙 Назад", "payload": back_payload}]]
    }


def get_display_name(user):
    return user.get("username") or f"ID:{user.get('user_id', '?')}"


def get_user_name(user):
    if not user: return "Пользователь"
    return user.get("username") or f"ID:{user.get('user_id', '?')}"


def get_rank_data(rank_name):
    for r in RANKS:
        if r["name"] == rank_name: return r
    return RANKS[0]


# ===== 🛡 ПРАВА МОДЕРАЦИИ (ранги 9–14) =====

MOD_ACTION_LABELS = {
    "warn": "предупреждение", "unwarn": "снятие предупреждения",
    "mute": "мут", "unmute": "размут", "ban": "бан", "unban": "разбан",
    "delete_msg": "удаление сообщения", "clean": "очистка сообщений",
    "stopword_add": "стоп-слово +", "stopword_remove": "стоп-слово −",
    "pin": "закрепление сообщения", "unpin": "открепление сообщения",
    "give_coins": "выдача монет", "chat_title": "название чата",
    "chat_desc": "описание чата", "chat_icon": "аватар чата",
    "announce": "объявление", "chat_admin_add": "назначение админа MAX",
    "chat_admin_remove": "снятие админа MAX", "assign_rank": "назначение роли",
}


def rank_id_of(user):
    """Числовой ID ранга пользователя (0 — если записи нет)."""
    if not user: return 0
    return get_rank_data(user["rank"])["id"]


def fmt_mute_hours(hours):
    """«1 ч», «6 ч», «24 ч», «3 сут», «7 сут», «30 сут»."""
    if hours >= 24 and hours % 24 == 0:
        return f"{hours // 24} сут"
    return f"{hours} ч"


def _hierarchy_error(chat_id, actor_id, target_id):
    """Нельзя наказать равного или более высокого рангом (кроме БОГа и владельца бота)."""
    if str(actor_id) == str(target_id):
        return "❌ Нельзя применить действие к себе!"
    if is_bot_owner(actor_id, chat_id):
        return None
    actor_rank = rank_id_of(get_user(chat_id, actor_id))
    target_rank = rank_id_of(get_user(chat_id, target_id))
    if actor_rank >= 14:  # БОГ
        return None
    if target_rank >= actor_rank:
        return "❌ Нельзя: у участника такой же или более высокий ранг!"
    return None


def _daily_limit_error(chat_id, user_id):
    """Дневной лимит действий модерации по рангу (БОГ и владелец — без лимита)."""
    if is_bot_owner(user_id, chat_id):
        return None
    limit = MODERATION["daily_limits"].get(rank_id_of(get_user(chat_id, user_id)))
    if limit is None:
        return None
    if count_mod_actions_today(chat_id, user_id) >= limit:
        return f"❌ Дневной лимит действий модерации исчерпан ({limit}). Попробуй завтра."
    return None


def mod_check(chat_id, user_id, perm, target_id=None):
    """Проверка права, иерархии (если указан target_id) и дневного лимита.
    Возвращает текст ошибки или None — всё можно."""
    if not has_perm(chat_id, user_id, perm):
        return "❌ Нет прав!"
    if target_id is not None:
        err = _hierarchy_error(chat_id, user_id, target_id)
        if err:
            return err
    return _daily_limit_error(chat_id, user_id)


def max_mute_hours(chat_id, user_id):
    """Максимальная длительность мута (часы) по правам ранга; 0 — мутить нельзя."""
    if is_bot_owner(user_id, chat_id):
        return MODERATION["mute_hours"][0][1]
    user = get_user(chat_id, user_id)
    rank_data = get_rank_data(user["rank"]) if user else RANKS[0]
    for perm, hours in MODERATION["mute_hours"]:
        if perm in rank_data.get("perms", []):
            return hours
    return 0


def cmd_set_title(chat_id, user_id, title):
    """Свой титул (perm title_creator). Пустой аргумент или «сбросить» — убрать."""
    if not has_perm(chat_id, user_id, "title_creator"):
        return "❌ Нет прав!"
    title = (title or "").strip().strip('*_`~')
    if title.lower() in ("сбросить", "убрать", "нет", ""):
        set_user_title(chat_id, user_id, "")
        return "✅ Титул убран."
    if len(title) > 30:
        return "❌ Титул — до 30 символов"
    set_user_title(chat_id, user_id, title)
    return f"✅ Твой титул: **{title}**"


def fmt_away(seconds):
    """Длительность отсутствия: «45 мин», «2 ч 15 мин», «3 дн 4 ч»."""
    seconds = max(0, int(seconds))
    if seconds < 60:
        return "меньше минуты"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes} мин"
    hours, minutes = divmod(minutes, 60)
    if hours < 24:
        return f"{hours} ч" + (f" {minutes} мин" if minutes else "")
    days, hours = divmod(hours, 24)
    return f"{days} дн" + (f" {hours} ч" if hours else "")


def away_report_text(away_seconds, pet_income=0, channel_income=0, rank_income=0):
    """Блок «Пока тебя не было...» с разбивкой пассивного дохода. None, если дохода не было."""
    total = (pet_income or 0) + (channel_income or 0) + (rank_income or 0)
    if total <= 0:
        return None
    lines = [f"💤 **Пока тебя не было ({fmt_away(away_seconds)}), ты заработал +{total} монет:**"]
    if pet_income:
        lines.append(f"• 🐾 Питомцы: **+{pet_income}**")
    if channel_income:
        lines.append(f"• 📢 Бонус канала: **+{channel_income}**")
    if rank_income:
        lines.append(f"• 🏅 Бонус ранга: **+{rank_income}**")
    return "\n".join(lines)


def check_and_promote_rank(chat_id, user_id, user=None):
    if user is None:
        user = get_user(chat_id, user_id)
    if not user: return None
    current_rank = get_rank_data(user["rank"])
    current_id = current_rank["id"]
    for next_rank in RANKS[current_id + 1:]:
        if user["invites_total"] >= next_rank["min_invites"]:
            set_rank(chat_id, user_id, next_rank["name"])
            return next_rank
    return None


def cmd_start(chat_id, user_id, username):
    ensure_user(chat_id, user_id, username)
    if username: update_username(chat_id, user_id, username)
    user = get_user(chat_id, user_id)
    rank_data = get_rank_data(user["rank"])

    prev_seen = parse_datetime(user.get("last_seen_at"))

    new_streak, streak_bonus = update_streak(chat_id, user_id)
    pet_income = collect_pet_income(chat_id, user_id)
    channel_income = claim_channel_bonus_pending(chat_id, user_id) if prev_seen else 0
    rank_income = claim_rank_bonus_pending(chat_id, user_id) if prev_seen else 0
    user = get_user(chat_id, user_id)

    away_block = None
    if prev_seen and (pet_income > 0 or channel_income > 0 or rank_income > 0):
        away_block = away_report_text((datetime.now() - prev_seen).total_seconds(),
                                      pet_income, channel_income, rank_income)

    text = f"""👋 **Привет, {get_display_name(user)}!**

💰 Баланс: **{user['balance']}** монет
{rank_data['icon']} Ранг: **{user['rank']}**
🤝 Приглашений: **{user['invites_total']}**
🔥 Серия входов: **{new_streak}** дней"""

    if away_block:
        text += f"\n\n{away_block}"
    if streak_bonus > 0:
        text += f"\n🎁 Бонус за серию: **+{streak_bonus}** монет!"
    if pet_income > 0 and not away_block:
        text += f"\n🐾 Доход от питомцев: **+{pet_income}** монет!"

    hint = invite_hint_for(user)
    if hint:
        text += f"\n\n{hint}"
    else:
        text += (f"\n\n➕ **Добавляй участников в чат!** За каждого приглашённого — "
                 f"**+{ECONOMY['invite_coins']} монет** и продвижение по карьерной лестнице.")

    ch_subscribed = bool(user.get("channel_subscribed"))
    if ch_subscribed:
        text += f"\n\n✅ Канал: подписка активна — **+{CHANNEL_BONUS}** каждый день начисляется."
    else:
        text += f"\n\n{_channel_promo_line()}"

    buttons = []
    if not ch_subscribed:
        buttons.append(_channel_subscribe_button())
    buttons += [
        [{"type": "callback", "text": "🏅 Мой ранг", "payload": "my_rank"}],
        [{"type": "callback", "text": "💼 Работа", "payload": "work_menu"}],
        [{"type": "callback", "text": "📜 Квесты", "payload": "quests"}],
        [{"type": "callback", "text": "🎰 Казино", "payload": "casino_menu"}],
        [{"type": "callback", "text": "🐾 Питомцы", "payload": "pets"}],
        [{"type": "callback", "text": "⚡ Бусты", "payload": "boosts"}],
        [{"type": "callback", "text": "🏆 Магазин рангов", "payload": "rank_shop"}],
        [{"type": "callback", "text": "👤 Профиль", "payload": "profile"}],
        [{"type": "callback", "text": "📖 Помощь", "payload": "help"}]
    ]
    return {"text": text, "buttons": buttons}


def cmd_profile(chat_id, user_id):
    user = get_user(chat_id, user_id)
    if not user: return with_back("❌ Пользователь не найден")
    rank_data = get_rank_data(user["rank"])
    next_rank = RANKS[rank_data["id"] + 1] if rank_data["id"] < len(RANKS) - 1 else None

    text = f"""👤 **Профиль**

{rank_data['icon']} **{get_display_name(user)}**
🏅 Ранг: **{user['rank']}**
💰 Монеты: **{user['balance']}**
🤝 Приглашений: **{user['invites_total']}**
🔥 Серия входов: **{user['streak'] or 0}** дней
💼 Работ выполнено: **{user['work_count'] or 0}**
🎰 Игр в казино: **{user['casino_plays'] or 0}**
🎁 Подарков отправлено: **{user['gifts_sent'] or 0}**
⚡ Бустов куплено: **{user['boosts_count'] or 0}**
🎁 Ежедневный бонус: **{rank_data['daily_coins']}** монет"""

    if user.get("title"):
        text += f"\n🏷 Титул: **{user['title']}**"

    spouse_row = get_spouse(chat_id, user_id)
    if spouse_row:
        sp_user = get_user(chat_id, spouse_row["spouse_id"])
        sp_name = get_user_name(sp_user) if sp_user else f"ID:{spouse_row['spouse_id']}"
        married_at = parse_datetime(spouse_row.get("married_at"))
        when = f" (с {married_at.strftime('%d.%m.%Y')})" if married_at else ""
        text += f"\n💍 Брак: **{sp_name}**{when}"

    if user.get("mute_until") and parse_datetime(user["mute_until"]) > datetime.now():
        until = parse_datetime(user["mute_until"])
        text += f"\n\n🚫 **В муте до {until.strftime('%H:%M %d.%m')}**"

    if next_rank:
        invites_needed = max(0, next_rank["min_invites"] - user["invites_total"])
        text += f"\n\n📈 **До {next_rank['icon']} {next_rank['name']}:** {invites_needed} приглашений"
    else:
        text += "\n\n👑 Максимальный ранг достигнут!"

    ch = get_user_channel_info(chat_id, user_id)
    buttons = []
    if ch["subscribed"]:
        text += (f"\n\n📢 Канал: подписка активна ({ch['days']} дн.), "
                 f"всего получено **+{ch['earned']}** монет")
    else:
        text += f"\n\n{_channel_promo_line()}"
        buttons.append(_channel_subscribe_button())
    buttons.append([{"type": "callback", "text": "🔙 Назад", "payload": "back_to_start"}])
    return {"text": text, "buttons": buttons}


def cmd_rank_shop(chat_id, user_id):
    user = get_user(chat_id, user_id)

    text = f"""🏆 **Магазин рангов**
💰 Баланс: **{user['balance']}** монет

Купи ранг за монеты и получи все его привилегии!"""

    buttons = []
    for rank_id, rank in RANK_SHOP.items():
        current_rank = get_rank_data(user["rank"])
        target_rank = get_rank_data(rank["rank_name"])

        if current_rank["id"] >= target_rank["id"]:
            status = "✅ Уже есть"
        elif user["balance"] < rank["price"]:
            status = f"💎 {rank['price']} (не хватает)"
        else:
            status = f"💎 {rank['price']}"

        buttons.append([{"type": "callback", "text": f"{rank['name']} — {status}", "payload": f"rank_info_{rank_id}"}])

    buttons.append([{"type": "callback", "text": "🔙 Назад", "payload": "back_to_start"}])
    return {"text": text, "buttons": buttons}


def cmd_rank_info(chat_id, user_id, rank_id):
    if rank_id not in RANK_SHOP: return with_back("❌ Ранг не найден")
    rank = RANK_SHOP[rank_id]
    user = get_user(chat_id, user_id)
    current_rank = get_rank_data(user["rank"])
    target_rank = get_rank_data(rank["rank_name"])

    text = f"""🏆 **{rank['name']}**
💰 Цена: **{rank['price']}** монет

💰 Твой баланс: **{user['balance']}** монет
{current_rank['icon']} Твой ранг: **{user['rank']}**"""

    buttons = []
    if current_rank["id"] >= target_rank["id"]:
        text += "\n\n✅ У тебя уже есть этот ранг или выше!"
        buttons.append([{"type": "callback", "text": "🔙 Назад", "payload": "rank_shop"}])
    elif user["balance"] < rank["price"]:
        text += f"\n\n❌ Недостаточно монет (нужно ещё {rank['price'] - user['balance']})"
        buttons.append([{"type": "callback", "text": "🔙 Назад", "payload": "rank_shop"}])
    else:
        buttons.append([{"type": "callback", "text": f"✅ Купить за {rank['price']}", "payload": f"buy_rank_{rank_id}"}])
        buttons.append([{"type": "callback", "text": "🔙 Назад", "payload": "rank_shop"}])

    return {"text": text, "buttons": buttons}


def cmd_buy_rank(chat_id, user_id, rank_id):
    if rank_id not in RANK_SHOP: return with_back("❌ Ранг не найден")
    rank = RANK_SHOP[rank_id]
    user = get_user(chat_id, user_id)
    current_rank = get_rank_data(user["rank"])
    target_rank = get_rank_data(rank["rank_name"])

    if current_rank["id"] >= target_rank["id"]:
        return with_back("❌ У тебя уже есть этот ранг или выше!")

    if user["balance"] < rank["price"]:
        return with_back(f"❌ Недостаточно монет! Нужно ещё {rank['price'] - user['balance']}")

    if spend(chat_id, user_id, rank["price"]):
        set_rank(chat_id, user_id, rank["rank_name"])
        check_achievements(chat_id, user_id)
        return with_back(f"✅ Ты купил ранг **{rank['rank_name']}** за {rank['price']} монет!")
    return with_back("❌ Ошибка покупки")


def cmd_quests(chat_id, user_id):
    init_daily_quests(chat_id, user_id)
    quests = get_user_quests(chat_id, user_id)
    user = get_user(chat_id, user_id)
    rank_data = get_rank_data(user["rank"])

    all_completed = all(q["completed"] for q in quests)
    claimed = user.get("quests_claimed") == 1

    text = f"""📜 **Ежедневные квесты**
🏅 Твой ранг: **{user['rank']}** (множитель x{rank_data['work_multiplier']})

"""
    buttons = []

    for i, q in enumerate(quests):
        if claimed:
            status_line = "🏆 **Награда получена**"
        elif q["completed"]:
            status_line = f"✅ **Выполнено!** ({q['progress']}/{q['target']})"
        else:
            status_line = f"⏳ В процессе: ({q['progress']}/{q['target']})"

        text += f"**{i + 1}. {q['desc']}**\n   {status_line}\n   💰 Награда: **{q['reward']}** монет\n\n"

        if not claimed and not q["completed"]:
            rank_id = rank_data["id"]
            price = QUEST_REPLACE_PRICE.get(rank_id, 50)
            buttons.append([{"type": "callback", "text": f"🔄 Заменить #{i + 1} ({price}💰)",
                             "payload": f"quest_replace_{i}"}])

    if claimed:
        text += "━━━━━━━━━━━━━━━━━━\n🏆 **Награда за все квесты уже получена!**\nНовые квесты будут завтра."
    elif all_completed:
        total_base = sum(q["reward"] for q in quests)
        final_reward = int(total_base * rank_data["work_multiplier"])
        text += f"━━━━━━━━━━━━━━━━━━\n🎁 **Все квесты выполнены!**\n💰 Награда: **{total_base}** × {rank_data['work_multiplier']} = **{final_reward}** монет"
        buttons.insert(0,
                       [{"type": "callback", "text": f"🎁 Забрать {final_reward} монет", "payload": "quest_claim_all"}])
    else:
        completed_count = sum(1 for q in quests if q["completed"])
        text += f"━━━━━━━━━━━━━━━━━━\n⏳ Выполнено: **{completed_count}/3** квестов"

    buttons.append([{"type": "callback", "text": "🔙 Назад", "payload": "back_to_start"}])
    return {"text": text, "buttons": buttons}


def cmd_quest_replace(chat_id, user_id, quest_idx):
    success, msg = replace_quest(chat_id, user_id, quest_idx)
    return with_back(msg)


def cmd_quest_claim_all(chat_id, user_id):
    success, result = claim_all_quests_reward(chat_id, user_id)
    if not success:
        return with_back(result)

    return with_back(f"""🎉 **Награда получена!**

💰 Базовая награда: **{result['total_base']}** монет
🏅 Множитель ранга: **x{result['multiplier']}**
💎 Итого: **+{result['final_reward']}** монет

✅ Выполнено квестов: **{result['completed_count']}**""")


def cmd_work_menu(chat_id, user_id):
    user = get_user(chat_id, user_id)
    rank_data = get_rank_data(user["rank"])
    rank_id = rank_data["id"]

    text = f"""💼 **Работа**
🏅 Твой ранг: **{user['rank']}** (множитель x{rank_data['work_multiplier']})

Выбери профессию:"""

    buttons = []
    for job_id, job in JOBS.items():
        pay = int(job["base_pay"] * rank_data["work_multiplier"])

        if rank_id < job["min_rank"]:
            required_rank = RANKS[job["min_rank"]]["name"]
            buttons.append(
                [{"type": "callback", "text": f"🔒 {job['name']} — нужен {required_rank}", "payload": "work_locked"}])
        else:
            buttons.append([{"type": "callback", "text": f"{job['name']} — {pay}💰", "payload": f"work_do_{job_id}"}])

    buttons.append([{"type": "callback", "text": "🔙 Назад", "payload": "back_to_start"}])
    return {"text": text, "buttons": buttons}


def cmd_work_do(chat_id, user_id, job_id):
    if job_id not in JOBS: return with_back("❌ Профессия не найдена")
    job = JOBS[job_id]
    user = get_user(chat_id, user_id)
    rank_data = get_rank_data(user["rank"])
    rank_id = rank_data["id"]

    if rank_id < job["min_rank"]:
        required_rank = RANKS[job["min_rank"]]["name"]
        return with_back(f"❌ Профессия **{job['name']}** доступна с ранга **{required_rank}**")

    now = datetime.now()
    can_work = True

    if user.get("last_work_at"):
        last_work = parse_datetime(user["last_work_at"])
        time_diff = (now - last_work).total_seconds()
        if time_diff < 3600:
            can_work = False

    if not can_work:
        return {
            "text": """❌ **Не удалось поработать**

Вы уже работали недавно. Следующая смена будет доступна через час.""",
            "buttons": [[{"type": "callback", "text": "🔙 Назад", "payload": "work_menu"}]]
        }

    multiplier = rank_data["work_multiplier"]
    if has_active_boost(chat_id, user_id, "work_x2"):
        multiplier *= 2

    pay = int(job["base_pay"] * multiplier)
    bonus = random.randint(0, int(pay * 0.5))
    total = pay + bonus

    add_balance(chat_id, user_id, total)

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""UPDATE users SET work_count = work_count + 1, last_work_at = CURRENT_TIMESTAMP
                WHERE chat_id=%s AND user_id=%s""", (str(chat_id), str(user_id)))

    update_quest_progress(chat_id, user_id, "work1", 1)
    check_achievements(chat_id, user_id)

    text = f"""✅ **Удалось поработать!**

💼 Профессия: **{job['name']}**
💰 Заработано: **{pay}** монет"""

    if bonus > 0:
        text += f"\n🎉 Бонус: **+{bonus}** монет!"
    if has_active_boost(chat_id, user_id, "work_x2"):
        text += f"\n⚡ Буст x2 активен!"

    text += f"\n\n⏳ Следующая смена через **1 час**"

    return {"text": text, "buttons": [[{"type": "callback", "text": "🔙 Назад", "payload": "work_menu"}]]}


def cmd_casino_menu(chat_id, user_id):
    user = get_user(chat_id, user_id)
    text = f"""🎰 **Казино**
💰 Баланс: **{user['balance']}** монет

🎮 Выбери игру:"""
    buttons = [
        [{"type": "callback", "text": "🎡 Рулетка (x2/x3/x5)", "payload": "casino_roulette"}],
        [{"type": "callback", "text": "🎲 Кости (x6)", "payload": "casino_dice"}],
        [{"type": "callback", "text": "🎰 Слоты (x4–x25)", "payload": "casino_slots"}],
        [{"type": "callback", "text": "✊ КНБ (x2)", "payload": "casino_knb"}],
        [{"type": "callback", "text": "🔙 Назад", "payload": "back_to_start"}]
    ]
    return {"text": text, "buttons": buttons}


def cmd_roulette(chat_id, user_id, bet):
    user = get_user(chat_id, user_id)
    if bet < CASINO["min_bet"]: return with_back(f"❌ Минимальная ставка: {CASINO['min_bet']} монет")
    if user["balance"] < bet: return with_back("❌ Недостаточно монет")

    if not spend(chat_id, user_id, bet): return with_back("❌ Недостаточно монет")
    multiplier = random.choice(CASINO["roulette_multipliers"])
    winnings = int(bet * multiplier) if multiplier > 0 else 0

    if winnings > 0:
        add_balance(chat_id, user_id, winnings)

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE users SET casino_plays = casino_plays + 1 WHERE chat_id=%s AND user_id=%s",
                        (str(chat_id), str(user_id)))

    update_quest_progress(chat_id, user_id, "casino1", 1)
    check_achievements(chat_id, user_id)

    if multiplier == 0:
        return with_back(f"🎡 **Рулетка**\n\n💸 Проигрыш: **-{bet}** монет\nПопробуй ещё раз!")
    return with_back(f"🎡 **Рулетка**\n\n🎉 Выпало x{multiplier}!\n💰 Выигрыш: **+{winnings}** монет")


def cmd_dice(chat_id, user_id, bet, guess):
    user = get_user(chat_id, user_id)
    if bet < CASINO["min_bet"]: return with_back(f"❌ Минимальная ставка: {CASINO['min_bet']} монет")
    if user["balance"] < bet: return with_back("❌ Недостаточно монет")
    if guess < 1 or guess > 6: return with_back("❌ Число должно быть от 1 до 6")

    if not spend(chat_id, user_id, bet): return with_back("❌ Недостаточно монет")
    dice = random.randint(1, 6)

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE users SET casino_plays = casino_plays + 1 WHERE chat_id=%s AND user_id=%s",
                        (str(chat_id), str(user_id)))

    update_quest_progress(chat_id, user_id, "casino1", 1)
    check_achievements(chat_id, user_id)

    if dice == guess:
        winnings = int(bet * CASINO["dice_multiplier"])
        add_balance(chat_id, user_id, winnings)
        return with_back(
            f"🎲 **Кости**\n\n🎲 Выпало: **{dice}**\n✅ Твоя догадка: **{guess}**\n🎉 УГАДАЛ! Выигрыш: **+{winnings}** монет (x{CASINO['dice_multiplier']})")
    else:
        return with_back(
            f"🎲 **Кости**\n\n🎲 Выпало: **{dice}**\n❌ Твоя догадка: **{guess}**\n💸 Проигрыш: **-{bet}** монет")


def cmd_pets(chat_id, user_id):
    user = get_user(chat_id, user_id)
    pets = get_user_pets(chat_id, user_id)

    text = f"""🐾 **Питомцы**
💰 Баланс: **{user['balance']}** монет

"""
    if pets:
        text += "**Твои питомцы:**\n"
        for pet in pets:
            pet_data = PETS[pet["pet_type"]]
            last_fed = parse_datetime(pet["last_fed"])
            hours = int((datetime.now() - last_fed).total_seconds() / 3600) if last_fed else 0
            level = pet.get("level") or 1
            xp = pet.get("xp") or 0
            mult = pet_level_multiplier(level)
            income_per_hour = int(pet_data["income_per_hour"] * mult)
            income = int(income_per_hour * min(hours, 24))
            text += f"\n{pet_data['name']} **{pet['name'] or 'Без имени'}**\n"
            if level >= PET_LEVELS["max_level"]:
                text += f"   🏆 Ур. **{level}** (максимум) | доход ×{mult:.2f}\n"
            else:
                text += f"   ⭐ Ур. **{level}** | XP **{xp}/{pet_xp_needed(level)}** | доход ×{mult:.2f}\n"
            text += f"   💰 Доход/час: **{income_per_hour}** | Накоплено: **{income}**\n"
            text += f"   🍖 Покормить: **{pet_data['feed_cost']}** монет (+{PET_LEVELS['feed_xp']} XP)"
    else:
        text += "У тебя пока нет питомцев.\n"

    text += "\n\n**Магазин питомцев:**"
    for pet_id, pet in PETS.items():
        owned = any(p["pet_type"] == pet_id for p in pets)
        status = "✅" if owned else f"💎 {pet['price']}"
        text += f"\n{pet['name']} — {status} (доход {pet['income_per_hour']}/час)"

    buttons = []
    for pet_id, pet in PETS.items():
        owned = any(p["pet_type"] == pet_id for p in pets)
        if not owned:
            buttons.append([{"type": "callback", "text": f"🛒 Купить {pet['name']}", "payload": f"pet_buy_{pet_id}"}])
        else:
            buttons.append(
                [{"type": "callback", "text": f"🍖 Покормить {pet['name']}", "payload": f"pet_feed_{pet_id}"}])
    buttons.append([{"type": "callback", "text": "💰 Собрать доход", "payload": "pets_collect"}])
    buttons.append([{"type": "callback", "text": "🔙 Назад", "payload": "back_to_start"}])

    return {"text": text, "buttons": buttons}


def cmd_pet_buy(chat_id, user_id, pet_type):
    return with_back(f"📝 Напиши: `/купить_питомца {pet_type} <имя>`\nПример: `/купить_питомца {pet_type} Барсик`")


def cmd_pet_feed(chat_id, user_id, pet_type):
    success, msg = feed_pet(chat_id, user_id, pet_type)
    if success:
        update_quest_progress(chat_id, user_id, "feed1", 1)
        new_achs = check_achievements(chat_id, user_id)
        extra = ""
        if new_achs:
            extra = "\n\n" + "\n\n".join(_achievement_lines(new_achs))
        return with_back(f"✅ {msg}{extra}")
    return with_back(f"❌ {msg}")


def cmd_pets_collect(chat_id, user_id):
    income = collect_pet_income(chat_id, user_id)
    if income == 0: return with_back("💤 Пока что дохода нет. Покорми питомцев!")
    return with_back(f"💰 Собрано: **+{income}** монет от питомцев!")


def cmd_boosts(chat_id, user_id):
    user = get_user(chat_id, user_id)
    active_boosts = get_user_boosts(chat_id, user_id)
    # старые записи о снятых бустах (например, casino_x2) не показываем
    active_boosts = {bid: end for bid, end in active_boosts.items() if bid in BOOSTS}

    text = f"""⚡ **Бусты**
💰 Баланс: **{user['balance']}** монет

"""
    if active_boosts:
        text += "**Активные бусты:**\n"
        for boost_id, end_time in active_boosts.items():
            boost = BOOSTS[boost_id]
            ends = parse_datetime(end_time)
            hours_left = int((ends - datetime.now()).total_seconds() / 3600) + 1
            text += f"• {boost['name']} — ещё **{hours_left}ч**\n"
        text += "\n"

    text += "**Магазин бустов:**\n"
    for boost_id, boost in BOOSTS.items():
        text += f"• {boost['name']} — **{boost['price']}**💰 на **{boost['duration_hours']}ч**\n"
    text += "\nБусты действуют одновременно и не заменяют друг друга."

    buttons = []
    for boost_id, boost in BOOSTS.items():
        buttons.append(
            [{"type": "callback", "text": f"{boost['name']} — {boost['price']}💰 ({boost['duration_hours']}ч)",
              "payload": f"boost_buy_{boost_id}"}])
    buttons.append([{"type": "callback", "text": "🔙 Назад", "payload": "back_to_start"}])

    return {"text": text, "buttons": buttons}


def cmd_boost_buy(chat_id, user_id, boost_id):
    if boost_id not in BOOSTS: return with_back("❌ Буст не найден")
    boost = BOOSTS[boost_id]
    user = get_user(chat_id, user_id)

    if user["balance"] < boost["price"]:
        return with_back(f"❌ Нужно {boost['price']} монет")

    if not spend(chat_id, user_id, boost["price"]):
        return with_back("❌ Ошибка списания")

    add_boost(chat_id, user_id, boost_id, boost["duration_hours"])
    update_quest_progress(chat_id, user_id, "boost1", 1)
    check_achievements(chat_id, user_id)

    return with_back(f"✅ Куплен буст **{boost['name']}** на **{boost['duration_hours']}ч**!")


def cmd_gift(chat_id, user_id, target_id, amount):
    user = get_user(chat_id, user_id)
    target = get_user(chat_id, target_id)

    if not target: return with_back("❌ Получатель не найден")
    if str(target_id) == str(user_id): return with_back("❌ Нельзя дарить себе")
    try:
        amount = int(amount)
    except:
        return with_back("❌ Сумма должна быть числом")
    if amount <= 0: return with_back("❌ Сумма должна быть положительной")
    if user["balance"] < amount: return with_back("❌ Недостаточно монет")

    spend(chat_id, user_id, amount)
    add_balance(chat_id, target_id, amount)

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE users SET gifts_sent = gifts_sent + 1 WHERE chat_id=%s AND user_id=%s",
                        (str(chat_id), str(user_id)))

    update_quest_progress(chat_id, user_id, "gift1", 1)
    check_achievements(chat_id, user_id)
    return with_back(f"🎁 Ты подарил **{amount}** монет пользователю **{get_user_name(target)}**!")


def cmd_gift_reply(chat_id, user_id, reply_message_id, amount):
    """Подарок в ответ на сообщение: получатель определяется по автору сообщения."""
    target_id = get_message_author(chat_id, reply_message_id)
    if not target_id:
        return with_back("❌ Не удалось найти автора сообщения")
    return cmd_gift(chat_id, user_id, target_id, amount)


def cmd_top(chat_id, user_id):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT user_id, username, balance FROM users 
                WHERE chat_id=%s ORDER BY balance DESC LIMIT 10""", (str(chat_id),))
            top_balance = cur.fetchall()

            cur.execute("""SELECT user_id, username, invites_total FROM users 
                WHERE chat_id=%s ORDER BY invites_total DESC LIMIT 10""", (str(chat_id),))
            top_invites = cur.fetchall()

            cur.execute("""SELECT user_id, username, streak FROM users 
                WHERE chat_id=%s ORDER BY streak DESC LIMIT 10""", (str(chat_id),))
            top_streak = cur.fetchall()

            cur.execute("""SELECT user_id, username, work_count FROM users 
                WHERE chat_id=%s ORDER BY work_count DESC LIMIT 10""", (str(chat_id),))
            top_workers = cur.fetchall()

    text = "🏆 **ТОП-10 ЧАТА**\n\n"

    text += "💰 **Богачи:**\n"
    for i, u in enumerate(top_balance, 1):
        text += f"{i}. {get_user_name(u)} — **{u['balance']}** 💰\n"

    text += "\n🤝 **Рекрутеры:**\n"
    for i, u in enumerate(top_invites[:5], 1):
        text += f"{i}. {get_user_name(u)} — **{u['invites_total']}** друзей\n"

    text += "\n🔥 **Серия входов:**\n"
    for i, u in enumerate(top_streak[:5], 1):
        text += f"{i}. {get_user_name(u)} — **{u['streak'] or 0}** дней\n"

    text += "\n💼 **Трудоголики:**\n"
    for i, u in enumerate(top_workers[:5], 1):
        text += f"{i}. {get_user_name(u)} — **{u['work_count'] or 0}** смен\n"

    return {"text": text, "buttons": [[{"type": "callback", "text": "📅 Топ недели", "payload": "top_week"}],
                                      [{"type": "callback", "text": "🔙 Назад", "payload": "back_to_start"}]]}


def cmd_top_week(chat_id, user_id):
    """Недельный лидерборд активности: сообщения с понедельника; №1 — «Король чата недели»."""
    today = datetime.now().date()
    monday = (today - timedelta(days=today.weekday())).isoformat()
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT user_id, username, week_messages FROM users
                WHERE chat_id=%s AND week_start=%s AND week_messages > 0
                ORDER BY week_messages DESC LIMIT 10""", (str(chat_id), monday))
            top = cur.fetchall()

    buttons = [[{"type": "callback", "text": "🔙 Назад", "payload": "back_to_start"}]]
    if not top:
        return {"text": "📅 **Топ недели**\n\nНа этой неделе ещё никто не писал — стань первым!",
                "buttons": buttons}

    text = "📅 **ТОП НЕДЕЛИ** (сообщения с понедельника)\n\n"
    for i, u in enumerate(top, 1):
        crown = " 👑" if i == 1 else ""
        text += f"{i}. {get_user_name(u)} — **{u['week_messages']}** сообщ.{crown}\n"
    text += f"\n👑 Король чата недели: **{get_user_name(top[0])}**"
    return {"text": text, "buttons": buttons}


def cmd_achievements(chat_id, user_id):
    user = get_user(chat_id, user_id)
    unlocked = set((user["achievements"] or "").split(",")) - {""}

    text = f"🏆 **Достижения** ({len(unlocked)}/{len(ACHIEVEMENTS)})\n\n"
    for key, ach in ACHIEVEMENTS.items():
        status = "✅" if key in unlocked else "⬜"
        text += f"{status} {ach['icon']} **{ach['name']}** — {ach['desc']} ({ach['reward']}💰)\n"

    return {"text": text, "buttons": [[{"type": "callback", "text": "🔙 Назад", "payload": "back_to_start"}]]}


# ===== 📖 Помощь: меню тем с кнопками =====
# Каждая тема — отдельный экран (payload «help_<тема>»), чтобы текст не упирался
# в лимит MAX (4000 символов) и игрок видел только то, что ему нужно.
HELP_MOD_PERMS = ("warn", "ban", "clean_messages", "pin_msg", "title_creator",
                  "stats", "edit_chat_title", "announce", "chat_admins", "assign_roles")


def _help_nav_buttons():
    """Кнопки навигации экрана темы: назад к списку тем и в главное меню."""
    return [
        [{"type": "callback", "text": "◀️ К темам", "payload": "help"}],
        [{"type": "callback", "text": "🔙 Назад", "payload": "back_to_start"}],
    ]


def cmd_help(chat_id, user_id):
    """Главное меню помощи: темы кнопками (тексты тем — cmd_help_topic)."""
    buttons = [
        [{"type": "callback", "text": "💰 Заработок", "payload": "help_earn"}],
        [{"type": "callback", "text": "🎮 Команды", "payload": "help_commands"}],
        [{"type": "callback", "text": "🎲 Развлечения и казино", "payload": "help_games"}],
        [{"type": "callback", "text": "🤗 РП и семья", "payload": "help_rp"}],
    ]
    if any(has_perm(chat_id, user_id, p) for p in HELP_MOD_PERMS):
        buttons.append([{"type": "callback", "text": "🛡 Модерация", "payload": "help_mod"}])
    if is_bot_owner(user_id, chat_id):
        buttons.append([{"type": "callback", "text": "👑 Владелец", "payload": "help_owner"}])
    buttons.append([{"type": "callback", "text": "🔙 Назад", "payload": "back_to_start"}])
    text = ("📖 **Помощь**\n\n"
            "Выбери тему — покажу команды и подсказки:")
    return {"text": text, "buttons": buttons}


def _help_mod_text(chat_id, user_id):
    """Текст темы «Модерация» — только блоки, доступные по правам игрока."""
    blocks = []
    if has_perm(chat_id, user_id, "warn"):
        blocks.append("""👮 **Модератор:**
• Ответ + `/мут` или `/мут <ID> <часы>` — мут (максимум по рангу)
• Ответ + `/размут` или `/размут <ID>` — снять мут
• Ответ + `/варн [причина]` или `/варн <ID> [причина]` — предупреждение (3 варна → мут на час)
• `/варны <ID>` или ответ + `/варны` — история предупреждений
• Ответ + `/удалить` — удалить сообщение""")
    if has_perm(chat_id, user_id, "ban"):
        blocks.append("""• Ответ + `/бан` — удалить из чата с запретом возврата
• Ответ + `/разбан` или `/разбан <ID>` — сбросить страйки и получить подсказку (сам разбан — в настройках чата MAX)
• `/снять_варн <ID>` или ответ + `/снять_варн` — снять предупреждение""")
    if has_perm(chat_id, user_id, "clean_messages"):
        blocks.append("""• `/очистить <ID> [N]` или ответ + `/очистить [N]` — удалить N сообщений (до 50)
• `/стопслово <слово>` (`слово*` — по началу) • `/разстопслово <слово>` • `/стопслова`
• `/журнал [N]` — последние действия модерации""")
    if has_perm(chat_id, user_id, "pin_msg"):
        blocks.append("""• Ответ + `/закрепить` — закрепить сообщение • `/открепить` — открепить""")
    if has_perm(chat_id, user_id, "title_creator"):
        blocks.append("""• `/титул <текст>` — свой титул (`/титул сбросить` — убрать)""")
    if has_perm(chat_id, user_id, "stats"):
        blocks.append("""• `/статистика` — статистика чата""")
    if has_perm(chat_id, user_id, "edit_chat_title"):
        blocks.append("""• `/название <текст>` • `/описание <текст>` (`/описание сбросить` — очистить) • `/аватар <url>` — изменить чат""")
    if has_perm(chat_id, user_id, "announce"):
        blocks.append("""• `/объявление <текст>` — объявление от имени бота с закреплением""")
    if has_perm(chat_id, user_id, "chat_admins"):
        blocks.append("""• `/админ <ID>` или ответ + `/админ` — назначить администратора MAX
• `/снять_админа <ID>` или ответ + `/снять_админа` — снять администратора MAX""")
    if has_perm(chat_id, user_id, "assign_roles"):
        blocks.append("""• `/назначить <ID> <роль>` или ответ + `/назначить <роль>` — назначить роль""")
    if not blocks:
        return None
    return "🛡 **Модерация**\n\n" + "\n".join(blocks) + """

🛡 **Антиспам:** флуд, повторы, спам-текст и ссылки новичков удаляются
автоматически; со 2-го нарушения мут (10 мин → 1 ч → 6 ч → 24 ч),
за злостный спам — удаление из чата."""


def cmd_help_topic(chat_id, user_id, topic):
    """Экран темы помощи. topic — payload кнопки меню (help_earn, help_commands, ...)."""
    if topic == "help_earn":
        user = get_user(chat_id, user_id)
        rank_data = get_rank_data(user["rank"])
        rank_bonus = ECONOMY.get('invite_royalty_per_rank', 0) * rank_data['id']
        invite_line = f"🤝 Приглашения: **+{ECONOMY['invite_coins']}** монет"
        if rank_bonus:
            invite_line += f" + **+{rank_bonus}** бонус за ранг ({rank_data['icon']} {rank_data['name']})"
        text = f"""💰 **Заработок монет**

• 💬 Сообщения: **+{ECONOMY['message_coins']}** монета (лимит {ANTIFARM['daily_message_limit']}/день)
• 🔥 Золотой час ({GOLDEN_HOUR['start']}:00–{GOLDEN_HOUR['end']}:00): ×{GOLDEN_HOUR['multiplier']} за сообщения
• 🔑 Кодовое слово: напиши его первым и получи **+{SECRET_WORD['reward']}** монет (подписчикам канала ×{CHANNEL_PROMO.get('secret_word_bonus_mult', 2)})
• 💸 Счастливая монетка: бонус за сообщение
• 📢 Канал: **+{CHANNEL_WELCOME_BONUS}** сразу и **+{CHANNEL_BONUS}/день** (растёт со стажем) + розыгрыш **{CHANNEL_PROMO.get('weekly_draw_prize', 5000)}** монет
• {invite_line}
• 💼 Работа: 30–250 • 📜 Квесты: 50–400 (×ранг)
• 🎰 Казино • 🐾 Питомцы • 🏅 Бонус ранга • 🔥 Серия входов • ⚡ Бусты • 🏆 Магазин рангов"""
    elif topic == "help_commands":
        text = """🎮 **Команды**

• `/старт` — главное меню
• `/профиль` — профиль и брак
• `/работа` — заработок
• `/квесты` — ежедневные задания
• `/топ` • `/топ недели` — рейтинги
• `/достижения` — твои ачивки
• `/подарок <ID> <сумма>` — подарить (или ответ + `/подарок <сумма>`)
• `/кто <ник>` — найти игрока (или ответ + `/кто`)
• `/канал` — подписка • `/инфо` — о боте
• `/купить_питомца <тип> <имя>` — питомец
• `/питомцы` • `/бусты` • `/магазин_рангов` • `/казино`"""
    elif topic == "help_games":
        text = """🎲 **Развлечения и казино**

🎰 **Казино** (`/казино` или кнопка «Казино» в `/старт`):
• `/рулетка` — множители x2/x3/x5
• `/кости` — угадай число 1–6 (x6)
• `/слоты` — x4–x25
• `/кнб` — камень-ножницы-бумага (x2)

🎲 **Другие игры:**
• `/дуэль <ставка>` — дуэль 1 на 1
• `/викторина` — вопрос с вариантами
• `/угадай` — число 1–100
• `/предсказание` — предсказание дня"""
    elif topic == "help_rp":
        text = """🤗 **РП и семья**

**РП-команды** (ответь на сообщение или укажи ID):
• добрые: `/обнять`, `/поцеловать`, `/погладить`, `/пощекотать`, `/дать_пять`, `/подружиться`
• задиристые: `/ударить`, `/пнуть`, `/укусить`, `/кинуть_снежок`

💍 **Семья:**
• `/брак` — твой брак; `/брак <ID>` или ответ + `/брак` — предложение
• `/развод` — развестись"""
    elif topic == "help_mod":
        text = _help_mod_text(chat_id, user_id)
        if text is None:
            return with_back("❌ Нет прав")
    elif topic == "help_owner":
        if not is_bot_owner(user_id, chat_id):
            return with_back("❌ Нет прав")
        text = """👑 **Владелец:**

• `/передать_владельца <ID>` или ответ — передать права владельца
• `/выдать <ID> <сумма>` или ответ + `/выдать <сумма>` — выдать монеты
• `/забрать <ID> <сумма>` или ответ + `/забрать <сумма>` — забрать монеты
• Владельцу доступны все права модерации (тема «🛡 Модерация»)"""
    else:
        return with_back("❓ Неизвестная тема")
    return {"text": text, "buttons": _help_nav_buttons()}


def cmd_reply_mute(chat_id, moderator_id, reply_message_id):
    if not has_perm(chat_id, moderator_id, "mute_1h"):
        return "❌ Нет прав!"
    target_id = get_message_author(chat_id, reply_message_id)
    if not target_id: return "❌ Не удалось найти автора сообщения"
    err = mod_check(chat_id, moderator_id, "mute_1h", target_id)
    if err: return err
    target_user = get_user(chat_id, target_id)
    if not target_user: return "❌ Пользователь не найден"
    until = set_mute(chat_id, target_id, 1)
    antispam.invalidate(chat_id, target_id)
    antispam.mark_muted(chat_id, target_id, until, get_user_name(target_user))
    log_mod_action(chat_id, moderator_id, "mute", target_id, "1 ч")
    moderator = get_user(chat_id, moderator_id)
    return {
        "text": f"🚫 **{get_user_name(target_user)}** получил мут на **1 час** (до {until.strftime('%H:%M')}).\n👮 Модератор: **{get_user_name(moderator)}**",
        "target_id": target_id,
        "target_name": get_user_name(target_user)
    }


def cmd_mute(chat_id, user_id, target_id, hours_str):
    if not has_perm(chat_id, user_id, "mute_1h"): return "❌ Нет прав!"
    try:
        hours = int(str(hours_str).lower().replace('h', '').replace('ч', '').replace('д', '').replace('с', '').strip())
    except:
        return "❌ Формат: `/мут <ID> <часы>`"
    if hours < 1:
        return "❌ Минимум 1 час"
    max_hours = max_mute_hours(chat_id, user_id)
    if hours > max_hours:
        return f"❌ Максимум {fmt_mute_hours(max_hours)} для твоего ранга"
    err = mod_check(chat_id, user_id, "mute_1h", target_id)
    if err: return err
    target_user = get_user(chat_id, target_id)
    if not target_user: return "❌ Пользователь не найден"
    until = set_mute(chat_id, target_id, hours)
    antispam.invalidate(chat_id, target_id)
    antispam.mark_muted(chat_id, target_id, until, get_user_name(target_user))
    log_mod_action(chat_id, user_id, "mute", target_id, fmt_mute_hours(hours))
    return f"🚫 **{get_user_name(target_user)}** в муте до **{until.strftime('%H:%M %d.%m')}** ({fmt_mute_hours(hours)})"


def cmd_unmute(chat_id, user_id, target_id):
    if not has_perm(chat_id, user_id, "mute_1h"): return "❌ Нет прав!"
    err = mod_check(chat_id, user_id, "mute_1h", target_id)
    if err: return err
    target_user = get_user(chat_id, target_id)
    remove_mute(chat_id, target_id)
    reset_spam_strikes(chat_id, target_id)
    antispam.invalidate(chat_id, target_id)
    if target_user:
        log_mod_action(chat_id, user_id, "unmute", target_id)
        return f"✅ **{get_user_name(target_user)}** размучен."
    return "❌ Пользователь не найден"


# ===== ⚠️ Варны, удаление сообщений, закреп, очистка, стоп-слова, журнал =====

def cmd_warn(chat_id, moderator_id, target_id, reason=""):
    err = mod_check(chat_id, moderator_id, "warn", target_id)
    if err: return err
    target = get_user(chat_id, target_id)
    if not target: return "❌ Пользователь не найден"
    reason = (reason or "").strip()[:200]
    count = add_warn(chat_id, target_id, moderator_id, reason)
    log_mod_action(chat_id, moderator_id, "warn", target_id, reason)
    moderator = get_user(chat_id, moderator_id)
    limit = MODERATION["warn_automute"]
    text = f"⚠️ **{get_user_name(target)}** получил предупреждение (**{count}/{limit}**)."
    if reason:
        text += f"\n📝 Причина: {reason}"
    text += f"\n👮 Модератор: **{get_user_name(moderator)}**"
    if count >= limit:
        hours = MODERATION["warn_automute_hours"]
        until = set_mute(chat_id, target_id, hours)
        antispam.invalidate(chat_id, target_id)
        antispam.mark_muted(chat_id, target_id, until, get_user_name(target))
        clear_active_warns(chat_id, target_id)
        text += (f"\n\n🚫 Лимит предупреждений исчерпан — автомул на **{fmt_mute_hours(hours)}** "
                 f"(до {until.strftime('%H:%M %d.%m')}).")
    return text


def cmd_warns(chat_id, requester_id, target_id):
    if not has_perm(chat_id, requester_id, "warn"):
        return "❌ Нет прав!"
    target = get_user(chat_id, target_id)
    if not target: return "❌ Пользователь не найден"
    warns = get_active_warns(chat_id, target_id)
    if not warns:
        return f"✅ У **{get_user_name(target)}** нет активных предупреждений."
    text = f"⚠️ **Предупреждения {get_user_name(target)}** (активных: {len(warns)}):\n"
    for i, w in enumerate(warns[:10], 1):
        mod = get_user(chat_id, w.get("moderator_id")) if w.get("moderator_id") else None
        when = w["created_at"].strftime("%d.%m %H:%M") if w.get("created_at") else ""
        mod_name = get_user_name(mod) if mod else f"ID:{w.get('moderator_id')}"
        text += f"{i}. {when} — {w.get('reason') or 'без причины'} (👮 {mod_name})\n"
    return text


def cmd_unwarn(chat_id, moderator_id, target_id):
    err = mod_check(chat_id, moderator_id, "unwarn", target_id)
    if err: return err
    target = get_user(chat_id, target_id)
    if not target: return "❌ Пользователь не найден"
    if not remove_active_warn(chat_id, target_id):
        return f"❌ У **{get_user_name(target)}** нет активных предупреждений."
    log_mod_action(chat_id, moderator_id, "unwarn", target_id)
    left = count_active_warns(chat_id, target_id)
    return f"✅ Снято предупреждение с **{get_user_name(target)}**. Осталось активных: **{left}**."


def cmd_delete_message(chat_id, moderator_id, reply_mid):
    """Проверка прав на удаление сообщения. Возвращает dict {mid, target_id, text} или текст ошибки."""
    err = mod_check(chat_id, moderator_id, "delete_msg")
    if err: return err
    author_id = get_message_author(chat_id, reply_mid)
    if author_id:
        err = _hierarchy_error(chat_id, moderator_id, author_id)
        if err: return err
    log_mod_action(chat_id, moderator_id, "delete_msg", author_id)
    author = get_user(chat_id, author_id) if author_id else None
    name = get_user_name(author) if author else "участника"
    return {"mid": reply_mid, "target_id": author_id, "text": f"🗑 Сообщение {name} удалено."}


def cmd_pin(chat_id, moderator_id, reply_mid):
    """Проверка прав на закрепление. Возвращает dict {mid, text} или текст ошибки."""
    err = mod_check(chat_id, moderator_id, "pin_msg")
    if err: return err
    log_mod_action(chat_id, moderator_id, "pin", None, reply_mid)
    return {"mid": reply_mid, "text": "📌 Сообщение закреплено."}


def cmd_unpin(chat_id, moderator_id):
    """Проверка прав на открепление. Возвращает текст ошибки или None."""
    err = mod_check(chat_id, moderator_id, "pin_msg")
    if err: return err
    log_mod_action(chat_id, moderator_id, "unpin")
    return None


def cmd_clean_user(chat_id, moderator_id, target_id, limit):
    """Проверка прав на массовое удаление сообщений. Возвращает dict или текст ошибки."""
    err = mod_check(chat_id, moderator_id, "clean_messages", target_id)
    if err: return err
    target = get_user(chat_id, target_id)
    if not target: return "❌ Пользователь не найден"
    try:
        limit = int(limit)
    except Exception:
        limit = MODERATION["clean_default"]
    limit = max(1, min(limit, MODERATION["clean_max"]))
    log_mod_action(chat_id, moderator_id, "clean", target_id, f"до {limit} сообщений")
    name = get_user_name(target)
    return {"target_id": target_id, "limit": limit,
            "text": f"🧹 Удаляю последние сообщения **{name}** (до {limit})…",
            "announce": f"🧹 Очистка сообщений **{name}**: удалено {{deleted}}."}


def cmd_stopword_add(chat_id, user_id, word):
    err = mod_check(chat_id, user_id, "stopwords")
    if err: return err
    word = (word or "").strip().lower()
    if len(word) < 2:
        return "❌ Формат: `/стопслово <слово>` (от 2 символов; `слово*` — по началу слова)"
    if len(word) > 40:
        return "❌ Слишком длинное слово (до 40 символов)"
    if not add_stopword(chat_id, word, user_id):
        return f"❌ Слово «{word}» уже в списке."
    log_mod_action(chat_id, user_id, "stopword_add", None, word)
    return f"✅ Слово «{word}» запрещено в этом чате."


def cmd_stopword_remove(chat_id, user_id, word):
    err = mod_check(chat_id, user_id, "stopwords")
    if err: return err
    word = (word or "").strip().lower()
    if not word:
        return "❌ Формат: `/разстопслово <слово>`"
    if not remove_stopword(chat_id, word):
        return f"❌ Слова «{word}» нет в списке."
    log_mod_action(chat_id, user_id, "stopword_remove", None, word)
    return f"✅ Слово «{word}» снова разрешено."


def cmd_stopwords_list(chat_id, user_id):
    if not has_perm(chat_id, user_id, "stopwords"):
        return "❌ Нет прав!"
    words = get_stopwords(chat_id)
    if not words:
        return "📄 Запрещённых слов в этом чате нет."
    return "🚫 **Запрещённые слова:**\n" + ", ".join(words)


def cmd_journal(chat_id, user_id, n_str=None):
    if not has_perm(chat_id, user_id, "journal"):
        return "❌ Нет прав!"
    limit = MODERATION["journal_default"]
    if n_str:
        try:
            limit = max(1, min(int(n_str), MODERATION["journal_max"]))
        except Exception:
            pass
    rows = get_mod_journal(chat_id, limit)
    if not rows:
        return "📜 Журнал действий модерации пуст."
    text = "📜 **Журнал действий модерации:**\n"
    for row in rows:
        when = row["created_at"].strftime("%d.%m %H:%M") if row.get("created_at") else ""
        actor = get_user(chat_id, row["actor_id"]) if row.get("actor_id") else None
        target = get_user(chat_id, row["target_id"]) if row.get("target_id") else None
        label = MOD_ACTION_LABELS.get(row["action"], row["action"])
        line = f"• {when} — **{get_user_name(actor)}** → {label}"
        if target:
            line += f" ({get_user_name(target)})"
        if row.get("amount"):
            line += f" — {row['amount']} монет"
        if row.get("details"):
            line += f" — {row['details'][:80]}"
        text += line + "\n"
    return text


def cmd_give_coins(chat_id, user_id, target_id, amount_str):
    """Выдача монет — только владельцу бота. Возвращает текст ответа (без отправки)."""
    if not is_bot_owner(user_id, chat_id):
        return "❌ Только владелец!"
    try:
        amount = int(amount_str)
    except Exception:
        return "❌ Формат: `/выдать <ID> <сумма>` или ответь на сообщение + `/выдать <сумма>`"
    if amount <= 0:
        return "❌ Сумма должна быть больше 0"
    if not get_user(chat_id, target_id):
        return "❌ Пользователь не найден"
    add_balance(chat_id, target_id, amount)
    log_mod_action(chat_id, user_id, "give_coins", target_id, "", amount)
    target = get_user(chat_id, target_id)
    return f"✅ **{get_user_name(target)}** получил **{amount}** монет"


def cmd_who_is(chat_id, query):
    query = query.strip()
    if query.isdigit():
        user = get_user(chat_id, query)
        if user:
            rank_data = get_rank_data(user['rank'])
            return f"""🔍 **Найден по ID!**
👤 {get_user_name(user)}
🆔 `{user['user_id']}`
{rank_data['icon']} {user['rank']}
💰 {user['balance']} монет
🤝 {user['invites_total']} приглашений"""
        return f"❌ ID {query} не найден"

    query_normalized = query.lower().replace('ё', 'е').replace('й', 'и')
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM users WHERE chat_id=%s", (str(chat_id),))
            all_users = cur.fetchall()

    matches = [u for u in all_users if
               query_normalized in (u.get('username') or '').lower().replace('ё', 'е').replace('й', 'и')]

    if not matches:
        return f"❌ **{query}** не найден\n\n📊 Всего в базе: **{len(all_users)}**"

    if len(matches) == 1:
        u = matches[0]
        rank_data = get_rank_data(u['rank'])
        return f"""🔍 **Найден!**
👤 {get_user_name(u)}
🆔 `{u['user_id']}`
{rank_data['icon']} {u['rank']}
💰 {u['balance']} монет
🤝 {u['invites_total']} приглашений"""

    text = f"🔍 **Найдено {len(matches)}:**\n\n"
    for i, u in enumerate(matches[:10], 1):
        text += f"{i}. **{get_user_name(u)}** (ID: `{u['user_id']}`)\n"
    return text


def cmd_who_reply(chat_id, reply_message_id):
    target_id = get_message_author(chat_id, reply_message_id)
    if not target_id:
        return "❌ Не удалось найти автора сообщения"
    user = get_user(chat_id, target_id)
    if not user:
        return "❌ Пользователь не найден"
    rank_data = get_rank_data(user['rank'])
    return f"""🔍 **Найден!**
👤 {get_user_name(user)}
🆔 `{user['user_id']}`
{rank_data['icon']} {user['rank']}
💰 {user['balance']} монет
🤝 {user['invites_total']} приглашений"""


def cmd_reply_ban(chat_id, moderator_id, reply_message_id):
    if not has_perm(chat_id, moderator_id, "ban"):
        return "❌ Нет прав!"
    target_id = get_message_author(chat_id, reply_message_id)
    if not target_id:
        return "❌ Не удалось найти автора сообщения"
    return cmd_ban(chat_id, moderator_id, target_id)


def cmd_ban(chat_id, moderator_id, target_id):
    err = mod_check(chat_id, moderator_id, "ban", target_id)
    if err: return err
    target_user = get_user(chat_id, target_id)
    moderator = get_user(chat_id, moderator_id)
    name = get_user_name(target_user) if target_user else f"ID:{target_id}"
    log_mod_action(chat_id, moderator_id, "ban", target_id)
    return {
        "text": f"⛔ **{name}** забанен в чате — удалён и не сможет вернуться.\n👮 Модератор: **{get_user_name(moderator)}**",
        "target_id": target_id,
        "target_name": name,
    }


def cmd_unban(chat_id, moderator_id, target_id):
    """Разбан: MAX с 30.09.2026 удалил метод POST /chats/{chatId}/members
    (добавление участника), поэтому API-вызова нет — сбрасываем страйки,
    пишем в журнал и даём модератору подсказку про настройки чата MAX."""
    err = mod_check(chat_id, moderator_id, "ban")
    if err: return err
    target_user = get_user(chat_id, target_id)
    moderator = get_user(chat_id, moderator_id)
    name = get_user_name(target_user) if target_user else f"ID:{target_id}"
    reset_spam_strikes(chat_id, target_id)
    log_mod_action(chat_id, moderator_id, "unban", target_id)
    return (
        f"⚠️ **{name}** — автоматически вернуть в чат нельзя: "
        f"**снимите блокировку в настройках чата MAX** "
        f"(профиль чата → «Заблокированные участники» → разблокировать).\n"
        f"🧹 Страйки за спам сброшены, действие записано в журнал.\n"
        f"👮 Модератор: **{get_user_name(moderator)}**"
    )


def cmd_reply_unban(chat_id, moderator_id, reply_message_id):
    if not has_perm(chat_id, moderator_id, "ban"):
        return "❌ Нет прав!"
    target_id = get_message_author(chat_id, reply_message_id)
    if not target_id:
        return "❌ Не удалось найти автора сообщения"
    return cmd_unban(chat_id, moderator_id, target_id)


def cmd_my_rank(chat_id, user_id):
    user = get_user(chat_id, user_id)
    if not user: return with_back("❌ Пользователь не найден")
    rank_data = get_rank_data(user["rank"])
    idx = rank_data["id"]
    invites = user["invites_total"] or 0
    total = len(RANKS)

    text = (f"🏅 **Мой ранг**\n\n{rank_data['icon']} Текущий ранг: **{rank_data['name']}** "
            f"({idx + 1} из {total})\n🤝 Приглашений: **{invites}**\n")

    if idx < total - 1:
        nxt = RANKS[idx + 1]
        need = max(0, nxt["min_invites"] - invites)
        span = max(1, nxt["min_invites"] - rank_data["min_invites"])
        done = min(span, max(0, invites - rank_data["min_invites"]))
        pct = int(done * 100 / span)
        filled = max(0, min(10, int(round(done * 10 / span))))
        # Эмодзи-квадраты вместо «▰/▱» — те символы в клиенте MAX не отображаются
        bar = "🟩" * filled + "⬜" * (10 - filled)
        text += (f"\n📈 До следующего ранга {nxt['icon']} **{nxt['name']}**:\n"
                 f"{bar} {pct}%\nОсталось пригласить: **{need}** (нужно {nxt['min_invites']})\n"
                 f"🎁 Бонусы ранга: +{nxt['daily_coins']} монет/день, множитель работы x{nxt['work_multiplier']}")
    else:
        text += "\n👑 Это максимальный ранг!"

    text += "\n\n🪜 **Карьерная лестница:**\n"
    for r in RANKS:
        mark = "✅" if r["id"] < idx else ("👉" if r["id"] == idx else "🔒")
        text += f"{mark} {r['icon']} {r['name']} — {r['min_invites']} пригл.\n"

    return {"text": text, "buttons": [[{"type": "callback", "text": "🔙 Назад", "payload": "back_to_start"}]]}


def cmd_channel_bonus(chat_id, user_id):
    user = get_user(chat_id, user_id)
    if not user:
        return with_back("❌ Пользователь не найден")
    first_time = subscribe_channel(chat_id, user_id)
    if first_time:
        bonus = CHANNEL_WELCOME_BONUS
        granted = grant_channel_welcome_bonus(chat_id, user_id, bonus)
        text = "✅ **Подписка засчитана!**\n\n"
        if granted:
            text += f"🎁 Тебе начислено **+{bonus} монет сразу**!\n"
        text += (f"💰 Дальше **+{CHANNEL_BONUS} монет каждый день** автоматически, пока ты подписан "
                 f"(бонус растёт со стажем).\n📢 Канал: {CHANNEL_URL}")
        return with_back(text)
    info = get_user_channel_info(chat_id, user_id)
    return with_back(
        f"✅ Ты уже подписан на канал!\n"
        f"💰 Ежедневный бонус: **+{_channel_daily_bonus(info['days'])}** монет/день.\n"
        f"📢 Канал: {CHANNEL_URL}")


def on_channel_subscribe(chat_id, user_id):
    """Событие вступления в канал: отметить подписку, начислить приветственный бонус,
    вернуть текст анонса или None."""
    user = get_user(chat_id, user_id)
    if not user:
        ensure_user(chat_id, user_id)
        user = get_user(chat_id, user_id)
    first_time = subscribe_channel(chat_id, user_id)
    if first_time and user:
        bonus = CHANNEL_WELCOME_BONUS
        granted = grant_channel_welcome_bonus(chat_id, user_id, bonus)
        text = f"🎉 **{get_user_name(user)}** подписался на канал!"
        if granted:
            text += f" 💰 **+{bonus} монет сразу**"
        text += f" и **+{CHANNEL_BONUS} каждый день**."
        return text
    return None


def on_channel_unsubscribe(chat_id, user_id):
    """Событие выхода из канала: снять подписку (ежедневный бонус перестанет начисляться)."""
    unsubscribe_channel(chat_id, user_id)


def cmd_channel(chat_id, user_id):
    info = get_user_channel_info(chat_id, user_id)
    subs_count = get_channel_subscribers_count(chat_id)
    if info["subscribed"]:
        text = (f"📢 **Канал проекта**\n\n"
                f"✅ Ты подписан уже **{info['days']} дн.**\n"
                f"💰 Бонус канала: **+{info['earned']}** монет за всё время\n"
                f"📈 Сейчас ежедневно: **+{_channel_daily_bonus(info['days'])}** монет/день "
                f"(растёт со стажем подписки)\n\n"
                f"🔗 {CHANNEL_URL}")
        buttons = [[{"type": "link", "text": "📢 Открыть канал", "url": CHANNEL_URL}]]
    else:
        prize = CHANNEL_PROMO.get("weekly_draw_prize", 5000)
        text = (f"📢 **Канал проекта**\n\n"
                f"Подпишись в один клик — и получи:\n"
                f"🎁 **+{CHANNEL_WELCOME_BONUS} монет сразу** за подписку\n"
                f"💰 **+{CHANNEL_BONUS} монет каждый день** (бонус растёт со стажем)\n"
                f"🔑 Двойную награду за кодовые слова\n"
                f"🎉 Участие в еженедельном розыгрыше **{prize}** монет\n\n"
                f"👥 Уже подписано участников чата: **{subs_count}**\n\n"
                f"🔗 {CHANNEL_URL}")
        buttons = [_channel_subscribe_button()]
    return {"text": text, "buttons": buttons}


# ---------- Дуэли 1 на 1 ----------
_duels = {}  # duel_id -> {"chat_id", "creator", "bet", "created"}
DUEL_TTL_SEC = 600
DUEL_MIN_BET = GAMES.get("knb_min_bet", 10)


def cmd_duel(chat_id, user_id, bet_str):
    user = get_user(chat_id, user_id)
    if not user:
        return with_back("❌ Пользователь не найден")
    try:
        bet = int(bet_str)
    except (TypeError, ValueError):
        return with_back("❌ Формат: `/дуэль <ставка>`")
    if bet < DUEL_MIN_BET:
        return with_back(f"❌ Минимальная ставка: {DUEL_MIN_BET} монет")
    if user["balance"] < bet:
        return with_back("❌ Недостаточно монет")

    duel_id = str(random.randint(100000, 999999))
    while duel_id in _duels:
        duel_id = str(random.randint(100000, 999999))
    _duels[duel_id] = {"chat_id": str(chat_id), "creator": str(user_id), "bet": bet, "created": time.time()}
    name = get_user_name(user)
    text = (f"⚔️ **Дуэль!**\n\n{name} вызывает на бой 1 на 1.\n"
            f"💰 Ставка: **{bet}** монет\n🏆 Победитель забирает **{bet * 2}** монет\n\n"
            f"Жми «⚔️ Принять дуэль», чтобы сразиться!")
    buttons = [[{"type": "callback", "text": f"⚔️ Принять дуэль ({bet})", "payload": f"duel_accept_{duel_id}"}]]
    return {"text": text, "buttons": buttons}


def cmd_duel_accept(chat_id, user_id, duel_id):
    duel = _duels.get(duel_id)
    if not duel or duel["chat_id"] != str(chat_id):
        return with_back("❌ Дуэль уже неактивна")
    if time.time() - duel["created"] > DUEL_TTL_SEC:
        _duels.pop(duel_id, None)
        return with_back("⏳ Время дуэли истекло")
    if str(user_id) == duel["creator"]:
        return with_back("❌ Нельзя принять свою же дуэль")
    bet = duel["bet"]
    creator = get_user(chat_id, duel["creator"])
    acceptor = get_user(chat_id, user_id)
    if not creator or not acceptor:
        return with_back("❌ Пользователь не найден")
    if creator["balance"] < bet or acceptor["balance"] < bet:
        return with_back("❌ У одного из участников недостаточно монет")

    _duels.pop(duel_id, None)
    if not spend(chat_id, duel["creator"], bet):
        return with_back("❌ Не удалось списать ставку")
    if not spend(chat_id, user_id, bet):
        add_balance(chat_id, duel["creator"], bet)
        return with_back("❌ Не удалось списать ставку")

    winner_id = random.choice([duel["creator"], str(user_id)])
    add_balance(chat_id, winner_id, bet * 2)
    winner = get_user(chat_id, winner_id)
    loser_id = str(user_id) if winner_id == duel["creator"] else duel["creator"]
    loser = get_user(chat_id, loser_id)
    return {
        "text": (f"⚔️ **Дуэль завершена!**\n\n{get_user_name(creator)} vs {get_user_name(acceptor)}\n"
                 f"🏆 Победитель: **{get_user_name(winner)}** — забирает **{bet * 2}** монет!\n"
                 f"💸 {get_user_name(loser)} теряет **{bet}** монет."),
        "buttons": [[{"type": "callback", "text": "🔙 Назад", "payload": "back_to_start"}]]
    }


# ---------- 🤗 РП-команды ----------
# Цель — по ответу на сообщение или по ID. {a} — кто делает, {b} — над кем.
RP_COMMANDS = {
    "обнять": [
        "{a} крепко обнимает {b} 🤗",
        "{a} заключает {b} в тёплые объятия 🫂",
        "{a} нежно прижимает {b} к себе 🤗",
    ],
    "поцеловать": [
        "{a} нежно целует {b} в щёчку 😘",
        "{a} дарит {b} воздушный поцелуй 💋",
        "{a} чмокает {b} в макушку 😘",
    ],
    "погладить": [
        "{a} гладит {b} по голове ✋",
        "{a} ласково треплет {b} по волосам 😊",
    ],
    "пощекотать": [
        "{a} щекочет {b} 😆",
        "{a} нападает на {b} с щекоткой 🤣",
    ],
    "дать_пять": [
        "{a} даёт {b} пять ✋",
        "{a} и {b} звонко отбивают пятюню ✋",
    ],
    "подружиться": [
        "{a} протягивает {b} руку дружбы 🤝",
        "{a} предлагает {b} дружить 🤝",
    ],
    "ударить": [
        "{a} отвешивает {b} оплеуху 👊",
        "{a} бьёт {b} 👊",
    ],
    "пнуть": [
        "{a} отвешивает {b} пинок 🦵",
        "{a} пыряет {b} под зад 🦵",
    ],
    "укусить": [
        "{a} кусает {b} 😬",
        "{a} цапает {b} за руку 😬",
    ],
    "кинуть_снежок": [
        "{a} кидает снежок в {b} ❄️",
        "{a} лепит снежок и запускает его прямо в {b} ❄️🎯",
    ],
}


def cmd_rp(chat_id, user_id, action, target_id):
    """РП-команда: «{a} делает {b}». Цель — по ответу на сообщение или по ID."""
    variants = RP_COMMANDS.get(action)
    if not variants:
        return None
    if str(user_id) == str(target_id):
        return with_back("❌ Нельзя сделать это самому себе — выбери другого участника")
    actor = get_user(chat_id, user_id)
    target = get_user(chat_id, target_id)
    if not target:
        return with_back("❌ Пользователь не найден")
    a = get_user_name(actor) if actor else f"ID:{user_id}"
    b = get_user_name(target)
    return with_back(random.choice(variants).format(a=a, b=b))


# ---------- 💍 Браки ----------
_marriage_proposals = {}  # proposal_id -> {"chat_id", "proposer", "target", "created"}
MARRIAGE_TTL_SEC = 600


def cmd_marriage(chat_id, user_id, target_id):
    """Предложение руки и сердца: кнопка «Принять» для избранника(цы)."""
    if str(user_id) == str(target_id):
        return with_back("❌ Нельзя сделать предложение самому себе")
    proposer = get_user(chat_id, user_id)
    target = get_user(chat_id, target_id)
    if not proposer or not target:
        return with_back("❌ Пользователь не найден")
    if get_spouse(chat_id, user_id):
        return with_back("❌ Ты уже в браке. Сначала разведись: `/развод`")
    if get_spouse(chat_id, target_id):
        return with_back(f"❌ **{get_user_name(target)}** уже в браке")
    proposal_id = str(random.randint(100000, 999999))
    while proposal_id in _marriage_proposals:
        proposal_id = str(random.randint(100000, 999999))
    _marriage_proposals[proposal_id] = {"chat_id": str(chat_id), "proposer": str(user_id),
                                        "target": str(target_id), "created": time.time()}
    text = (f"💍 **Предложение руки и сердца!**\n\n"
            f"**{get_user_name(proposer)}** делает предложение **{get_user_name(target)}**!\n\n"
            f"💞 Сыграете свадьбу?")
    buttons = [[
        {"type": "callback", "text": "💍 Принять", "payload": f"marriage_accept_{proposal_id}"},
        {"type": "callback", "text": "💔 Отказаться", "payload": f"marriage_decline_{proposal_id}"},
    ]]
    return {"text": text, "buttons": buttons}


def cmd_marriage_accept(chat_id, user_id, proposal_id):
    prop = _marriage_proposals.get(proposal_id)
    if not prop or prop["chat_id"] != str(chat_id):
        return with_back("❌ Предложение уже неактивно")
    if time.time() - prop["created"] > MARRIAGE_TTL_SEC:
        _marriage_proposals.pop(proposal_id, None)
        return with_back("⏳ Время предложения истекло")
    if str(user_id) != prop["target"]:
        return with_back("❌ Это предложение сделано не тебе")
    proposer = get_user(chat_id, prop["proposer"])
    target = get_user(chat_id, prop["target"])
    if not proposer or not target:
        return with_back("❌ Пользователь не найден")
    if get_spouse(chat_id, prop["proposer"]) or get_spouse(chat_id, prop["target"]):
        _marriage_proposals.pop(proposal_id, None)
        return with_back("❌ Кто-то из вас уже в браке")
    _marriage_proposals.pop(proposal_id, None)
    married_at = create_marriage(chat_id, prop["proposer"], prop["target"])
    if not married_at:
        return with_back("❌ Не удалось заключить брак — кто-то уже в браке")
    when = parse_datetime(married_at)
    when_str = when.strftime('%d.%m.%Y') if when else ""
    text = (f"💍 **Свадьба состоялась!**\n\n"
            f"❤️ **{get_user_name(proposer)}** и **{get_user_name(target)}** теперь в браке!")
    if when_str:
        text += f"\n📅 Дата свадьбы: **{when_str}**"
    return with_back(text)


def cmd_marriage_decline(chat_id, user_id, proposal_id):
    prop = _marriage_proposals.get(proposal_id)
    if not prop or prop["chat_id"] != str(chat_id):
        return with_back("❌ Предложение уже неактивно")
    if str(user_id) != prop["target"]:
        return with_back("❌ Это предложение сделано не тебе")
    _marriage_proposals.pop(proposal_id, None)
    return with_back("💔 Предложение отклонено...")


def cmd_marriage_info(chat_id, user_id):
    spouse_row = get_spouse(chat_id, user_id)
    back = [[{"type": "callback", "text": "🔙 Назад", "payload": "back_to_start"}]]
    if not spouse_row:
        return {"text": ("💍 **Брак**\n\nТы пока не в браке.\n"
                         "Сделай предложение: `/брак <ID>` или ответь на сообщение + `/брак`.\n"
                         "Развод: `/развод`."),
                "buttons": back}
    spouse = get_user(chat_id, spouse_row["spouse_id"])
    spouse_name = get_user_name(spouse) if spouse else f"ID:{spouse_row['spouse_id']}"
    married_at = parse_datetime(spouse_row.get("married_at"))
    when = f"\n📅 В браке с: **{married_at.strftime('%d.%m.%Y')}**" if married_at else ""
    return {"text": (f"💍 **Брак**\n\n❤️ Твой(я) супруг(а): **{spouse_name}**{when}\n\n"
                     "Развод: `/развод`"),
            "buttons": back}


def cmd_divorce(chat_id, user_id):
    spouse_id = delete_marriage(chat_id, user_id)
    if not spouse_id:
        return with_back("❌ Ты не в браке")
    spouse = get_user(chat_id, spouse_id)
    spouse_name = get_user_name(spouse) if spouse else f"ID:{spouse_id}"
    user = get_user(chat_id, user_id)
    return with_back(f"💔 **Развод!**\n\n{get_user_name(user)} и {spouse_name} больше не в браке.")


def cmd_statistics(chat_id, requester_id):
    requester = get_user(chat_id, requester_id)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS count FROM users WHERE chat_id=%s", (str(chat_id),))
            total_users = cur.fetchone()['count']
            cur.execute("SELECT rank, COUNT(*) AS count FROM users WHERE chat_id=%s GROUP BY rank ORDER BY count DESC",
                        (str(chat_id),))
            ranks_stats = cur.fetchall()
            cur.execute("SELECT SUM(balance) AS total FROM users WHERE chat_id=%s", (str(chat_id),))
            total_coins = cur.fetchone()['total'] or 0

    text = f"""📊 **Статистика чата**
📝 Запрос от: **{get_user_name(requester)}**

👥 Пользователей: **{total_users}**
💰 Всего монет в экономике: **{total_coins}**

🏆 **Распределение по ролям:**
"""
    for row in ranks_stats:
        rank_data = get_rank_data(row['rank'])
        text += f"{rank_data['icon']} {row['rank']}: **{row['count']}**\n"

    return {"text": text, "buttons": [[{"type": "callback", "text": "🔙 Назад", "payload": "back_to_start"}]]}


def cmd_transfer_owner(chat_id, current_owner_id, new_owner_id):
    if not is_bot_owner(current_owner_id, chat_id):
        return "❌ Только текущий владелец бота может передать права!"

    new_owner = get_user(chat_id, new_owner_id)
    if not new_owner:
        return "❌ Пользователь с таким ID не найден в этом чате."

    if str(current_owner_id) == str(new_owner_id):
        return "❌ Вы уже являетесь владельцем!"

    set_bot_owner(chat_id, new_owner_id)

    new_name = get_user_name(new_owner)
    return f"""✅ **Права владельца бота успешно переданы!**

👑 Новый владелец: **{new_name}** (ID: `{new_owner_id}`)

Теперь он имеет полный контроль над ботом (выдача монет, назначение ролей, статистика)."""


# ===== 🎲 Развлечения =====

def cmd_slots(chat_id, user_id, bet):
    if bet < GAMES.get("slot_min_bet", 10):
        return with_back(f"❌ Минимальная ставка: {GAMES.get('slot_min_bet', 10)} монет")
    user = get_user(chat_id, user_id)
    if not user or user["balance"] < bet: return with_back("❌ Недостаточно монет")

    if not spend(chat_id, user_id, bet):
        return with_back("❌ Недостаточно монет")
    symbols = GAMES["slot_symbols"]
    reels = [random.choice(symbols) for _ in range(3)]
    payouts = GAMES["slot_payouts"]

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE users SET casino_plays = casino_plays + 1 WHERE chat_id=%s AND user_id=%s",
                        (str(chat_id), str(user_id)))

    update_quest_progress(chat_id, user_id, "casino1", 1)
    check_achievements(chat_id, user_id)

    line = " | ".join(reels)
    if reels[0] == reels[1] == reels[2]:
        mult = payouts.get(reels[0], 3)
        win = int(bet * mult)
        add_balance(chat_id, user_id, win)
        return with_back(f"🎰 **Слоты**\n\n{line}\n\n🎉 Три в ряд! Выигрыш: **+{win}** монет (x{mult})")
    if reels[0] == reels[1] or reels[1] == reels[2] or reels[0] == reels[2]:
        add_balance(chat_id, user_id, bet)
        return with_back(f"🎰 **Слоты**\n\n{line}\n\n😐 Два одинаковых — ставка возвращена.")
    return with_back(f"🎰 **Слоты**\n\n{line}\n\n💸 Проигрыш: **-{bet}** монет")


# ===== 🎰 Казино в кнопках =====

def casino_bet_screen(chat_id, user_id, game):
    """Экран выбора ставки для игры казино (inline-кнопки)."""
    user = get_user(chat_id, user_id)
    balance = user["balance"] if user else 0

    if game == "roulette":
        emoji, title, min_bet, prefix = "🎡", "Рулетка", CASINO["min_bet"], "casino_roulette_bet_"
        rules = f"Мин. ставка: {min_bet} • множители x2/x3/x5"
    elif game == "dice":
        emoji, title, min_bet, prefix = "🎲", "Кости", CASINO["min_bet"], "casino_dice_bet_"
        rules = f"Мин. ставка: {min_bet} • x6 за угаданное число"
    elif game == "knb":
        emoji, title, min_bet, prefix = "✊", "Камень-ножницы-бумага", GAMES.get("knb_min_bet", 10), "casino_knb_bet_"
        rules = f"Мин. ставка: {min_bet} • x2 за победу • ничья — возврат ставки"
    else:  # slots
        emoji, title, min_bet, prefix = "🎰", "Слоты", GAMES.get("slot_min_bet", 10), "casino_slots_bet_"
        rules = f"Мин. ставка: {min_bet} • x4–x25"

    text = (f"{emoji} **Казино — {title}**\n"
            f"💰 Баланс: **{balance}** монет\n"
            f"{rules}\n\n"
            f"Выбери ставку:")

    bets = [b for b in (10, 50, 100, 500, 1000) if b >= min_bet and b <= balance]
    if not bets:
        text += f"\n\n❌ Нужно минимум {min_bet} монет для ставки"
        buttons = [[{"type": "callback", "text": "🔙 Казино", "payload": "casino_menu"}]]
        return {"text": text, "buttons": buttons}

    buttons = []
    for i in range(0, len(bets), 2):
        row = bets[i:i + 2]
        buttons.append([
            {"type": "callback", "text": f"{b} монет", "payload": f"{prefix}{b}"}
            for b in row
        ])
    buttons.append([{"type": "callback", "text": "🔙 Казино", "payload": "casino_menu"}])
    return {"text": text, "buttons": buttons}


def _casino_result_screen(text, replay_payload):
    """Оборачивает результат в карточку с кнопками «Ещё раз» и «Казино»."""
    buttons = []
    if text and not text.startswith("❌"):
        buttons.append([{"type": "callback", "text": "🔁 Ещё раз", "payload": replay_payload}])
    buttons.append([{"type": "callback", "text": "🔙 Казино", "payload": "casino_menu"}])
    return {"text": text, "buttons": buttons}


def casino_roulette_play(chat_id, user_id, bet):
    result = cmd_roulette(chat_id, user_id, bet)
    text = result.get("text") if isinstance(result, dict) else result
    return _casino_result_screen(text, f"casino_roulette_bet_{bet}")


def casino_dice_screen(chat_id, user_id, bet):
    user = get_user(chat_id, user_id)
    balance = user["balance"] if user else 0
    text = (f"🎲 **Казино — Кости**\n"
            f"🎰 Ставка: **{bet}** монет\n"
            f"💰 Баланс: **{balance}** монет\n\n"
            f"Угадай число (1–6):")

    buttons = []
    row = []
    for n in range(1, 7):
        row.append({"type": "callback", "text": str(n), "payload": f"casino_dice_guess_{bet}_{n}"})
        if len(row) == 3:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)
    buttons.append([
        {"type": "callback", "text": "🔁 Ставка", "payload": "casino_dice"},
        {"type": "callback", "text": "🔙 Казино", "payload": "casino_menu"},
    ])
    return {"text": text, "buttons": buttons}


def casino_dice_guess(chat_id, user_id, bet, guess):
    result = cmd_dice(chat_id, user_id, bet, guess)
    text = result.get("text") if isinstance(result, dict) else result
    # «Ещё раз» возвращает к экрану угадывания с той же ставкой
    return _casino_result_screen(text, f"casino_dice_bet_{bet}")


def casino_slots_play(chat_id, user_id, bet):
    result = cmd_slots(chat_id, user_id, bet)
    text = result.get("text") if isinstance(result, dict) else result
    return _casino_result_screen(text, f"casino_slots_bet_{bet}")


def casino_knb_screen(chat_id, user_id, bet):
    """Экран выбора Камень/Ножницы/Бумага в казино (ставка уже выбрана)."""
    user = get_user(chat_id, user_id)
    balance = user["balance"] if user else 0
    text = (f"✊ **Казино — Камень-ножницы-бумага**\n"
            f"🎰 Ставка: **{bet}** монет\n"
            f"💰 Баланс: **{balance}** монет\n\n"
            f"Что покажешь?")
    buttons = [[
        {"type": "callback", "text": "🪨 Камень", "payload": f"casino_knb_play_{bet}_r"},
        {"type": "callback", "text": "✂️ Ножницы", "payload": f"casino_knb_play_{bet}_s"},
        {"type": "callback", "text": "📄 Бумага", "payload": f"casino_knb_play_{bet}_p"},
    ], [
        {"type": "callback", "text": "🔁 Ставка", "payload": "casino_knb"},
        {"type": "callback", "text": "🔙 Казино", "payload": "casino_menu"},
    ]]
    return {"text": text, "buttons": buttons}


def casino_knb_play(chat_id, user_id, bet, choice):
    """Ход в КНБ из казино: результат + кнопки «Ещё раз» (к выбору хода) и «Казино»."""
    result = cmd_knb(chat_id, user_id, choice, str(bet))
    text = result.get("text") if isinstance(result, dict) else result
    return _casino_result_screen(text, f"casino_knb_bet_{bet}")


def _fmt_sec(sec):
    sec = max(1, int(sec))
    if sec < 60:
        return f"{sec} сек"
    return f"{sec // 60} мин"


def cmd_quiz(chat_id, user_id):
    res = games.start_quiz(chat_id)
    if res[0] is None:
        kind, left = res[1], res[2]
        if kind == "active":
            return with_back("🧠 Викторина уже идёт — успей ответить на вопрос выше!")
        return with_back(f"⏳ Новая викторина будет доступна через {_fmt_sec(left)}.")
    quiz_id, q = res
    text = (f"🧠 **Викторина!**\n\n{q['q']}\n\n"
            f"Кто первым ответит правильно — получит **+{GAMES['quiz_reward']}** монет!")
    buttons = []
    for i, opt in enumerate(q["options"]):
        buttons.append([{"type": "callback", "text": opt, "payload": f"quiz_{quiz_id}_{i}"}])
    buttons.append([{"type": "callback", "text": "🔙 Назад", "payload": "back_to_start"}])
    return {"text": text, "buttons": buttons}


def cmd_quiz_answer(chat_id, user_id, data):
    try:
        _, qid, idx = data.split("_")
        qid, idx = int(qid), int(idx)
    except Exception:
        return with_back("❓ Неизвестная команда")
    result, info = games.answer_quiz(chat_id, qid, idx, user_id=user_id)
    if result is None:
        return with_back(f"⌛ {info}")
    user = get_user(chat_id, user_id)
    name = get_user_name(user) if user else "Игрок"
    if result == "limit":
        return with_back(
            f"🎉 **{name}** ответил правильно: **{info['options'][info['correct']]}**\n\n"
            f"⏳ Но дневной лимит наград за викторину исчерпан — попробуй завтра.")
    if result:
        reward = GAMES["quiz_reward"]
        add_balance(chat_id, user_id, reward)
        return with_back(
            f"🎉 **{name}** ответил правильно: **{info['options'][info['correct']]}**\n\n"
            f"💰 Награда: **+{reward}** монет!")
    return with_back("❌ Неверно! Попробуй другой вариант.")


def cmd_guess(chat_id, user_id):
    res = games.start_guess(chat_id, user_id)
    if not res[0]:
        kind = res[1]
        if kind == "active":
            return with_back(
                f"🔢 Игра уже идёт! Я загадал число от 1 до 100.\n"
                f"Кто угадает первым — получит **+{GAMES['guess_reward']}** монет.\n"
                f"Просто напиши число в чат.")
        if kind == "cooldown":
            return with_back(f"⏳ Следующая игра «Угадай число» через {_fmt_sec(res[2])}.")
        return with_back("⏳ На сегодня игры «Угадай число» закончились — попробуй завтра!")
    reward_note = f"кто угадает первым, получит **+{GAMES['guess_reward']}** монет!"
    if not games.guess_reward_on(chat_id):
        reward_note = "сегодня награды за игры закончились, но проверить себя можно!"
    return with_back(
        f"🔢 **Угадай число!**\n\nЯ загадал число от 1 до 100.\n"
        f"Пиши варианты в чат — {reward_note}\n"
        f"⏳ Время: {GAMES['guess_ttl_min']} мин.")


def cmd_knb(chat_id, user_id, choice_raw, bet_str=None):
    choice = games.parse_knb(choice_raw)
    if not choice:
        return with_back("❌ Формат: `/кнб камень|ножницы|бумага [ставка]`")
    bet = 0
    if bet_str is not None:
        try:
            bet = int(bet_str)
        except Exception:
            return with_back("❌ Ставка должна быть числом. Формат: `/кнб камень 50`")
        if bet < GAMES.get("knb_min_bet", 10):
            return with_back(f"❌ Минимальная ставка: {GAMES.get('knb_min_bet', 10)} монет")
        user = get_user(chat_id, user_id)
        if not user or user["balance"] < bet:
            return with_back("❌ Недостаточно монет")
        if not spend(chat_id, user_id, bet):
            return with_back("❌ Недостаточно монет")
        # КНБ — игра вкладки казино: учитываем как игру в казино
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("UPDATE users SET casino_plays = casino_plays + 1 WHERE chat_id=%s AND user_id=%s",
                            (str(chat_id), str(user_id)))

    bot_choice = random.choice(list(games.KNB_CHOICES.keys()))
    icons = games.KNB_CHOICES
    head = f"✊ **КНБ**\n\nТы: {icons[choice]} {choice} | Бот: {icons[bot_choice]} {bot_choice}\n\n"
    if choice == bot_choice:
        if bet: add_balance(chat_id, user_id, bet)
        text = head + "🤝 Ничья!" + (" Ставка возвращена." if bet else "")
    elif games.KNB_BEATS[choice] == bot_choice:
        winnings = bet * 2
        if bet: add_balance(chat_id, user_id, winnings)
        text = head + ("🎉 Победа! Выигрыш: **+%d** монет" % winnings if bet else "🎉 Победа!")
    else:
        text = head + (f"💸 Проигрыш: **-{bet}** монет" if bet else "💸 Проигрыш!")
    if bet:
        update_quest_progress(chat_id, user_id, "casino1", 1)
        check_achievements(chat_id, user_id)
    return with_back(text)


def cmd_prediction(chat_id, user_id):
    return with_back(f"🔮 **Предсказание дня**\n\n{games.prediction()}")


def _achievement_lines(new_achs):
    lines = []
    for key, ach in (new_achs or []):
        lines.append(f"🏆 **Достижение!** {ach['icon']} **{ach['name']}** — _{ach['desc']}_ (+{ach['reward']}💰)")
    return lines


# ===== 🔑 Механики удержания: кодовое слово и счастливая монетка =====

_secret_word_cache = {}     # chat_id -> (row | None, timestamp)
_secret_word_last_try = {}  # chat_id -> datetime последней попытки выкинуть слово
_lucky_last = {}            # chat_id -> datetime последнего дропа монет
_SECRET_WORD_CACHE_TTL = 15


def _active_secret_word(chat_id):
    """Активное кодовое слово чата с коротким кэшем в памяти (меньше запросов к БД)."""
    key = str(chat_id)
    cached = _secret_word_cache.get(key)
    now_ts = time.time()
    if cached and now_ts - cached[1] < _SECRET_WORD_CACHE_TTL:
        return cached[0]
    row = get_active_secret_word(chat_id)
    _secret_word_cache[key] = (row, now_ts)
    return row


def _invalidate_secret_word_cache(chat_id):
    _secret_word_cache.pop(str(chat_id), None)


def _clean_word(text):
    return (text or "").strip().lower().strip(".,!?;:—-–\"'«»()[]{}*_`~ ")


def on_message(chat_id, user_id, text, username=None, message_id=None, api_send_func=None, api_delete_func=None):
    # Экономия трафика: один запрос вместо ensure_user + update_username + get_user
    user = touch_user(chat_id, user_id, username)
    if not user: return None

    # 💤 Отчёт «Пока тебя не было»: время отсутствия считаем до обновления last_seen_at
    prev_seen = parse_datetime(user.get("last_seen_at"))
    away_seconds = (datetime.now() - prev_seen).total_seconds() if prev_seen else 0

    if user.get("mute_until"):
        mute_time = parse_datetime(user["mute_until"])
        if mute_time and mute_time > datetime.now():
            if api_delete_func and message_id:
                api_delete_func(chat_id, message_id)
            return None
        else:
            remove_mute(chat_id, user_id)
            antispam.invalidate(chat_id, user_id)
            if api_send_func:
                api_send_func(chat_id, f"✅ **{get_user_name(user)}** размучен (время мута истекло).")

    coins_earned, updated_user = record_message(chat_id, user_id, user=user)
    if updated_user:
        user = updated_user

    if coins_earned > 0:
        update_quest_progress(chat_id, user_id, "msg10", 1)
        update_quest_progress(chat_id, user_id, "msg50", 1)

    stripped = (text or "").strip()

    # 🔑 Кодовое слово: если пользователь написал активное слово — награда
    if SECRET_WORD.get("enabled") and stripped and api_send_func:
        sw = _active_secret_word(chat_id)
        if sw and _clean_word(stripped) == _clean_word(sw["word"]):
            res = claim_secret_word(chat_id, user_id)
            _invalidate_secret_word_cache(chat_id)
            if res:
                reward = res["reward"]
                sub_mult = CHANNEL_PROMO.get("secret_word_bonus_mult", 2)
                sub_bonus = 0
                if user.get("channel_subscribed") and sub_mult > 1:
                    sub_bonus = int(reward * (sub_mult - 1))
                    if sub_bonus > 0:
                        add_balance(chat_id, user_id, sub_bonus)
                        reward += sub_bonus
                bonus_note = (f" (×{sub_mult} — бонус подписчика канала!)" if sub_bonus else "")
                remaining = max(0, res["max_winners"] - res["winners"])
                tail = (f" Осталось призовых мест: **{remaining}**." if remaining
                        else " Это было последнее призовое место!")
                api_send_func(chat_id,
                              f"🔑 **{get_user_name(user)}** нашёл кодовое слово «{res['word']}» "
                              f"и получает **+{reward}** монет!{bonus_note}{tail}")
                update_quest_progress(chat_id, user_id, "secret1", 1)
                new_sw_achs = check_achievements(chat_id, user_id)
                if new_sw_achs:
                    api_send_func(chat_id, "\n\n".join(_achievement_lines(new_sw_achs)))
        # шанс выкинуть новое слово (если активного нет и прошёл кулдаун)
        key = str(chat_id)
        now_dt = datetime.now()
        cooldown_min = SECRET_WORD.get("cooldown_minutes", 90)
        last_try = _secret_word_last_try.get(key)
        if last_try is None or (now_dt - last_try).total_seconds() >= cooldown_min * 60:
            _secret_word_last_try[key] = now_dt
            cur_sw = _active_secret_word(chat_id)
            if not cur_sw and random.random() < SECRET_WORD.get("chance", 0.1):
                word = random.choice(SECRET_WORD["words"])
                start_secret_word(chat_id, word, SECRET_WORD["reward"],
                                  SECRET_WORD["max_winners"], SECRET_WORD["ttl_minutes"])
                _invalidate_secret_word_cache(chat_id)
                sub_mult = CHANNEL_PROMO.get("secret_word_bonus_mult", 2)
                sub_line = (f" Подписчики канала получают ×{sub_mult} — "
                            f"**+{int(SECRET_WORD['reward'] * sub_mult)}** монет!"
                            if sub_mult > 1 else "")
                api_send_func(chat_id,
                              f"🔑 **Кодовое слово!** Напиши в чат «**{word}**» и получи "
                              f"**+{SECRET_WORD['reward']}** монет! Успеют первые "
                              f"{SECRET_WORD['max_winners']}. ⏳ {SECRET_WORD['ttl_minutes']} мин.{sub_line}")

    # 💸 Счастливая монетка: случайный бонус за сообщение, за которое начислены монеты
    if LUCKY_DROP.get("enabled") and coins_earned > 0 and api_send_func:
        key = str(chat_id)
        now_dt = datetime.now()
        last_drop = _lucky_last.get(key)
        cooldown_min = LUCKY_DROP.get("cooldown_minutes", 5)
        if ((last_drop is None or (now_dt - last_drop).total_seconds() >= cooldown_min * 60)
                and random.random() < LUCKY_DROP.get("chance", 0.03)):
            _lucky_last[key] = now_dt
            bonus = random.randint(LUCKY_DROP["min_coins"], LUCKY_DROP["max_coins"])
            add_balance(chat_id, user_id, bonus)
            api_send_func(chat_id,
                          f"💸 **{get_user_name(user)}** нашёл счастливую монетку: **+{bonus}** монет!")

    # 🔢 Мини-игра «Угадай число»: обычное число в чате, пока игра идёт
    if api_send_func and stripped.isdigit() and len(stripped) <= 3:
        guess = int(stripped)
        if 1 <= guess <= 100:
            g = games.try_guess(chat_id, guess)
            if g:
                if g["status"] == "low":
                    api_send_func(chat_id, f"⬆️ **{get_user_name(user)}**: больше!")
                elif g["status"] == "high":
                    api_send_func(chat_id, f"⬇️ **{get_user_name(user)}**: меньше!")
                else:
                    if g.get("reward", True):
                        reward = GAMES["guess_reward"]
                        add_balance(chat_id, user_id, reward)
                        api_send_func(chat_id,
                                      f"🎯 **{get_user_name(user)}** угадал число **{g['number']}**! "
                                      f"💰 Награда: **+{reward}** монет!")
                    else:
                        api_send_func(chat_id,
                                      f"🎯 **{get_user_name(user)}** угадал число **{g['number']}**! "
                                      f"Но дневной лимит наград за игры исчерпан — завтра продолжим.")
                return None

    # Уведомления объединяем в одно сообщение (меньше исходящих запросов)
    parts = []
    # 💤 Отчёт «Пока тебя не было» (только если отсутствие было заметным)
    if prev_seen and away_seconds >= AWAY_REPORT.get("min_minutes", 15) * 60:
        pet_income = collect_pet_income(chat_id, user_id)
        channel_income = claim_channel_bonus_pending(chat_id, user_id)
        rank_income = claim_rank_bonus_pending(chat_id, user_id)
        away_block = away_report_text(away_seconds, pet_income, channel_income, rank_income)
        if away_block:
            parts.append(away_block)

    new_achs = check_achievements(chat_id, user_id, user=user)
    new_rank = check_and_promote_rank(chat_id, user_id, user=user)

    parts += _achievement_lines(new_achs)
    if new_rank:
        parts.append(
            f"🎉 **{get_user_name(user)}**, ты повышен до {new_rank['icon']} **{new_rank['name']}**!\n"
            f"🎁 Бонус: **+{new_rank['daily_coins']}** монет/день")
    # 📢 Для неподписанных на канал — короткий призыв с кнопкой к любому блоку уведомлений
    notify_buttons = None
    if parts and not user.get("channel_subscribed"):
        parts.append(_channel_promo_line())
        notify_buttons = [_channel_subscribe_button()]
    if parts and api_send_func:
        if notify_buttons:
            api_send_func(chat_id, "\n\n".join(parts), buttons=notify_buttons)
        else:
            api_send_func(chat_id, "\n\n".join(parts))

    return None


def on_invite(chat_id, inviter_id, new_id, inviter_username=None, new_username=None, api_send_func=None):
    ensure_user(chat_id, str(new_id), new_username)
    inviter = touch_user(chat_id, str(inviter_id), inviter_username)
    if new_username: update_username(chat_id, str(new_id), new_username)

    rank_data = get_rank_data(inviter["rank"])
    invite_reward = ECONOMY["invite_coins"] + ECONOMY.get("invite_royalty_per_rank", 0) * rank_data["id"]

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM invites WHERE chat_id=%s AND inviter_id=%s AND invitee_id=%s",
                        (str(chat_id), str(inviter_id), str(new_id)))
            if cur.fetchone(): return None
            cur.execute("INSERT INTO invites (chat_id, inviter_id, invitee_id) VALUES (%s, %s, %s)",
                        (str(chat_id), str(inviter_id), str(new_id)))
            cur.execute("""UPDATE users SET invites_total = invites_total + 1, balance = balance + %s
                WHERE chat_id=%s AND user_id=%s RETURNING *""",
                        (invite_reward, str(chat_id), str(inviter_id)))
            inviter = cur.fetchone() or inviter

    inviter_name = get_user_name(inviter)
    update_quest_progress(chat_id, str(inviter_id), "invite1", 1)
    new_achs = check_achievements(chat_id, str(inviter_id), user=inviter)
    new_rank = check_and_promote_rank(chat_id, str(inviter_id), user=inviter)

    # Одно итоговое сообщение вместо 2–4 отдельных (экономия трафика API)
    parts = [f"🎉 **Добро пожаловать!**\n\n🤝 **{inviter_name}** получил **+{invite_reward}** монет за приглашение!"]
    parts += _achievement_lines(new_achs)
    if new_rank:
        parts.append(f"🎉 **{inviter_name}** повышен до {new_rank['icon']} **{new_rank['name']}**!")
    if inviter_name:
        parts.append(f"💡 Зови друзей дальше — за каждого **+{invite_reward} монет** и новый ранг!")

    return "\n\n".join(parts)


def handle_callback(chat_id, user_id, callback_data):
    # Основные разделы
    if callback_data == "rank_shop": return cmd_rank_shop(chat_id, user_id)
    if callback_data == "profile": return cmd_profile(chat_id, user_id)
    if callback_data == "help": return cmd_help(chat_id, user_id)
    if callback_data.startswith("help_"):
        return cmd_help_topic(chat_id, user_id, callback_data)
    if callback_data == "quests": return cmd_quests(chat_id, user_id)
    if callback_data == "work_menu": return cmd_work_menu(chat_id, user_id)
    if callback_data == "casino_menu": return cmd_casino_menu(chat_id, user_id)
    if callback_data == "pets": return cmd_pets(chat_id, user_id)
    if callback_data == "pets_collect": return cmd_pets_collect(chat_id, user_id)
    if callback_data == "boosts": return cmd_boosts(chat_id, user_id)
    if callback_data == "work_locked": return with_back("❌ Эта профессия заблокирована. Повысь ранг!")
    if callback_data == "top_week": return cmd_top_week(chat_id, user_id)
    if callback_data == "my_rank": return cmd_my_rank(chat_id, user_id)
    if callback_data == "channel_bonus": return cmd_channel_bonus(chat_id, user_id)

    # Возврат в главное меню
    if callback_data == "back_to_start":
        user = get_user(chat_id, user_id)
        return cmd_start(chat_id, user_id, user.get("username"))

    # Квесты
    if callback_data == "quest_claim_all":
        return cmd_quest_claim_all(chat_id, user_id)
    if callback_data.startswith("quest_replace_"):
        idx = int(callback_data.replace("quest_replace_", ""))
        return cmd_quest_replace(chat_id, user_id, idx)

    # Работа
    if callback_data.startswith("work_do_"):
        return cmd_work_do(chat_id, user_id, callback_data.replace("work_do_", ""))

    # Казино
    if callback_data == "casino_roulette":
        return casino_bet_screen(chat_id, user_id, "roulette")
    if callback_data == "casino_dice":
        return casino_bet_screen(chat_id, user_id, "dice")
    if callback_data == "casino_slots":
        return casino_bet_screen(chat_id, user_id, "slots")
    if callback_data.startswith("casino_roulette_bet_"):
        bet = int(callback_data.replace("casino_roulette_bet_", ""))
        return casino_roulette_play(chat_id, user_id, bet)
    if callback_data.startswith("casino_dice_bet_"):
        bet = int(callback_data.replace("casino_dice_bet_", ""))
        return casino_dice_screen(chat_id, user_id, bet)
    if callback_data.startswith("casino_dice_guess_"):
        rest = callback_data.replace("casino_dice_guess_", "")
        bet_str, guess_str = rest.rsplit("_", 1)
        return casino_dice_guess(chat_id, user_id, int(bet_str), int(guess_str))
    if callback_data.startswith("casino_slots_bet_"):
        bet = int(callback_data.replace("casino_slots_bet_", ""))
        return casino_slots_play(chat_id, user_id, bet)
    if callback_data == "casino_knb":
        return casino_bet_screen(chat_id, user_id, "knb")
    if callback_data.startswith("casino_knb_bet_"):
        bet = int(callback_data.replace("casino_knb_bet_", ""))
        return casino_knb_screen(chat_id, user_id, bet)
    if callback_data.startswith("casino_knb_play_"):
        rest = callback_data.replace("casino_knb_play_", "")
        bet_str, choice = rest.rsplit("_", 1)
        return casino_knb_play(chat_id, user_id, int(bet_str), choice)
    if callback_data == "casino_menu":
        return cmd_casino_menu(chat_id, user_id)

    # Викторина (ответ на вопрос с кнопками)
    if callback_data.startswith("quiz_"):
        return cmd_quiz_answer(chat_id, user_id, callback_data)

    # Питомцы
    if callback_data.startswith("pet_buy_"):
        return cmd_pet_buy(chat_id, user_id, callback_data.replace("pet_buy_", ""))
    if callback_data.startswith("pet_feed_"):
        return cmd_pet_feed(chat_id, user_id, callback_data.replace("pet_feed_", ""))

    # Бусты
    if callback_data.startswith("boost_buy_"):
        return cmd_boost_buy(chat_id, user_id, callback_data.replace("boost_buy_", ""))

    # Магазин рангов
    if callback_data.startswith("rank_info_"):
        return cmd_rank_info(chat_id, user_id, callback_data.replace("rank_info_", ""))
    if callback_data.startswith("buy_rank_"):
        return cmd_buy_rank(chat_id, user_id, callback_data.replace("buy_rank_", ""))

    # Дуэли
    if callback_data.startswith("duel_accept_"):
        return cmd_duel_accept(chat_id, user_id, callback_data.replace("duel_accept_", ""))

    # Браки
    if callback_data.startswith("marriage_accept_"):
        return cmd_marriage_accept(chat_id, user_id, callback_data.replace("marriage_accept_", ""))
    if callback_data.startswith("marriage_decline_"):
        return cmd_marriage_decline(chat_id, user_id, callback_data.replace("marriage_decline_", ""))

    return with_back("❓ Неизвестная команда")