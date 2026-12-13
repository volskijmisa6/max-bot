import os
import sys
import logging
import requests
import urllib3
from flask import Flask, request, jsonify

from handlers import (cmd_start, cmd_shop, cmd_buy, cmd_promote, cmd_achievements,
                      cmd_progress, on_message, on_invite, handle_callback,
                      handle_promotion_vote, finalize_promotion_vote)
from scheduler import start_scheduler
from database import init_db, get_user
from config import RANKS

logging.basicConfig(
    level=logging.INFO,
    format='[%(asctime)s] %(levelname)s: %(message)s',
    stream=sys.stderr
)
logger = logging.getLogger(__name__)

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

MAX_API_TOKEN = os.getenv("MAX_API_TOKEN")
CHAT_ID = os.getenv("CHAT_ID", "-81561236299954")

if not MAX_API_TOKEN:
    logger.warning("[INIT] Токен не найден в переменных окружения")
    try:
        from config import MAX_API_TOKEN, CHAT_ID
    except ImportError:
        logger.error("[INIT] КРИТИЧЕСКАЯ ОШИБКА: MAX_API_TOKEN не найден!")
        MAX_API_TOKEN = "INVALID_TOKEN"

logger.info(f"[INIT] Загружен токен: {MAX_API_TOKEN[:10]}...{MAX_API_TOKEN[-10:]}")
logger.info(f"[INIT] CHAT_ID: {CHAT_ID}")

app = Flask(__name__)

logger.info("[INIT] Инициализация базы данных...")
init_db()
logger.info("[INIT] База данных готова!")

logger.info("[INIT] Запуск планировщика...")
start_scheduler(lambda chat_id, text, user_id=None: api_send(chat_id, text, user_id))
logger.info("[INIT] Планировщик запущен!")


def api_send(chat_id, text, user_id=None, buttons=None):
    """Отправка сообщения. Если указан user_id — в ЛС, иначе в чат."""
    api_url = "https://platform-api2.max.ru/messages"
    headers = {
        "Authorization": MAX_API_TOKEN,
        "Content-Type": "application/json"
    }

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
        logger.info(f"[API SEND] params={params}, text={text[:50]}...")
        response = requests.post(api_url, params=params, json=payload, headers=headers, timeout=10, verify=False)
        logger.info(f"[API SEND] Статус: {response.status_code}, Ответ: {response.text[:150]}")
    except Exception as e:
        logger.error(f"[API SEND] Ошибка: {e}")


def api_delete(chat_id, message_id):
    api_url = f"https://platform-api2.max.ru/messages/{message_id}"
    headers = {"Authorization": MAX_API_TOKEN}

    try:
        logger.info(f"[API DELETE] Удаляю сообщение {message_id}")
        response = requests.delete(api_url, headers=headers, timeout=10, verify=False)
        logger.info(f"[API DELETE] Статус: {response.status_code}")
        return response.status_code == 200
    except Exception as e:
        logger.error(f"[API DELETE] Ошибка: {e}")
        return False


def notify_voters_about_vote(vote_data, api_send_func):
    """Отправляет уведомления всем модераторам о новом голосовании."""
    vote_id = vote_data["vote_id"]
    target_rank = vote_data["rank_name"]
    candidate = vote_data["candidate"]
    ends_at = vote_data["ends_at"]
    voters = vote_data["voters"]

    candidate_name = candidate["username"]
    candidate_id = str(candidate["user_id"])

    hours = int((ends_at - __import__('datetime').datetime.now()).total_seconds() // 3600)

    for voter in voters:
        voter_id = str(voter["user_id"])

        # Не уведомляем самого кандидата
        if voter_id == candidate_id:
            continue

        text = f"""🗳️ **Новое голосование за повышение!**

👤 Кандидат: **{candidate_name}** (ID: {candidate_id})
🏅 Запрашиваемый ранг: **{target_rank}**
⭐ XP: {candidate['xp']} | 🤝 Приглашений: {candidate['invites_total']} | ⭐ Репутация: {candidate['reputation']}

⏰ Голосование действует **{hours} часов**

Твоё решение:"""

        buttons = [
            [{"type": "callback", "text": "✅ Повысить", "payload": f"prom_yes_{vote_id}"}],
            [{"type": "callback", "text": "❌ Отказать", "payload": f"prom_no_{vote_id}"}]
        ]

        # Отправляем в ЛС каждому модератору
        api_send_func(None, text, user_id=voter_id, buttons=buttons)


@app.route("/webhook", methods=["POST"])
def webhook():
    data = request.get_json(force=True)
    update_type = data.get("update_type")

    logger.info(f"[WEBHOOK] Получено событие: {update_type}")

    if update_type == "message_callback":
        callback = data.get("callback", {})
        callback_data = callback.get("payload", "")
        user = callback.get("user", {})
        user_id = user.get("user_id")

        message = data.get("message", {})
        recipient = message.get("recipient", {})
        chat_id = recipient.get("chat_id")

        if user_id and callback_data:
            logger.info(f"[CALLBACK] Пользователь {user_id} нажал: {callback_data}")

            # ⬇️ Обработка голосования за повышение
            if callback_data.startswith("prom_yes_") or callback_data.startswith("prom_no_"):
                parts = callback_data.split("_")
                choice = "yes" if parts[1] == "yes" else "no"
                vote_id = int(parts[2])

                reply = handle_promotion_vote(user_id, vote_id, choice, api_send_func=api_send)

                # Отвечаем в ЛС модератору
                if reply:
                    api_send(None, reply, user_id=user_id)
            else:
                reply = handle_callback(user_id, callback_data)
                if reply and chat_id:
                    if isinstance(reply, dict):
                        api_send(chat_id, reply["text"], buttons=reply.get("buttons"))
                    else:
                        api_send(chat_id, reply)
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
        message_id = body.get("mid")

        if not user_id or not chat_id:
            return jsonify({"ok": True})

        logger.info(f"[WEBHOOK] Сообщение от {user_id} ({username}): {text}")

        reply = None

        if text.startswith("/старт"):
            reply = cmd_start(user_id, username)
        elif text.startswith("/магазин"):
            reply = cmd_shop(user_id)
        elif text.startswith("/купить "):
            args = text.split(maxsplit=1)
            item = args[1].strip() if len(args) > 1 else ""
            reply = cmd_buy(user_id, item)
        elif text.startswith("/повысить"):
            # ⬇️ Обработка повышения с возможным голосованием
            result, needs_vote, _ = cmd_promote(user_id)

            if needs_vote:
                # Запускаем голосование
                notify_voters_about_vote(result, api_send)

                # Отвечаем кандидату в чат
                rank_name = result["rank_name"]
                hours = int((result["ends_at"] - __import__('datetime').datetime.now()).total_seconds() // 3600)
                reply = f"""🗳️ **За твоё повышение запущено голосование!**

🏅 Запрашиваемый ранг: **{rank_name}**
⏰ Голосование продлится **{hours} часов**

Модераторы получили уведомление в личные сообщения. Ожидай решения! 🤞"""
            else:
                reply = result

        elif text.startswith("/достижения"):
            reply = cmd_achievements(user_id)
        elif text.startswith("/прогресс"):
            reply = cmd_progress(user_id)
        else:
            reply = on_message(user_id, text, fingerprint, message_id=message_id,
                               api_send_func=api_send, api_delete_func=api_delete, chat_id=chat_id)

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

        logger.info(f"[INVITE DEBUG] chat_id={chat_id}, inviter_id={inviter_id}, new_id={new_id}")

        if inviter_id and new_id and chat_id:
            msg = on_invite(str(inviter_id), str(new_id), api_send_func=api_send, chat_id=str(chat_id))
            if msg:
                api_send(str(chat_id), msg)
    else:
        logger.warning(f"[WEBHOOK] Неизвестное событие: {update_type}")

    return jsonify({"ok": True})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)