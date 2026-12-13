from database import get_user, count_members, count_rank, get_all_by_rank, add_balance, spend, set_role, add_permission
from config import RANKS, RANK_ORDER, RANK_LIMITS, SPECIALIZATIONS, ECONOMY
from datetime import datetime, timedelta


def can_promote_to(rank):
    """Проверяет, есть ли места для должности."""
    total = count_members()
    current = count_rank(rank)
    if rank in RANK_LIMITS:
        ratio, minimum = RANK_LIMITS[rank]
        limit = max(minimum, int(total * ratio))
        return current < limit
    return True


def reward_invite(inviter_id, invitee_id):
    """Начисляет награду за приглашённого."""
    user = get_user(inviter_id)
    if not user:
        return 0
    amount = 50
    add_balance(inviter_id, amount)
    with get_conn() as conn:
        conn.execute("UPDATE users SET invites_total = invites_total + 1 WHERE user_id=?", (inviter_id,))
    return amount


def buy_item(user_id, item_key):
    """Покупка в магазине."""
    if item_key not in SPECIALIZATIONS:
        return False, "❌ Такого товара нет"
    item = SPECIALIZATIONS[item_key]
    user = get_user(user_id)
    if not user:
        return False, "❌ Вы не зарегистрированы"
    if user["balance"] < item["price"]:
        need = item["price"] - user["balance"]
        return False, f"❌ Не хватает {need} монет"

    if RANK_ORDER.index(user["rank"]) < RANK_ORDER.index(item["min_rank"]):
        return False, f"⚠️ Нужен ранг {RANKS[item['min_rank']]['name']} или выше"

    if not spend(user_id, item["price"]):
        return False, "❌ Ошибка списания"

    add_permission(user_id, item["perm"])
    return True, f"✅ Вы получили специализацию: {item['name']}"


def pay_salaries():
    """Ежедневная выплата зарплат."""
    paid = []
    for rank, salary_key in [(r, f"salary_{r}") for r in RANK_ORDER]:
        amount = ECONOMY.get(salary_key, 0)
        if amount > 0:
            for row in get_all_by_rank(rank):
                add_balance(row["user_id"], amount)
                paid.append((row["user_id"], amount))
    return paid


def next_rank(current):
    idx = RANK_ORDER.index(current)
    return RANK_ORDER[idx + 1] if idx + 1 < len(RANK_ORDER) else None


def can_promote(user):
    """Проверяет, можно ли повысить пользователя."""
    nxt = next_rank(user["rank"])
    if not nxt:
        return False, "Вы уже на вершине"
    req = RANKS[nxt]
    now = datetime.now()
    days_in_rank = (now - datetime.fromisoformat(user["rank_since"])).days

    if days_in_rank < req["days"]:
        return False, f"Нужно ещё {req['days'] - days_in_rank} дн. в текущем ранге"
    if user["xp"] < req["xp"]:
        return False, f"Не хватает XP: {user['xp']}/{req['xp']}"
    if user["invites_total"] < req["invites"]:
        return False, f"Мало приглашений: {user['invites_total']}/{req['invites']}"
    if user["reputation"] < req["rep"]:
        return False, f"Низкая репутация: {user['reputation']}/{req['rep']}"

    if nxt in RANK_LIMITS:
        if not can_promote_to(nxt):
            return False, f"Лимит ранга '{RANKS[nxt]['name']}' исчерпан"

    if req["vote"]:
        return False, "NEED_VOTE"

    return True, "OK"


def try_promote(user_id):
    user = get_user(user_id)
    can, reason = can_promote(user)
    if can:
        nxt = next_rank(user["rank"])
        set_role(user_id, nxt)
        return f"🎖 Повышение до **{RANKS[nxt]['name']}**!"
    if reason == "NEED_VOTE":
        return f"🗳 Требуется голосование за повышение до {RANKS[next_rank(user['rank'])]['name']}"
    return f"⚠️ {reason}"


from database import get_conn