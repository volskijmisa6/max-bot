from database import (get_user, add_balance, spend, set_role, add_permission,
                      parse_datetime, get_all_users, get_voters_for_promotion,
                      create_promotion_vote, get_active_promotion_vote, set_promotion_cooldown)
from config import RANKS, SPECIALIZATIONS, RANK_ORDER, ECONOMY, RANKS_REQUIRING_VOTE, VOTE_SETTINGS
from datetime import datetime, timedelta


def can_promote(chat_id, user_id):
    user = get_user(chat_id, user_id)
    current_rank = user["rank"]
    current_index = RANK_ORDER.index(current_rank)

    if current_index >= len(RANK_ORDER) - 1:
        return False, "already_max", None

    next_rank = RANK_ORDER[current_index + 1]
    req = RANKS[next_rank]

    now = datetime.now()
    days_in_chat = (now - parse_datetime(user["joined_at"])).days

    if days_in_chat < req["days"]:
        return False, "days", f"Нужно {req['days']} дней в чате (сейчас: {days_in_chat})"
    if user["xp"] < req["xp"]:
        return False, "xp", f"Нужно {req['xp']} XP (сейчас: {user['xp']})"
    if user["invites_total"] < req["invites"]:
        return False, "invites", f"Нужно {req['invites']} приглашений (сейчас: {user['invites_total']})"
    if user["reputation"] < req["rep"]:
        return False, "rep", f"Нужна репутация {req['rep']} (сейчас: {user['reputation']})"

    return True, next_rank, None


def try_promote(chat_id, user_id):
    can, result, reason = can_promote(chat_id, user_id)

    if not can:
        if result == "already_max":
            return "🎉 Ты уже достиг максимального ранга!", False, None
        return f"❌ {reason}", False, None

    next_rank = result
    user = get_user(chat_id, user_id)

    cooldown = parse_datetime(user.get("promotion_cooldown"))
    if cooldown and cooldown > datetime.now():
        days_left = (cooldown - datetime.now()).days + 1
        return f"❌ Повторная подача через **{days_left}** дн.", False, None

    if next_rank in RANKS_REQUIRING_VOTE:
        existing_vote = get_active_promotion_vote(chat_id, user_id)
        if existing_vote:
            hours_left = int((parse_datetime(existing_vote["ends_at"]) - datetime.now()).total_seconds() // 3600)
            return f"⏳ Голосование уже идёт! Осталось: **{hours_left}ч**", False, None

        voters = get_voters_for_promotion(chat_id)
        if len(voters) < VOTE_SETTINGS["min_voters"]:
            return f"❌ Недостаточно модераторов (нужно {VOTE_SETTINGS['min_voters']})", False, None

        ends_at = datetime.now() + timedelta(hours=VOTE_SETTINGS["duration_hours"])
        vote_id = create_promotion_vote(chat_id, user_id, next_rank, ends_at)

        return {
            "vote_id": vote_id,
            "target_rank": next_rank,
            "rank_name": RANKS[next_rank]["name"],
            "ends_at": ends_at,
            "voters": voters,
            "candidate": user
        }, True, None

    set_role(chat_id, user_id, next_rank)
    return f"🎉 Поздравляю! Ты повышен до ранга **{RANKS[next_rank]['name']}**!", False, None


def buy_specialization(chat_id, user_id, spec_id):
    if spec_id not in SPECIALIZATIONS:
        return "❌ Специализация не найдена"

    spec = SPECIALIZATIONS[spec_id]
    user = get_user(chat_id, user_id)

    if spec_id in (user["specializations"] or "").split(","):
        return "❌ У тебя уже есть эта специализация"

    user_rank_index = RANK_ORDER.index(user["rank"])
    min_rank_index = RANK_ORDER.index(spec["min_rank"])

    if user_rank_index < min_rank_index:
        return f"❌ Нужен ранг **{RANKS[spec['min_rank']]['name']}** или выше"

    if spend(chat_id, user_id, spec["price"]):
        add_permission(chat_id, user_id, spec["perm"])
        return f"✅ Ты купил **{spec['name']}** за {spec['price']} монет!"
    else:
        return "❌ Недостаточно монет"


def get_salary(rank):
    return ECONOMY.get(f"salary_{rank}", 0)


def pay_salaries(api_send=None):
    """Начисляет зарплаты во всех чатах."""
    from database import get_conn
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT DISTINCT chat_id FROM users")
            chat_ids = [row["chat_id"] for row in cur.fetchall()]

    for chat_id in chat_ids:
        users = get_all_users(chat_id)
        for user in users:
            salary = get_salary(user["rank"])
            if salary > 0:
                add_balance(chat_id, user["user_id"], salary)