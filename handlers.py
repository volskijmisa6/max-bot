from database import get_user, ensure_user, save_message
from economy import reward_invite, buy_item, try_promote, can_promote
from achievements import check_achievements, ACHIEVEMENTS
from antifarm import AntiFarm
from config import RANKS, SPECIALIZATIONS, RANK_ORDER

antifarm = AntiFarm()


def cmd_start(user_id, username):
    ensure_user(user_id, username)
    user = get_user(user_id)
    text = (
        f"👋 Привет, {username or user_id}!\n\n"
        f"💰 Баланс: **{user['balance']}** монет\n"
        f"⭐ XP: **{user['xp']}**\n"
        f"🎖 Ранг: **{RANKS[user['rank']]['name']}**\n"
        f"🏆 Репутация: **{user['reputation']}**\n\n"
        "📋 Команды:\n"
        "/shop — магазин\n"
        "/promote — повышение\n"
        "/achievements — достижения\n"
        "/progress — прогресс"
    )
    return text


def cmd_shop(user_id):
    user = get_user(user_id)
    lines = [f"🛍 **Магазин** (баланс: {user['balance']})\n"]
    for key, item in SPECIALIZATIONS.items():
        lines.append(
            f"• `{key}` — {item['name']} — {item['price']} монет (мин. ранг: {RANKS[item['min_rank']]['name']})")
    lines.append("\nКупить: `/buy <название>`")
    return "\n".join(lines)


def cmd_buy(user_id, item_key):
    ok, msg = buy_item(user_id, item_key)
    return msg


def cmd_promote(user_id):
    return try_promote(user_id)


def cmd_achievements(user_id):
    user = get_user(user_id)
    unlocked = set((user["achievements"] or "").split(",")) - {""}
    lines = ["🏆 **Достижения**\n"]
    for key, ach in ACHIEVEMENTS.items():
        if key in unlocked:
            lines.append(f"✅ {ach['icon']} {ach['name']}")
        elif ach.get("secret"):
            lines.append(f"🔒 ???")
        else:
            lines.append(f"⬜ {ach['icon']} {ach['name']} — {ach['desc']}")
    return "\n".join(lines)


def cmd_progress(user_id):
    user = get_user(user_id)
    from economy import next_rank
    nxt = next_rank(user["rank"])
    if not nxt:
        return "🎉 Вы достигли максимального ранга!"
    req = RANKS[nxt]
    now = datetime.now()
    days_in_rank = (now - datetime.fromisoformat(user["rank_since"])).days

    lines = [f"📊 Прогресс до **{req['name']}**:\n"]
    lines.append(f"⏱ Дней в ранге: {days_in_rank}/{req['days']}")
    lines.append(f"⭐ XP: {user['xp']}/{req['xp']}")
    lines.append(f"👥 Приглашений: {user['invites_total']}/{req['invites']}")
    lines.append(f"🏆 Репутация: {user['reputation']}/{req['rep']}")
    return "\n".join(lines)


def on_message(user_id, text, fingerprint=None):
    """Обработка сообщения."""
    if fingerprint:
        antifarm.record_fingerprint(user_id, fingerprint)

    save_message(user_id, text)

    xp, status = antifarm.get_message_xp(user_id, text)
    if xp > 0:
        from database import add_xp
        add_xp(user_id, xp)

    new_achs = check_achievements(user_id)
    if new_achs:
        return f"🏆 Новые достижения: {', '.join(a['name'] for a in new_achs)}"
    return None


def on_invite(inviter_id, invitee_id, fingerprint=None):
    """Обработка приглашения."""
    if fingerprint:
        antifarm.record_fingerprint(inviter_id, fingerprint)

    ok, reason = antifarm.check_invite_suspicious(inviter_id, invitee_id)
    if not ok:
        return f"⚠️ Приглашение принято, но награда не начислена ({reason})"

    amount = reward_invite(inviter_id, invitee_id)
    antifarm.check_daily_cap(inviter_id, coins=amount)

    new_achs = check_achievements(inviter_id)
    if new_achs:
        return f"💰 +{amount} монет!\n🏆 Новые достижения: {', '.join(a['name'] for a in new_achs)}"
    return f"💰 +{amount} монет за приглашение!"


from datetime import datetime