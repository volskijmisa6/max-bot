from database import (get_user, add_balance, spend, set_role, add_permission,
                      parse_datetime, get_all_users, get_voters_for_promotion,
                      create_promotion_vote, get_active_promotion_vote, set_promotion_cooldown)
from config import RANKS, SPECIALIZATIONS, RANK_ORDER, ECONOMY, RANKS_REQUIRING_VOTE, VOTE_SETTINGS
from datetime import datetime, timedelta


def can_promote(user):
    """Проверяет базовые требования для повышения."""
    current_rank = user["rank"]
    current_index = RANK_ORDER.index(current_rank)

    if current_index >= len(RANK_ORDER) - 1:
        return False, "already_max", None

    next_rank = RANK_ORDER[current_index + 1]
    req = RANKS[next_rank]

    now = datetime.now()
    days_in_chat = (now - parse_datetime(user["joined_at"])).days

    if days_in_chat < req["days"]:
        return False, "days", f"Нужно провести в чате минимум {req['days']} дней (сейчас: {days_in_chat})"

    if user["xp"] < req["xp"]:
        return False, "xp", f"Нужно {req['xp']} XP (сейчас: {user['xp']})"

    if user["invites_total"] < req["invites"]:
        return False, "invites", f"Нужно пригласить {req['invites']} человек (сейчас: {user['invites_total']})"

    if user["reputation"] < req["rep"]:
        return False, "rep", f"Нужна репутация {req['rep']} (сейчас: {user['reputation']})"

    return True, next_rank, None


def try_promote(user_id):
    """
    Пытается повысить ранг пользователя.
    Возвращает: (message, needs_vote, vote_data)
    - Если ранг низкий — повышает сразу
    - Если ранг высокий — запускает голосование
    """
    user = get_user(user_id)
    can, result, reason = can_promote(user)

    if not can:
        if result == "already_max":
            return "🎉 Ты уже достиг максимального ранга!", False, None
        return f"❌ {reason}", False, None

    next_rank = result

    # ⬇️ Проверка кулдауна после отказа
    cooldown = parse_datetime(user.get("promotion_cooldown"))
    if cooldown and cooldown > datetime.now():
        days_left = (cooldown - datetime.now()).days + 1
        return f"❌ Ты подавал заявку недавно. Повторная подача возможна через **{days_left}** дн.", False, None

    # ⬇️ Если ранг требует голосования
    if next_rank in RANKS_REQUIRING_VOTE:
        # Проверяем, нет ли уже активного голосования за этого пользователя
        existing_vote = get_active_promotion_vote(user_id)
        if existing_vote:
            ends_at = parse_datetime(existing_vote["ends_at"])
            time_left = ends_at - datetime.now()
            hours_left = int(time_left.total_seconds() // 3600)
            return f"⏳ За твоё повышение уже идёт голосование! Осталось: **{hours_left}ч**", False, None

        # Проверяем, есть ли вообще модераторы, которые могут голосовать
        voters = get_voters_for_promotion()
        if len(voters) < VOTE_SETTINGS["min_voters"]:
            return f"❌ Недостаточно модераторов для голосования (нужно минимум {VOTE_SETTINGS['min_voters']})", False, None

        # Создаём голосование
        ends_at = datetime.now() + timedelta(hours=VOTE_SETTINGS["duration_hours"])
        vote_id = create_promotion_vote(user_id, next_rank, ends_at)

        rank_name = RANKS[next_rank]["name"]
        return {
            "vote_id": vote_id,
            "target_rank": next_rank,
            "rank_name": rank_name,
            "ends_at": ends_at,
            "voters": voters,
            "candidate": user
        }, True, None

    # ⬇️ Для низких рангов — повышение сразу
    set_role(user_id, next_rank)
    rank_name = RANKS[next_rank]["name"]
    return f"🎉 Поздравляю! Ты повышен до ранга **{rank_name}**!", False, None


def buy_specialization(user_id, spec_id):
    if spec_id not in SPECIALIZATIONS:
        return "❌ Специализация не найдена"

    spec = SPECIALIZATIONS[spec_id]
    user = get_user(user_id)

    if spec_id in (user["specializations"] or "").split(","):
        return "❌ У тебя уже есть эта специализация"

    user_rank_index = RANK_ORDER.index(user["rank"])
    min_rank_index = RANK_ORDER.index(spec["min_rank"])

    if user_rank_index < min_rank_index:
        return f"❌ Нужен ранг **{RANKS[spec['min_rank']]['name']}** или выше"

    if spend(user_id, spec["price"]):
        add_permission(user_id, spec["perm"])
        return f"✅ Ты купил специализацию **{spec['name']}** за {spec['price']} монет!"
    else:
        return "❌ Недостаточно монет"


def get_salary(rank):
    return ECONOMY.get(f"salary_{rank}", 0)


def pay_salaries(api_send=None):
    users = get_all_users()
    for user in users:
        salary = get_salary(user["rank"])
        if salary > 0:
            add_balance(user["user_id"], salary)