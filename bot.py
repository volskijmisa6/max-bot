import os
import requests
import urllib3
from flask import Flask, request, jsonify

from handlers import cmd_start, cmd_shop, cmd_buy, cmd_promote, cmd_achievements, cmd_progress, on_message, on_invite
from scheduler import start_scheduler
from database import init_db

# Отключаем предупреждение о небезопасном запросе (необходимо для сертификата Минцифры на Render)
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# Загружаем настройки: сначала из переменных окружения (Render), если их нет — из config.py
try:
    from config import MAX_API_TOKEN, CHAT_ID
except ImportError:
    MAX_API_TOKEN = os.getenv("MAX_API_TOKEN", "YOUR_TOKEN_HERE")
    CHAT_ID = os.getenv("CHAT_ID", "-81561236299954")

# Исправлено: должно быть __name__
app = Flask(__name__)


def api_send(text):
    """Реальная отправка сообщения в чат через MAX Bot API."""
    api_url = "https://platform-api2.max.ru/messages"
    headers = {
        "Authorization": MAX_API_TOKEN,
        "Content-Type": "application/json"
    }
    payload = {
        "chat_id": CHAT_ID,
        "text": text
    }

    try:
        # verify=False критически важен для работы с API MAX на зарубежных серверах (Render)
        response = requests.post(api_url, json=payload, headers=headers, timeout=10, verify=False)
        if response.status_code != 200:
            print(f"[BOT API ERROR] Статус: {response.status_code}, Ответ: {response.text}")
    except Exception as e:
        print(f"[BOT API EXCEPTION] Ошибка при отправке: {e}")


@app.route("/webhook", methods=["POST"])
def webhook():
    data = request.get_json(force=True)
    event = data.get("event")

    # MAX API использует именно такие названия событий (исправлено с message.new)
    if event in ["message_created", "bot_started"]:
        text = data.get("text", "").strip()

        # Безопасное извлечение данных (защита от краша, если структура unexpected)
        from_user = data.get("from", {})
        user_id = from_user.get("id", "unknown")
        username = from_user.get("name", "Пользователь")
        fingerprint = data.get("fingerprint")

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
            api_send(reply)

    # Обработка приглашений (если включишь это событие в update_types в будущем)
    elif event == "chat_member_added":
        inviter = data.get("added_by", {}).get("id")
        new_id = data.get("member", {}).get("id")
        fingerprint = data.get("fingerprint")
        if inviter and new_id:
            msg = on_invite(inviter, new_id, fingerprint)
            api_send(msg)

    # MAX API ожидает ответ 200 OK, чтобы понять, что вебхук доставлен успешно
    return jsonify({"ok": True})


# Исправлено: должно быть __name__ == "__main__"
if __name__ == "__main__":
    init_db()
    start_scheduler(api_send)
    # Эта строка нужна для локального запуска. На Render используется gunicorn, он её игнорирует.
    app.run(host="0.0.0.0", port=5000)