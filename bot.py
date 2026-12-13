import os
import sys
import logging
import requests
import urllib3
from flask import Flask, request, jsonify

from handlers import cmd_start, cmd_shop, cmd_buy, cmd_promote, cmd_achievements, cmd_progress, on_message, on_invite
from scheduler import start_scheduler
from database import init_db

# Настройка логирования
logging.basicConfig(
    level=logging.INFO,
    format='[%(asctime)s] %(levelname)s: %(message)s',
    stream=sys.stderr
)
logger = logging.getLogger(__name__)

# Отключаем предупреждение о сертификате Минцифры
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# Загружаем настройки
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

# Инициализируем базу СРАЗУ при импорте (для Render/gunicorn)
logger.info("[INIT] Инициализация базы данных...")
init_db()
logger.info("[INIT] База данных готова!")

# Запускаем планировщик
logger.info("[INIT] Запуск планировщика...")
start_scheduler(lambda chat_id, text, user_id=None: api_send(chat_id, text, user_id))
logger.info("[INIT] Планировщик запущен!")


def api_send(chat_id, text, user_id=None):
    """Реальная отправка сообщения в MAX API."""
    api_url = "https://platform-api2.max.ru/messages"
    headers = {
        "Authorization": MAX_API_TOKEN,
        "Content-Type": "application/json"
    }

    # ⚠️ КРИТИЧЕСКИ ВАЖНО: В MAX API user_id или chat_id передаются в URL как query-параметры!
    params = {}
    if user_id:
        params["user_id"] = str(user_id)
    elif chat_id:
        params["chat_id"] = str(chat_id)

    payload = {
        "text": text
    }

    try:
        logger.info(f"[API SEND] Отправляю: params={params}, text={text[:50]}...")
        # Передаем params в URL, а json в тело запроса
        response = requests.post(api_url, params=params, json=payload, headers=headers, timeout=10, verify=False)
        logger.info(f"[API SEND] Статус: {response.status_code}, Ответ: {response.text[:150]}")
    except Exception as e:
        logger.error(f"[API SEND] Ошибка: {e}")


@app.route("/webhook", methods=["POST"])
def webhook():
    data = request.get_json(force=True)
    update_type = data.get("update_type")

    logger.info(f"[WEBHOOK] Получено событие: {update_type}")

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

        # ⚠️ ИГНОРИРУЕМ события без user_id (например, системные bot_started), чтобы не было краша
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
            reply = on_message(user_id, text, fingerprint)

        if reply:
            logger.info(f"[WEBHOOK] Отвечаю пользователю: {reply[:50]}...")
            # Передаем user_id отправителя, чтобы бот ответил именно ему в личные сообщения
            api_send(chat_id, reply, user_id=user_id)
        else:
            logger.warning("[WEBHOOK] Команда не вернула ответ")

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