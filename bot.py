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
    logger.warning("[INIT] Токен не найден в переменных окружения, пытаюсь загрузить из config.py")
    try:
        from config import MAX_API_TOKEN, CHAT_ID
    except ImportError:
        logger.error("[INIT] КРИТИЧЕСКАЯ ОШИБКА: MAX_API_TOKEN не найден нигде!")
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
    """Отправка сообщения в MAX API с поддержкой inline-кнопок."""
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

    payload = {
        "text": text
    }

    if buttons:
        payload["attachments"] = [{
            "type": "inline_keyboard",
            "payload": {
                "buttons": buttons
            }
        }]

    try:
        logger.info(f"[API SEND] Отправляю: params={params}, text={text[:50]}...")
        response = requests.post(api_url, params=params, json=payload, headers=headers, timeout=10, verify=False)
        logger.info(f"[API SEND] Статус: {response.status_code}, Ответ: {response.text[:150]}")
    except Exception as e:
        logger.error(f"[API SEND] Ошибка: {e}")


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
            logger.info(f"[CALLBACK] Пользователь {user_id} нажал кнопку: {callback_data}")
            reply = handle_callback(user_id, callback_data)

            if reply and chat_id:
                if isinstance(reply, dict):
                    api_send(chat_id, reply["text"], user_id=user_id, buttons=reply.get("buttons"))
                else:
                    api_send(chat_id, reply, user_id=user_id)
            else:
                logger.warning("[CALLBACK] Обработчик не вернул ответ или chat_id отсутствует")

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

        if not user_id:
            logger.warning("[WEBHOOK] Пропуск события без user_id")
            return jsonify({"ok": True})

        logger.info(f"[WEBHOOK] Обработка сообщения от {user_id} ({username}): {text}")

        reply = None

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
            # ⬇️ Передаём api_send и chat_id в on_message для оповещений
            reply = on_message(user_id, text, fingerprint, api_send_func=api_send, chat_id=chat_id)

        if reply:
            if isinstance(reply, dict):
                api_send(chat_id, reply["text"], user_id=user_id, buttons=reply.get("buttons"))
            else:
                api_send(chat_id, reply, user_id=user_id)
        else:
            logger.info("[WEBHOOK] Сообщение обработано (без текстового ответа)")

    elif update_type == "chat_member_added":
        message = data.get("message", {})
        recipient = message.get("recipient", {})
        chat_id = recipient.get("chat_id")

        inviter = data.get("added_by", {}).get("id")
        new_id = data.get("member", {}).get("id")
        fingerprint = data.get("fingerprint")

        if inviter and new_id and chat_id:
            msg = on_invite(inviter, new_id, fingerprint)
            api_send(chat_id, msg, user_id=new_id)
    else:
        logger.warning(f"[WEBHOOK] Неизвестное событие: {update_type}")

    return jsonify({"ok": True})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)