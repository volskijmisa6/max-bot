import os
import sys
import logging
import requests
import urllib3
from datetime import datetime
from flask import Flask, request, jsonify

from handlers import (cmd_start, cmd_shop, cmd_buy, cmd_promote, cmd_achievements,
                      cmd_progress, cmd_help, on_message, on_invite, handle_callback,
                      handle_promotion_vote, finalize_promotion_vote,
                      cmd_assign_owner, cmd_transfer_ownership, cmd_admin_panel,
                      cmd_statistics, cmd_promote_direct, cmd_demote, cmd_demote_mod,
                      cmd_give_currency, cmd_take_currency, cmd_who_is,
                      handle_admin_callback, cmd_create_quiz, finalize_quiz,
                      cmd_transfer_coins, ensure_user, save_message, add_xp)
from scheduler import start_scheduler
from database import init_db, get_user, get_bot_settings
from antifarm import AntiFarm
from config import RANKS

logging.basicConfig(level=logging.INFO, format='[%(asctime)s] %(levelname)s: %(message)s', stream=sys.stderr)
logger = logging.getLogger(__name__)

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

MAX_API_TOKEN = os.getenv("MAX_API_TOKEN")
CHAT_ID = os.getenv("CHAT_ID", "-81561236299954")

if not MAX_API_TOKEN:
    try:
        from config import MAX_API_TOKEN, CHAT_ID
    except ImportError:
        MAX_API_TOKEN = "INVALID_TOKEN"

app = Flask(__name__)

logger.info("[INIT] Инициализация БД...")
init_db()
logger.info("[INIT] БД готова!")

antifarm = AntiFarm()
start_scheduler(lambda chat_id, text, user_id=None: api_send(chat_id, text, user_id))
logger.info("[INIT] Планировщик запущен!")


def api_send(chat_id, text, user_id=None, buttons=None, callback_id=None):
    """Отправка/обновление сообщения. Если callback_id — обновляет старое сообщение."""
    headers = {
        "Authorization": MAX_API_TOKEN,
        "Content-Type": "application/json"
    }

    # ⬇️ НОВОЕ: Если есть callback_id — используем POST /answers для обновления сообщения
    if callback_id:
        api_url = "https://platform-api2.max.ru/answers"
        params = {"callback_id": callback_id}
        payload = {
            "message": {"text": text}
        }
        if buttons:
            payload["message"]["attachments"] = [{
                "type": "inline_keyboard",
                "payload": {"buttons": buttons}
            }]
    else:
        api_url = "https://platform-api2.max.ru/messages"
        params = {}
        if user_id:
            params["user_id"] = str(user_id)
        elif chat_id:
            params["chat_id"] = str(chat_id)

        payload = {"text": text}
        if buttons:
            payload["attachments"] = [{
                "type": "inline_keyboard",
                "payload": {"buttons": buttons}
            }]

    try:
        response = requests.post(api_url, params=params, json=payload, headers=headers, timeout=10, verify=False)
        logger.info(f"[API] {api_url.split('/')[-1]} статус: {response.status_code}")
    except Exception as e:
        logger.error(f"[API] Ошибка: {e}")


def notify_voters_about_vote(vote_data, chat_id):
    vote_id = vote_data["vote_id"]
    target_rank = vote_data["rank_name"]
    candidate = vote_data["candidate"]
    ends_at = vote_data["ends_at"]
    voters = vote_data["voters"]

    candidate_id = str(candidate["user_id"])
    hours = int((ends_at - datetime.now()).total_seconds() // 3600)

    for voter in voters:
        voter_id = str(voter["user_id"])
        if voter_id == candidate_id:
            continue

        text = f"""🗳️ **Голосование за повышение!**

👤 Кандидат: **{candidate['username']}**
🏅 Ранг: **{target_rank}**
⭐ XP: {candidate['xp']} | 🤝 Приглашений: {candidate['invites_total']} | ⭐ Репутация: {candidate['reputation']}

⏰ Осталось: **{hours}ч**"""

        buttons = [
            [{"type": "callback", "text": "✅ Повысить", "payload": f"prom_yes_{vote_id}"}],
            [{"type": "callback", "text": "❌ Отказать", "payload": f"prom_no_{vote_id}"}]
        ]

        api_send(None, text, user_id=voter_id, buttons=buttons)


@app.route("/webhook", methods=["POST"])
def webhook():
    data = request.get_json(force=True)
    update_type = data.get("update_type")

    if update_type == "message_callback":
        callback = data.get("callback", {})
        callback_data = callback.get("payload", "")
        callback_id = callback.get("callback_id")  # ⬅️ Для обновления сообщения
        user = callback.get("user", {})
        user_id = user.get("user_id")

        message = data.get("message", {})
        recipient = message.get("recipient", {})
        chat_id = recipient.get("chat_id")

        if user_id and callback_data and chat_id:
            logger.info(f"[CALLBACK] {user_id}: {callback_data}")

            reply = None

            if callback_data.startswith("prom_yes_") or callback_data.startswith("prom_no_"):
                parts = callback_data.split("_")
                choice = "yes" if parts[1] == "yes" else "no"
                vote_id = int(parts[2])
                reply_text = handle_promotion_vote(chat_id, user_id, vote_id, choice)
                # Отвечаем в ЛС модератору
                api_send(None, reply_text, user_id=user_id)
                return jsonify({"ok": True})

            elif callback_data.startswith("admin_"):
                reply = handle_admin_callback(chat_id, user_id, callback_data)
            else:
                reply = handle_callback(chat_id, user_id, callback_data)

            if reply:
                if isinstance(reply, dict):
                    # ⬇️ ИСПОЛЬЗУЕМ callback_id для обновления сообщения
                    api_send(chat_id, reply["text"], buttons=reply.get("buttons"), callback_id=callback_id)
                else:
                    api_send(chat_id, reply, callback_id=callback_id)

        return jsonify({"ok": True})

    if update_type in ["message_created", "bot_started"]:
        message = data.get("message", {})
        body = message.get("body", {})
        sender = message.get("sender", {})
        recipient = message.get("recipient", {})

        text = body.get("text", "").strip()
        chat_id = recipient.get("chat_id")
        user_id = sender.get("user_id")
        username = sender.get("name", "Пользователь")
        fingerprint = data.get("fingerprint")

        if not user_id or not chat_id:
            return jsonify({"ok": True})

        reply = None

        if text.startswith("/старт"):
            reply = cmd_start(chat_id, user_id, username)
        elif text.startswith("/магазин"):
            reply = cmd_shop(chat_id, user_id)
        elif text.startswith("/купить "):
            args = text.split(maxsplit=1)
            reply = cmd_buy(chat_id, user_id, args[1].strip() if len(args) > 1 else "")
        elif text.startswith("/повысить"):
            result, needs_vote, _ = cmd_promote(chat_id, user_id)
            if needs_vote:
                notify_voters_about_vote(result, chat_id)
                hours = int((result["ends_at"] - datetime.now()).total_seconds() // 3600)
                reply = f"""🗳️ **За твоё повышение запущено голосование!**

🏅 Ранг: **{result['rank_name']}**
⏰ Голосование: **{hours}ч**

Модераторы уведомлены в ЛС. Ожидай решения! 🤞"""
            else:
                reply = result
        elif text.startswith("/достижения"):
            reply = cmd_achievements(chat_id, user_id)
        elif text.startswith("/прогресс"):
            reply = cmd_progress(chat_id, user_id)
        elif text.startswith("/помощь") or text.startswith("/помощ") or text.startswith("/help"):
            reply = cmd_help(chat_id, user_id)
        elif text.startswith("/назначить_владельца"):
            reply = cmd_assign_owner(user_id, chat_id)
        elif text.startswith("/админ_панель"):
            reply = cmd_admin_panel(user_id, chat_id)
        elif text.startswith("/статистика"):
            reply = cmd_statistics(chat_id)
        elif text.startswith("/передать_владение "):
            args = text.split(maxsplit=1)
            reply = cmd_transfer_ownership(user_id, chat_id, args[1].strip()) if len(
                args) > 1 else "❌ Формат: /передать_владение <user_id>"
        elif text.startswith("/выдать "):
            args = text.split(maxsplit=3)
            if len(args) >= 4:
                reply = cmd_give_currency(chat_id, user_id, args[1], args[2], args[3])
            else:
                reply = "❌ Формат: /выдать <user_id> <тип> <сумма>"
        elif text.startswith("/забрать "):
            # ⬇️ НОВОЕ: Забор валюты у читеров
            args = text.split(maxsplit=3)
            if len(args) >= 4:
                reply = cmd_take_currency(chat_id, user_id, args[1], args[2], args[3])
            else:
                reply = "❌ Формат: /забрать <user_id> <тип> <сумма>"
        elif text.startswith("/понизить "):
            # ⬇️ НОВОЕ: Полное понижение до Новичка
            args = text.split(maxsplit=1)
            if len(args) > 1:
                reply = cmd_demote(chat_id, user_id, args[1].strip())
            else:
                reply = "❌ Формат: /понизить <user_id>"
        elif text.startswith("/повысить_игрока "):
            # ⬇️ НОВОЕ: Прямое повышение
            args = text.split(maxsplit=2)
            if len(args) >= 3:
                reply = cmd_promote_direct(chat_id, user_id, args[1].strip(), args[2].strip())
            else:
                reply = "❌ Формат: /повысить_игрока <user_id> <ранг>"
        elif text.startswith("/снять_модератора "):
            args = text.split(maxsplit=1)
            if len(args) > 1:
                reply = cmd_demote_mod(chat_id, user_id, args[1].strip())
            else:
                reply = "❌ Формат: /снять_модератора <user_id>"
        elif text.startswith("/кто "):
            reply = cmd_who_is(chat_id, text.split(maxsplit=1)[1].strip())
        elif text.startswith("/викторина "):
            # ⬇️ НОВОЕ: Создание викторины
            question_text = text.split(maxsplit=1)[1].strip()
            reply = cmd_create_quiz(chat_id, user_id, question_text, api_send_func=api_send)
            if reply and isinstance(reply, dict):
                api_send(chat_id, reply["text"], buttons=reply.get("buttons"))
                return jsonify({"ok": True})
            else:
                api_send(chat_id, reply or "")
                return jsonify({"ok": True})
        elif text.startswith("/передать "):
            # ⬇️ НОВОЕ: Передача монет
            args = text.split(maxsplit=2)
            if len(args) >= 3:
                reply = cmd_transfer_coins(chat_id, user_id, args[1].strip(), args[2].strip())
            else:
                reply = "❌ Формат: /передать <user_id> <сумма>"
        else:
            settings = get_bot_settings(chat_id)
            if settings['profanity_filter']:
                on_message(chat_id, user_id, text, fingerprint, api_send_func=api_send, chat_id_param=chat_id)
            else:
                ensure_user(chat_id, user_id)
                save_message(chat_id, user_id, text)
                if settings['xp_system']:
                    xp, _ = antifarm.get_message_xp(chat_id, user_id, text)
                    if xp > 0:
                        add_xp(chat_id, user_id, xp)
            return jsonify({"ok": True})

        if reply:
            if isinstance(reply, dict):
                api_send(chat_id, reply["text"], buttons=reply.get("buttons"))
            else:
                api_send(chat_id, reply)

    elif update_type == "user_added":
        chat_id = data.get("chat_id")
        inviter_id = data.get("inviter_id")
        new_user = data.get("user", {})
        new_id = new_user.get("user_id")

        if inviter_id and new_id and chat_id:
            msg = on_invite(str(chat_id), str(inviter_id), str(new_id), api_send_func=api_send)
            if msg:
                api_send(str(chat_id), msg)

    return jsonify({"ok": True})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)