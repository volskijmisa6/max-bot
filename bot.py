from flask import Flask, request, jsonify
from handlers import cmd_start, cmd_shop, cmd_buy, cmd_promote, cmd_achievements, cmd_progress, on_message, on_invite
from scheduler import start_scheduler
from database import init_db

app = Flask(__name__)

def api_send(text):
    """Заглушка — замените на реальный вызов MAX API."""
    print(f"[BOT -> CHAT]: {text}")

@app.route("/webhook", methods=["POST"])
def webhook():
    data = request.get_json(force=True)
    event = data.get("event")

    if event == "message_created":
        text = data.get("text", "").strip()
        user_id = data["from"]["id"]
        username = data["from"].get("name")
        fingerprint = data.get("fingerprint")
        reply = None

        if text.startswith("/start"):
            reply = cmd_start(user_id, username)
        elif text.startswith("/shop"):
            reply = cmd_shop(user_id)
        elif text.startswith("/buy "):
            reply = cmd_buy(user_id, text.split(maxsplit=1)[1].strip())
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

    elif event == "chat_member_added":
        inviter = data.get("added_by", {}).get("id")
        new_id = data["member"]["id"]
        fingerprint = data.get("fingerprint")
        msg = on_invite(inviter, new_id, fingerprint)
        api_send(msg)

    return jsonify({"ok": True})


if __name__ == "__main__":
    init_db()
    start_scheduler(api_send)