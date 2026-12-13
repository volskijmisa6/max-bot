import os
import sys
import logging
import requests
import urllib3
from flask import Flask, request, jsonify

from handlers import cmd_start, cmd_shop, cmd_buy, cmd_promote, cmd_achievements, cmd_progress, on_message, on_invite
from scheduler import start_scheduler
from database import init_db

# Настройка логирования (чтобы gunicorn выводил наши print'ы в Render Logs)
logging.basicConfig(
    level=logging.INFO,
    format='[%(asctime)s] %(levelname)s: %(message)s',
    stream=sys.stderr
)
logger = logging.getLogger(__name__)

# Отключаем предупреждение о сертификате Минцифры
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# Загружаем настройки
try:
    from config import MAX_API_TOKEN, CHAT_ID
except ImportError:
    MAX_API_TOKEN = os.getenv("MAX_API_TOKEN", "YOUR_TOKEN_HERE")
    CHAT_ID = os.getenv("CHAT_ID", "-81561236299954")

app = Flask(__name__)


def api_send(chat_id, text):
    """Реальная отправка сообщения в MAX."""
    api_url = "https://platform-api2.max.ru/messages"
    headers = {
        "Authorization": MAX_API_TOKEN,
        "Content-Type": "application/json"
    }
    payload = {
        "chat_id": chat_id,
        "text": text
    }

    try:
        logger.info(f"[API SEND] Отправляю в чат {chat_id}: {text[:50]}...")
        response = requests.post(api_url, json=payload, headers=headers, timeout=10, verify=False)
        logger.info(f"[API SEND] Статус: {response.status_code}, Ответ: {response.text[:100]}")
    except Exception as e:
        logger.error(f"[API SEND] Ошибка: {e}")


@app.route("/webhook", methods=["POST"])
def webhook():
    data = request.get_json(force=True)
    event = data.get("event")

    # ⬇️ ВАЖНО: Логируем ВСЁ, что приходит от MAX, чтобы увидеть реальную структуру
    logger.info(f"[WEBHOOK] Получено событие: {event}")
    logger.info(f"[WEBHOOK] Полные данные: {data}")

    # MAX API может присылать события с разными названиями — обрабатываем все варианты
    if event in ["message_created", "message.new", "bot_started", "message"]:
        text = data.get("text", "").strip()

        # Извлекаем chat_id из события (это надёжнее, чем из переменной окружения)
        chat_id = data.get("chat_id") or data.get("chat", {}).get("id") or CHAT_ID

        from_user = data.get("from", {}) or data.get("sender", {})
        user_id = from_user.get("id", "unknown")
        username = from_user.get("name", "Пользователь")
        fingerprint = data.get("fingerprint")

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
            reply = on_message(user_id, text, fingerprint)

        if reply:
            logger.info(f"[WEBHOOK] Отвечаю пользователю: {reply[:50]}...")
            api_send(chat_id, reply)
        else:
            logger.warning("[WEBHOOK] Команда не вернула ответ")

    elif event in ["chat_member_added", "chat.member.added"]:
        inviter = data.get("added_by", {}).get("id")
        new_id = data.get("member", {}).get("id")
        chat_id = data.get("chat_id") or data.get("chat", {}).get("id") or CHAT_ID
        fingerprint = data.get("fingerprint")
        if inviter and new_id:
            msg = on_invite(inviter, new_id, fingerprint)
            api_send(chat_id, msg)
    else:
        logger.warning(f"[WEBHOOK] Неизвестное событие: {event}")

    return jsonify({"ok": True})


if __name__ == "__main__":
    init_db()
    start_scheduler(api_send)
    app.run(host="0.0.0.0", port=5000)