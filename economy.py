from database import get_user, add_balance, spend, set_role, add_permission, parse_datetime, get_all_users
from config import RANKS, SPECIALIZATIONS, RANK_ORDER, ECONOMY
from datetime import datetime


def can_promote(user):
    """Проверяет, может ли пользователь повыситься."""
    current_rank = user["rank"]
    current_index = RANK_ORDER.index(current_rank)

    if current_index >= len(RANK_ORDER) - 1:
        return False, "Ты уже достиг максимального ранга!"

    next_rank = RANK_ORDER[current_index + 1]
    req = RANKS[next_rank]

    now = datetime.now()
    days_in_rank = (now - parse_datetime(user["rank_since"])).days
    days_in_chat = (now - parse_datetime(user["joined_at"])).days

    if days_in_chat < req["days"]:
        return False, f"Нужно провести в чате минимум {req['days']} дней (сейчас: {days_in_chat})"

    if user["xp"] < req["xp"]:
        return False, f"Нужно {req['xp']} XP (сейчас: {user['xp']})"

    if user["invites_total"] < req["invites"]:
        return False, f"Нужно пригласить {req['invites']} человек (сейчас: {user['invites_total']})"

    if user["reputation"] < req["rep"]:
        return False, f"Нужна репутация {req['rep']} (сейчас: {user['reputation']})"

    return True, next_rank


def try_promote(user_id):
    """Пытается повысить ранг пользователя."""
    user = get_user(user_id)
    can, result = can_promote(user)

    if can:
        set_role(user_id, result)
        rank_name = RANKS[result]["name"]
        return f"🎉 Поздравляю! Ты повышен до ранга **{rank_name}**!"
    else:
        return f"❌ {result}"


def buy_specialization(user_id, spec_id):
    """Покупка специализации."""
    if spec_id not in SPECIALIZATIONS:
        return "❌ Специализация не найдена"

    spec = SPECIALIZATIONS[spec_id]
    user = get_user(user_id)

    # Проверка наличия
    if spec_id in (user["specializations"] or "").split(","):
        return "❌ У тебя уже есть эта специализация"

    # Проверка ранга
    user_rank_index = RANK_ORDER.index(user["rank"])
    min_rank_index = RANK_ORDER.index(spec["min_rank"])

    if user_rank_index < min_rank_index:
        return f"❌ Нужен ранг **{RANKS[spec['min_rank']]['name']}** или выше"

    # Покупка
    if spend(user_id, spec["price"]):
        add_permission(user_id, spec["perm"])
        return f"✅ Ты купил специализацию **{spec['name']}** за {spec['price']} монет!"
    else:
        return "❌ Недостаточно монет"


def get_salary(rank):
    """Возвращает зарплату для ранга."""
    return ECONOMY.get(f"salary_{rank}", 0)


def pay_salaries(api_send=None):
    """Начисляет зарплату всем пользователям в соответствии с их рангом."""
    users = get_all_users()
    for user in users:
        salary = get_salary(user["rank"])
        if salary > 0:
            add_balance(user["user_id"], salary)
            # Если хочешь, чтобы бот писал каждому о зарплате, раскомментируй строку ниже:
            # if api_send:
            #     api_send(user["user_id"], f"💰 Вы получили ежедневную зарплату: {salary} монет!")