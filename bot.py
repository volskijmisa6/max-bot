import os
import sys
import logging
import requests
import urllib3
from flask import Flask, request, jsonify

from handlers import cmd_start, cmd_shop, cmd_buy, cmd_promote, cmd_achievements, cmd_progress, on_message, on_invite, \
    handle_callback
from scheduler import start_scheduler
from database import init_db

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
    """Отправка сообщения в общий чат через chat_id."""
    api_url = "https://platform-api2.max.ru/messages"
    headers = {
        "Authorization": MAX_API_TOKEN,
        "Content-Type": "application/json"
    }

    # Отправляем строго в chat_id (общий чат), чтобы все видели ответ
    params = {"chat_id": str(chat_id)}

    payload = {"text": text}

    if buttons:
        payload["attachments"] = [{
            "type": "inline_keyboard",
            "payload": {"buttons": buttons}
        }]

    try:
        logger.info(f"[API SEND] Отправляю в чат {chat_id}: {text[:50]}...")
        response = requests.post(api_url, params=params, json=payload, headers=headers, timeout=10, verify=False)
        logger.info(f"[API SEND] Статус: {response.status_code}, Ответ: {response.text[:150]}")
    except Exception as e:
        logger.error(f"[API SEND] Ошибка: {e}")


@app.route("/webhook", methods=["POST"])
def webhook():
    data = request.get_json(force=True)
    update_type = data.get("update_type")

    logger.info(f"[WEBHOOK] Получено событие: {update_type}")

    # 1. Обработка кнопок
    if update_type == "message_callback":
        callback = data.get("callback", {})
        callback_data = callback.get("payload", "")
        user = callback.get("user", {})
        user_id = user.get("user_id")

        message = data.get("message", {})
        recipient = message.get("recipient", {})
        chat_id = recipient.get("chat_id")

        if user_id and callback_data:
            logger.info(f"[CALLBACK] Пользователь {user_id} нажал кнопку: {callback_data}")
            reply = handle_callback(user_id, callback_data)

            if reply and chat_id:
                if isinstance(reply, dict):
                    api_send(chat_id, reply["text"], buttons=reply.get("buttons"))
                else:
                    api_send(chat_id, reply)

        return jsonify({"ok": True})

    # 2. Обработка сообщений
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
            logger.warning("[WEBHOOK] Пропуск события без user_id или chat_id")
            return jsonify({"ok": True})

        logger.info(f"[WEBHOOK] Обработка сообщения от {user_id} ({username}): {text}")

        reply = None

        # Защита: команды применяются только к тому, кто их написал (user_id из sender)
        if text.startswith("/start"):
            reply = cmd_start(user_id, username)
        elif text.startswith("/shop"):
            reply = cmd_shop(user_id)
        elif text.startswith("/buy "):
            args = text.split(maxsplit=1)
            item = args[1].strip() if len(args) > 1 else ""
            reply = cmd_buy(user_id, item)
        elif text.startswith("/promote"):
            reply = cmd_promote(user_id)
        elif text.startswith("/achievements"):
            reply = cmd_achievements(user_id)
        elif text.startswith("/progress"):
            reply = cmd_progress(user_id)
        else:
            reply = on_message(user_id, text, fingerprint, api_send_func=api_send, chat_id=chat_id)

        if reply:
            if isinstance(reply, dict):
                api_send(chat_id, reply["text"], buttons=reply.get("buttons"))
            else:
                api_send(chat_id, reply)

    # 3. ⬇️ ИСПРАВЛЕНО: Правильный разбор события добавления участника
    elif update_type == "user_added":
        # В MAX API это событие не содержит блока "message", данные лежат в корне
        chat_id = data.get("chat_id")
        inviter_id = data.get("inviter_id")
        new_user = data.get("user", {})
        new_id = new_user.get("user_id")
        fingerprint = data.get("fingerprint")

        if inviter_id and new_id and chat_id:
            logger.info(f"[INVITE] Пользователь {inviter_id} пригласил {new_id} в чат {chat_id}")
            msg = on_invite(inviter_id, new_id, fingerprint, api_send_func=api_send, chat_id=chat_id)
            if msg:
                api_send(chat_id, msg)
    else:
        logger.warning(f"[WEBHOOK] Неизвестное событие: {update_type}")

    return jsonify({"ok": True})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)