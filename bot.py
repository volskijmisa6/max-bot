import os
import sys
import logging
import requests
import urllib3
from datetime import datetime
from flask import Flask, request, jsonify

from handlers import (cmd_start, cmd_shop, cmd_help, cmd_profile, cmd_mute, cmd_unmute,
                      cmd_who_is, cmd_statistics, on_message, on_invite, handle_callback,
                      cmd_reply_mute, cmd_gift, cmd_top, cmd_achievements,
                      cmd_roulette, cmd_dice, cmd_pet_buy, cmd_transfer_owner,
                      cmd_quests, cmd_work_menu, cmd_draw_lottery)
from database import (init_db, get_user, get_bot_owner, set_bot_owner, is_bot_owner,
                      add_balance, spend, set_rank, save_recent_message,
                      buy_pet, update_quest_progress)
from config import RANKS, PETS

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

# ⬇️ СПИСОК ДЛЯ ЗАЩИТЫ ОТ ДУБЛЕЙ
processed_messages = set()

app = Flask(__name__)
logger.info("[INIT] Инициализация БД...")
init_db()
logger.info("[INIT] БД готова!")


def api_send(chat_id, text, user_id=None, buttons=None, callback_id=None, reply_to_mid=None):
    headers = {"Authorization": MAX_API_TOKEN, "Content-Type": "application/json"}
    if callback_id:
        api_url = "https://platform-api2.max.ru/answers"
        params = {"callback_id": callback_id}
        payload = {"message": {"text": text}}
        if buttons:
            payload["message"]["attachments"] = [{"type": "inline_keyboard", "payload": {"buttons": buttons}}]
    else:
        api_url = "https://platform-api2.max.ru/messages"
        params = {}
        if user_id:
            params["user_id"] = str(user_id)
        elif chat_id:
            params["chat_id"] = str(chat_id)

        payload = {"text": text}
        if reply_to_mid:
            payload["reply_to_message_id"] = str(reply_to_mid)

        if buttons:
            payload["attachments"] = [{"type": "inline_keyboard", "payload": {"buttons": buttons}}]

    try:
        response = requests.post(api_url, params=params, json=payload, headers=headers, timeout=10, verify=False)
        logger.info(f"[API] Статус: {response.status_code}")
    except Exception as e:
        logger.error(f"[API] Ошибка: {e}")


def api_delete(chat_id, message_id):
    """Удаляет сообщение из чата согласно документации MAX API."""
    if not message_id:
        return False

    api_url = "https://platform-api2.max.ru/messages"
    params = {"message_id": str(message_id)}
    headers = {
        "Authorization": MAX_API_TOKEN,
        "Content-Type": "application/json"
    }

    try:
        response = requests.delete(api_url, params=params, headers=headers, timeout=10, verify=False)
        if response.status_code == 200:
            result = response.json()
            return result.get("success") is True
        return False
    except Exception as e:
        logger.error(f"[API DELETE] Ошибка: {e}")
        return False


@app.route("/webhook", methods=["POST"])
def webhook():
    logger.info("=" * 50)
    logger.info("[WEBHOOK] === NEW REQUEST RECEIVED ===")

    try:
        data = request.get_json(force=True)
        update_type = data.get("update_type")
        logger.info(f"[WEBHOOK] update_type: {update_type}")

        if update_type == "message_callback":
            logger.info("[WEBHOOK] Processing message_callback")
            callback = data.get("callback", {})
            callback_data = callback.get("payload", "")
            callback_id = callback.get("callback_id")
            user = callback.get("user", {})
            user_id = user.get("user_id")
            message = data.get("message", {})
            chat_id = message.get("recipient", {}).get("chat_id")

            logger.info(f"[WEBHOOK] callback_data: {callback_data}, user_id: {user_id}")

            if user_id and callback_data and chat_id:
                reply = handle_callback(chat_id, user_id, callback_data)
                if reply:
                    if isinstance(reply, dict):
                        api_send(chat_id, reply["text"], buttons=reply.get("buttons"), callback_id=callback_id)
                    else:
                        api_send(chat_id, reply, callback_id=callback_id)
            return jsonify({"ok": True})

        if update_type in ["message_created", "bot_started"]:
            logger.info("[WEBHOOK] Processing message_created")
            message = data.get("message", {})
            body = message.get("body", {})

            # Получаем уникальный ID сообщения
            msg_id = body.get("mid") or body.get("message_id")

            # ⬇️ ПРОВЕРКА НА ДУБЛЬ
            if msg_id and msg_id in processed_messages:
                logger.info(f"[WEBHOOK] Duplicate message ignored: {msg_id}")
                return jsonify({"ok": True})

            # Если ID есть, добавляем его в список
            if msg_id:
                processed_messages.add(msg_id)
                # Очищаем список, если он стал слишком большим (чтобы не забивать память)
                if len(processed_messages) > 1000:
                    processed_messages.clear()

            sender = message.get("sender", {})
            recipient = message.get("recipient", {})

            text = body.get("text", "").strip()
            chat_id = recipient.get("chat_id")
            user_id = sender.get("user_id")
            username = sender.get("name") or sender.get("username") or "Пользователь"
            current_message_id = msg_id

            logger.info(f"[WEBHOOK] text: {text[:50]}, user_id: {user_id}, chat_id: {chat_id}")

            if not user_id or not chat_id:
                logger.warning("[WEBHOOK] Missing user_id or chat_id")
                return jsonify({"ok": True})

            if current_message_id:
                save_recent_message(chat_id, current_message_id, user_id)

            reply = None

            if text.startswith("/старт"):
                logger.info("[WEBHOOK] Command: /старт")
                reply = cmd_start(chat_id, user_id, username)
            elif text.startswith("/профиль"):
                logger.info("[WEBHOOK] Command: /профиль")
                reply = cmd_profile(chat_id, user_id)
            elif text.startswith("/магазин"):
                logger.info("[WEBHOOK] Command: /магазин")
                reply = cmd_shop(chat_id, user_id)
            elif text.startswith("/помощь") or text.startswith("/help"):
                logger.info("[WEBHOOK] Command: /помощь")
                reply = cmd_help(chat_id, user_id)
            elif text.startswith("/квесты"):
                logger.info("[WEBHOOK] Command: /квесты")
                reply = cmd_quests(chat_id, user_id)
            elif text.startswith("/топ"):
                logger.info("[WEBHOOK] Command: /топ")
                reply = cmd_top(chat_id, user_id)
            elif text.startswith("/достижения"):
                logger.info("[WEBHOOK] Command: /достижения")
                reply = cmd_achievements(chat_id, user_id)
            elif text.startswith("/работа"):
                logger.info("[WEBHOOK] Command: /работа")
                reply = cmd_work_menu(chat_id, user_id)

            # Казино
            elif text.startswith("/рулетка "):
                try:
                    bet = int(text.split()[1])
                    reply = cmd_roulette(chat_id, user_id, bet)
                except:
                    reply = "❌ Формат: `/рулетка <ставка>`"
            elif text.startswith("/кости "):
                try:
                    parts = text.split()
                    bet = int(parts[1])
                    guess = int(parts[2])
                    reply = cmd_dice(chat_id, user_id, bet, guess)
                except:
                    reply = "❌ Формат: `/кости <ставка> <число 1-6>`"

            # Питомцы
            elif text.startswith("/купить_питомца "):
                try:
                    parts = text.split(maxsplit=2)
                    pet_type = parts[1]
                    pet_name = parts[2] if len(parts) > 2 else None
                    success, msg = buy_pet(chat_id, user_id, pet_type, pet_name)
                    reply = f"{'✅' if success else '❌'} {msg}"
                except:
                    reply = "❌ Формат: `/купить_питомца <тип> [имя]`"

            # Подарки
            elif text.startswith("/подарок "):
                try:
                    parts = text.split()
                    target_id = parts[1]
                    amount = int(parts[2])
                    reply = cmd_gift(chat_id, user_id, target_id, amount)
                except:
                    reply = "❌ Формат: `/подарок <ID> <сумма>`"

            # ⬇️ МУТЫ (ПРАВИЛЬНАЯ ЛОГИКА: ищем в message.link)
            elif text.startswith("/мут"):
                logger.info("[WEBHOOK] Command: /мут")
                reply_message_id = None

                # MAX API хранит информацию об ответе в message.link
                link = message.get("link")
                if link and link.get("type") == "reply":
                    reply_message_id = link.get("message", {}).get("mid")
                    logger.info(f"[WEBHOOK] Found reply_message_id: {reply_message_id}")

                if reply_message_id:
                    # Мут через ответ на сообщение
                    result = cmd_reply_mute(chat_id, user_id, reply_message_id)
                    if isinstance(result, dict):
                        api_delete(chat_id, reply_message_id)  # Тихо удаляем сообщение нарушителя
                        # Отвечаем модератору на его команду
                        api_send(chat_id, result["text"], reply_to_mid=current_message_id)
                    else:
                        api_send(chat_id, result, reply_to_mid=current_message_id)
                else:
                    # Ручной мут: /мут <ID> <часы>
                    args = text.split(maxsplit=2)
                    if len(args) >= 3:
                        reply = cmd_mute(chat_id, user_id, args[1].strip(), args[2].strip())
                    elif len(args) == 2:
                        reply = cmd_mute(chat_id, user_id, args[1].strip(), "1")
                    else:
                        reply = "❌ Ответь на сообщение + `/мут` или `/мут <ID> <часы>`"

                    if reply:
                        api_send(chat_id, reply)

            elif text.startswith("/размут "):
                args = text.split(maxsplit=1)
                if len(args) > 1:
                    reply = cmd_unmute(chat_id, user_id, args[1].strip())
                    if reply: api_send(chat_id, reply)

            # Передача прав владельца
            elif text.startswith("/передать_владельца"):
                args = text.split(maxsplit=1)
                if len(args) > 1:
                    new_owner_id = args[1].strip()
                    reply = cmd_transfer_owner(chat_id, user_id, new_owner_id)
                    if reply: api_send(chat_id, reply)
                else:
                    api_send(chat_id, "❌ Формат: `/передать_владельца <ID>`")

            # Команды владельца
            elif text.startswith("/назначить_владельца"):
                current_owner = get_bot_owner(chat_id)
                if current_owner:
                    api_send(chat_id, f"❌ Владелец уже назначен: ID {current_owner}")
                else:
                    set_bot_owner(chat_id, user_id)
                    api_send(chat_id, "✅ Теперь ты владелец!")
            elif text.startswith("/выдать "):
                if not is_bot_owner(user_id, chat_id):
                    api_send(chat_id, "❌ Только владелец!")
                else:
                    try:
                        parts = text.split()
                        target_id = parts[1]
                        amount = int(parts[2])
                        add_balance(chat_id, target_id, amount)
                        target = get_user(chat_id, target_id)
                        api_send(chat_id, f"✅ **{target.get('username') or target_id}** получил **{amount}** монет")
                    except:
                        api_send(chat_id, "❌ Формат: `/выдать <ID> <сумма>`")
            elif text.startswith("/забрать "):
                if not is_bot_owner(user_id, chat_id):
                    api_send(chat_id, "❌ Только владелец!")
                else:
                    try:
                        parts = text.split()
                        target_id = parts[1]
                        amount = int(parts[2])
                        add_balance(chat_id, target_id, -amount)
                        target = get_user(chat_id, target_id)
                        api_send(chat_id, f"🚫 У **{target.get('username') or target_id}** изъято **{amount}** монет")
                    except:
                        api_send(chat_id, "❌ Формат: `/забрать <ID> <сумма>`")
            elif text.startswith("/назначить "):
                if not is_bot_owner(user_id, chat_id):
                    api_send(chat_id, "❌ Только владелец!")
                else:
                    try:
                        parts = text.split(maxsplit=2)
                        target_id = parts[1]
                        rank_name = parts[2]
                        valid_ranks = [r["name"] for r in RANKS]
                        if rank_name in valid_ranks:
                            set_rank(chat_id, target_id, rank_name)
                            target = get_user(chat_id, target_id)
                            api_send(chat_id, f"✅ **{target.get('username') or target_id}** → **{rank_name}**")
                        else:
                            api_send(chat_id, f"❌ Доступные: {', '.join(valid_ranks)}")
                    except:
                        api_send(chat_id, "❌ Формат: `/назначить <ID> <роль>`")
            elif text.startswith("/статистика"):
                if not is_bot_owner(user_id, chat_id):
                    api_send(chat_id, "❌ Только владелец!")
                else:
                    stats = cmd_statistics(chat_id, user_id)
                    if isinstance(stats, dict):
                        api_send(chat_id, stats["text"], buttons=stats.get("buttons"))
                    else:
                        api_send(chat_id, stats)
            elif text.startswith("/розыгрыш"):
                reply = cmd_draw_lottery(chat_id, user_id)
                if reply: api_send(chat_id, reply)
            elif text.startswith("/кто "):
                who = cmd_who_is(chat_id, text.split(maxsplit=1)[1].strip())
                api_send(chat_id, who)

            else:
                logger.info("[WEBHOOK] Regular message, calling on_message")
                on_message(chat_id, user_id, text, username=username, message_id=current_message_id,
                           api_send_func=api_send, api_delete_func=api_delete)
                return jsonify({"ok": True})

        elif update_type == "user_added":
            logger.info("[WEBHOOK] Processing user_added")
            chat_id = data.get("chat_id")
            inviter_id = data.get("inviter_id")
            new_user = data.get("user", {})
            new_id = new_user.get("user_id")
            new_username = new_user.get("name") or new_user.get("username")
            inviter = get_user(str(chat_id), str(inviter_id)) if inviter_id else None
            inviter_username = inviter.get("username") if inviter else None

            if inviter_id and new_id and chat_id:
                msg = on_invite(str(chat_id), str(inviter_id), str(new_id),
                                inviter_username=inviter_username, new_username=new_username,
                                api_send_func=api_send)
                if msg:
                    api_send(str(chat_id), msg)

        logger.info(f"[WEBHOOK] reply: {reply}")
        if reply:
            if isinstance(reply, dict):
                api_send(chat_id, reply["text"], buttons=reply.get("buttons"))
            else:
                api_send(chat_id, reply)

    except Exception as e:
        logger.error(f"[WEBHOOK] EXCEPTION: {e}", exc_info=True)
        return jsonify({"ok": False, "error": str(e)})

    logger.info("[WEBHOOK] === REQUEST COMPLETED ===")
    logger.info("=" * 50)
    return jsonify({"ok": True})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)