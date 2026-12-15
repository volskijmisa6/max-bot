import os
import sys
import logging
import requests
import urllib3
from datetime import datetime
from flask import Flask, request, jsonify

from handlers import (cmd_start, cmd_shop, cmd_help, cmd_profile, cmd_mute,
                      cmd_unmute, cmd_who_is, cmd_statistics, on_message,
                      on_invite, handle_callback, cmd_reply_mute)
from database import (init_db, get_user, get_bot_owner, set_bot_owner, is_bot_owner,
                      add_balance, spend, add_reputation, set_rank, save_recent_message)
from config import RANKS, ECONOMY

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

logger.info(f"[INIT] Токен: {MAX_API_TOKEN[:10]}...")
logger.info(f"[INIT] CHAT_ID: {CHAT_ID}")

app = Flask(__name__)

logger.info("[INIT] Инициализация БД...")
init_db()
logger.info("[INIT] БД готова!")


def api_send(chat_id, text, user_id=None, buttons=None, callback_id=None):
    headers = {
        "Authorization": MAX_API_TOKEN,
        "Content-Type": "application/json"
    }

    if callback_id:
        api_url = "https://platform-api2.max.ru/answers"
        params = {"callback_id": callback_id}
        payload = {"message": {"text": text}}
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
        logger.info(f"[API] Статус: {response.status_code}")
    except Exception as e:
        logger.error(f"[API] Ошибка: {e}")


def api_delete(chat_id, message_id):
    api_url = f"https://platform-api2.max.ru/messages/{message_id}"
    headers = {
        "Authorization": MAX_API_TOKEN,
        "Content-Type": "application/json"
    }
    params = {"chat_id": str(chat_id)}

    try:
        response = requests.delete(api_url, params=params, headers=headers, timeout=10, verify=False)
        if response.status_code == 200:
            logger.info(f"[API DELETE] Сообщение {message_id} успешно удалено")
            return True
        else:
            logger.warning(f"[API DELETE] Не удалось удалить {message_id}. Статус: {response.status_code}")
            return False
    except Exception as e:
        logger.error(f"[API DELETE] Ошибка: {e}")
        return False


@app.route("/webhook", methods=["POST"])
def webhook():
    data = request.get_json(force=True)
    update_type = data.get("update_type")

    logger.info(f"[WEBHOOK] Событие: {update_type}")

    if update_type == "message_callback":
        callback = data.get("callback", {})
        callback_data = callback.get("payload", "")
        callback_id = callback.get("callback_id")
        user = callback.get("user", {})
        user_id = user.get("user_id")

        message = data.get("message", {})
        recipient = message.get("recipient", {})
        chat_id = recipient.get("chat_id")

        if user_id and callback_data and chat_id:
            logger.info(f"[CALLBACK] {user_id}: {callback_data}")
            reply = handle_callback(chat_id, user_id, callback_data)

            if reply:
                if isinstance(reply, dict):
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
        username = sender.get("name") or sender.get("username") or "Пользователь"
        message_id = body.get("mid")

        if not user_id or not chat_id:
            return jsonify({"ok": True})

        # ⬇️ СОХРАНЯЕМ message_id для возможности reply-мутов
        if message_id:
            save_recent_message(chat_id, message_id, user_id)

        logger.info(f"[MSG] {user_id} ({username}): {text}")

        reply = None

        if text.startswith("/старт"):
            reply = cmd_start(chat_id, user_id, username)
        elif text.startswith("/профиль"):
            reply = cmd_profile(chat_id, user_id)
        elif text.startswith("/магазин"):
            reply = cmd_shop(chat_id, user_id)
        elif text.startswith("/помощь") or text.startswith("/помощ") or text.startswith("/help"):
            reply = cmd_help(chat_id, user_id)

        # ⬇️ НОВАЯ ЛОГИКА: /мут с reply или без
        elif text.startswith("/мут"):
            reply_to = body.get("reply_to", {})
            reply_message_id = reply_to.get("mid") if reply_to else None

            if reply_message_id:
                # Reply-мут: мутим автора сообщения, на которое отвечают
                result = cmd_reply_mute(chat_id, user_id, reply_message_id)

                if isinstance(result, dict):
                    # Удаляем сообщение нарушителя
                    if api_delete(chat_id, reply_message_id):
                        reply = result["text"] + "\n🗑️ Сообщение нарушителя удалено."
                    else:
                        reply = result["text"] + "\n⚠️ Не удалось удалить сообщение (проверь права бота в чате)."
                else:
                    reply = result
            else:
                # Старый формат: /мут <user_id> <часы>
                args = text.split(maxsplit=2)
                if len(args) >= 3:
                    reply = cmd_mute(chat_id, user_id, args[1].strip(), args[2].strip())
                elif len(args) == 2:
                    reply = cmd_mute(chat_id, user_id, args[1].strip(), "1")
                else:
                    reply = "❌ Ответь на сообщение нарушителя и напиши `/мут`, или используй формат: `/мут <user_id> <часы>`"

        elif text.startswith("/размут "):
            args = text.split(maxsplit=1)
            if len(args) > 1:
                reply = cmd_unmute(chat_id, user_id, args[1].strip())
            else:
                reply = "❌ Формат: `/размут <user_id>`"

        elif text.startswith("/назначить_владельца"):
            current_owner = get_bot_owner(chat_id)
            if current_owner:
                reply = f"❌ Владелец уже назначен: ID {current_owner}"
            else:
                set_bot_owner(chat_id, user_id)
                reply = "✅ Теперь ты владелец бота! Используй /помощь для списка команд."

        elif text.startswith("/выдать "):
            if not is_bot_owner(user_id, chat_id):
                reply = "❌ Только владелец может выдавать валюту!"
            else:
                args = text.split(maxsplit=3)
                if len(args) >= 4:
                    target_id = args[1]
                    currency_type = args[2]
                    try:
                        amount = int(args[3])
                        target_user = get_user(chat_id, target_id)

                        if not target_user:
                            reply = "❌ Пользователь не найден в этом чате"
                        elif currency_type == "монеты":
                            add_balance(chat_id, target_id, amount)
                            reply = f"✅ Пользователю **{target_user.get('username') or target_id}** выдано **{amount}** монет"
                        elif currency_type == "репутация":
                            add_reputation(chat_id, target_id, amount)
                            reply = f"✅ Пользователю **{target_user.get('username') or target_id}** выдано **{amount}** репутации"
                        else:
                            reply = "❌ Доступные типы: монеты, репутация"
                    except:
                        reply = "❌ Формат: `/выдать <user_id> <тип> <сумма>`"
                else:
                    reply = "❌ Формат: `/выдать <user_id> <тип> <сумма>`"

        elif text.startswith("/забрать "):
            if not is_bot_owner(user_id, chat_id):
                reply = "❌ Только владелец может забирать валюту!"
            else:
                args = text.split(maxsplit=3)
                if len(args) >= 4:
                    target_id = args[1]
                    currency_type = args[2]
                    try:
                        amount = int(args[3])
                        target_user = get_user(chat_id, target_id)

                        if not target_user:
                            reply = "❌ Пользователь не найден в этом чате"
                        elif currency_type == "монеты":
                            add_balance(chat_id, target_id, -amount)
                            reply = f"🚫 У пользователя **{target_user.get('username') or target_id}** изъято **{amount}** монет"
                        elif currency_type == "репутация":
                            add_reputation(chat_id, target_id, -amount)
                            reply = f"🚫 У пользователя **{target_user.get('username') or target_id}** изъято **{amount}** репутации"
                        else:
                            reply = "❌ Доступные типы: монеты, репутация"
                    except:
                        reply = "❌ Формат: `/забрать <user_id> <тип> <сумма>`"
                else:
                    reply = "❌ Формат: `/забрать <user_id> <тип> <сумма>`"

        elif text.startswith("/назначить "):
            if not is_bot_owner(user_id, chat_id):
                reply = "❌ Только владелец может назначать роли!"
            else:
                args = text.split(maxsplit=2)
                if len(args) >= 3:
                    target_id = args[1]
                    rank_name = args[2]
                    valid_ranks = [r["name"] for r in RANKS]
                    if rank_name in valid_ranks:
                        set_rank(chat_id, target_id, rank_name)
                        target_user = get_user(chat_id, target_id)
                        target_name = target_user.get('username') if target_user else target_id
                        reply = f"✅ Пользователю **{target_name}** назначена роль **{rank_name}**"
                    else:
                        reply = f"❌ Недопустимая роль. Доступные: {', '.join(valid_ranks)}"
                else:
                    reply = "❌ Формат: `/назначить <user_id> <роль>`"

        elif text.startswith("/статистика"):
            if not is_bot_owner(user_id, chat_id):
                reply = "❌ Только владелец может просматривать статистику!"
            else:
                reply = cmd_statistics(chat_id, user_id)

        elif text.startswith("/кто "):
            query = text.split(maxsplit=1)[1].strip()
            reply = cmd_who_is(chat_id, query)

        else:
            on_message(chat_id, user_id, text, username=username, message_id=message_id,
                       api_send_func=api_send, api_delete_func=api_delete)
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
        new_username = new_user.get("name") or new_user.get("username")

        inviter = get_user(str(chat_id), str(inviter_id)) if inviter_id else None
        inviter_username = inviter.get("username") if inviter else None

        if inviter_id and new_id and chat_id:
            msg = on_invite(str(chat_id), str(inviter_id), str(new_id),
                            inviter_username=inviter_username,
                            new_username=new_username,
                            api_send_func=api_send)
            if msg:
                api_send(str(chat_id), msg)

    return jsonify({"ok": True})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)