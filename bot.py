import os
import sys
import logging
import requests
import urllib3
import time
import hashlib
import queue
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor
from requests.adapters import HTTPAdapter
from flask import Flask, request, jsonify

from handlers import (cmd_start, cmd_help, cmd_profile, cmd_mute, cmd_unmute,
                      cmd_who_is, cmd_who_reply, cmd_statistics, on_message, on_invite, handle_callback,
                      cmd_reply_mute, cmd_reply_ban, cmd_ban, cmd_unban, cmd_reply_unban,
                      cmd_duel, cmd_my_rank, cmd_channel_bonus,
                      cmd_channel,
                      cmd_gift, cmd_gift_reply, cmd_top, cmd_top_week, cmd_achievements,
                      cmd_pet_buy, cmd_transfer_owner,
                      cmd_quests, cmd_work_menu, cmd_draw_lottery,
                      cmd_rank_shop, cmd_rank_info, cmd_buy_rank,
                      cmd_quiz, cmd_guess, cmd_knb, cmd_prediction,
                      casino_bet_screen, casino_roulette_play, casino_dice_screen,
                      casino_dice_guess, casino_slots_play, CHANNEL_URL, CHANNEL_BONUS,
                      on_channel_subscribe, on_channel_unsubscribe, lottery_results_text)
from database import (init_db, get_user, get_bot_owner, set_bot_owner, is_bot_owner,
                      add_balance, spend, set_rank, set_mute, save_recent_message,
                      buy_pet, update_quest_progress,
                      get_user_message_ids, clear_user_recent_messages, reset_spam_strikes,
                      grant_daily_channel_bonus, grant_daily_rank_bonus, get_message_author, touch_last_seen,
                      get_lottery_chats_to_draw, draw_lottery, mark_lottery_drawn)
from config import RANKS, PETS, ANTISPAM, GAMES
from antispam import antispam
import games
from hints import start_hint_loop, start_hourly_promo, HOURLY_PROMO, hourly_promo_buttons
import threading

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

# ⬇️ ЖЕСТКАЯ ЗАЩИТА ОТ ДУБЛЕЙ: Храним хеши последних запросов
recent_requests = {}
REQUEST_TIMEOUT = 2  # Игнорировать дубли в течение 2 секунд

app = Flask(__name__)
logger.info("[INIT] Инициализация БД...")
init_db()
logger.info("[INIT] БД готова!")

# Постоянное HTTP-соединение (keep-alive) на поток: не тратим TLS-рукопожатие на каждый запрос
_api_local = threading.local()


def _api_session():
    sess = getattr(_api_local, "session", None)
    if sess is None:
        sess = requests.Session()
        sess.verify = False
        adapter = HTTPAdapter(pool_connections=8, pool_maxsize=32)
        sess.mount("https://", adapter)
        sess.mount("http://", adapter)
        _api_local.session = sess
    return sess


def api_send(chat_id, text, user_id=None, buttons=None, callback_id=None, reply_to_mid=None):
    headers = {"Authorization": MAX_API_TOKEN, "Content-Type": "application/json"}
    if callback_id:
        api_url = "https://platform-api2.max.ru/answers"
        params = {"callback_id": callback_id}
        payload = {"message": {"text": text, "format": "markdown"}}
        if buttons:
            payload["message"]["attachments"] = [{"type": "inline_keyboard", "payload": {"buttons": buttons}}]
    else:
        api_url = "https://platform-api2.max.ru/messages"
        params = {}
        if user_id:
            params["user_id"] = str(user_id)
        elif chat_id:
            params["chat_id"] = str(chat_id)

        payload = {"text": text, "format": "markdown"}
        if reply_to_mid:
            payload["reply_to_message_id"] = str(reply_to_mid)

        if buttons:
            payload["attachments"] = [{"type": "inline_keyboard", "payload": {"buttons": buttons}}]

    try:
        response = _api_session().post(api_url, params=params, json=payload, headers=headers, timeout=10)
        logger.info(f"[API] Статус: {response.status_code}")
    except Exception as e:
        logger.error(f"[API] Ошибка: {e}")


def api_delete(chat_id, message_id, timeout=3):
    if not message_id: return False
    api_url = "https://platform-api2.max.ru/messages"
    params = {"message_id": str(message_id)}
    headers = {"Authorization": MAX_API_TOKEN, "Content-Type": "application/json"}
    try:
        response = _api_session().delete(api_url, params=params, headers=headers, timeout=timeout)
        if response.status_code == 200:
            return response.json().get("success") is True
        logger.warning(f"[API DELETE] {message_id}: статус {response.status_code} {response.text[:150]}")
        return False
    except Exception as e:
        logger.error(f"[API DELETE] Ошибка: {e}")
        return False


# ===== ⚡ Очередь мгновенного удаления сообщений =====
# Удаление сообщений замьюченных — приоритет №1:
#  • первая попытка делается сразу в потоке вебхука (fast_delete_now);
#  • при неудаче (429/таймаут) — очередь повторов с масштабируемым пулом воркеров:
#    очередь растёт — добавляем потоки вплоть до DELETE_MAX_WORKERS.
_delete_queue = queue.Queue()
DELETE_WORKERS = 8
DELETE_MAX_WORKERS = 32
DELETE_MAX_ATTEMPTS = 8
_delete_workers_lock = threading.Lock()
_delete_workers_started = 0


def _delete_worker():
    while True:
        chat_id, message_id, attempt = _delete_queue.get()
        try:
            if not api_delete(chat_id, message_id) and attempt < DELETE_MAX_ATTEMPTS:
                timer = threading.Timer(
                    0.15 * attempt,
                    _delete_queue.put,
                    args=((chat_id, message_id, attempt + 1),),
                )
                timer.daemon = True
                timer.start()
        except Exception as e:
            logger.error(f"[DELETE WORKER] Ошибка: {e}")
        finally:
            _delete_queue.task_done()


def _start_delete_workers(count):
    global _delete_workers_started
    with _delete_workers_lock:
        for _ in range(count):
            if _delete_workers_started >= DELETE_MAX_WORKERS:
                break
            threading.Thread(target=_delete_worker, daemon=True, name="delete-worker").start()
            _delete_workers_started += 1


_start_delete_workers(DELETE_WORKERS)


def enqueue_delete(chat_id, message_id):
    """Поставить сообщение на немедленное удаление (не блокирует вызывающий поток).
    Если очередь растёт — пул воркеров автоматически расширяется (до DELETE_MAX_WORKERS)."""
    if not message_id:
        return
    _delete_queue.put((chat_id, message_id, 1))
    pending = _delete_queue.qsize()
    if pending > _delete_workers_started and _delete_workers_started < DELETE_MAX_WORKERS:
        _start_delete_workers(min(DELETE_MAX_WORKERS - _delete_workers_started,
                                  pending - _delete_workers_started))


def fast_delete_now(chat_id, message_id):
    """Максимально приоритетное удаление: пробуем удалить прямо сейчас (без очереди),
    а при неудаче ставим в очередь повторов."""
    if not message_id:
        return False
    if api_delete(chat_id, message_id):
        return True
    enqueue_delete(chat_id, message_id)
    return False


def api_remove_member(chat_id, user_id, block=True):
    """Удаление участника из чата (бот должен быть админом с правом add_remove_members)."""
    url = f"https://platform-api2.max.ru/chats/{chat_id}/members"
    params = {"user_id": str(user_id)}
    if block:
        params["block"] = "true"
    headers = {"Authorization": MAX_API_TOKEN}
    try:
        r = _api_session().delete(url, params=params, headers=headers, timeout=10)
        ok = False
        try:
            ok = r.status_code == 200 and r.json().get("success") in (True, "true")
        except Exception:
            pass
        logger.info(f"[KICK] Удаление участника {user_id} из {chat_id}: {r.status_code} {r.text[:200]}")
        return ok
    except Exception as e:
        logger.error(f"[KICK] Ошибка удаления участника {user_id}: {e}")
        return False


def api_add_member(chat_id, user_id):
    """Возвращает участника в чат (разбан): POST /chats/{chatId}/members."""
    url = f"https://platform-api2.max.ru/chats/{chat_id}/members"
    headers = {"Authorization": MAX_API_TOKEN, "Content-Type": "application/json"}
    payload = {"user_ids": [str(user_id)]}
    try:
        r = _api_session().post(url, json=payload, headers=headers, timeout=10)
        ok = False
        try:
            body = r.json()
            failed = body.get("failed_user_ids") or []
            ok = r.status_code == 200 and body.get("success") in (True, "true") and not failed
        except Exception:
            pass
        logger.info(f"[UNBAN] Добавление участника {user_id} в {chat_id}: {r.status_code} {r.text[:200]}")
        return ok
    except Exception as e:
        logger.error(f"[UNBAN] Ошибка добавления участника {user_id}: {e}")
        return False


def unban_user(chat_id, user_id, name=None, announce=None):
    """Снимает бан: возвращает пользователя в чат. Запускается в фоновом потоке."""
    ok = api_add_member(chat_id, user_id)
    if ok:
        try:
            reset_spam_strikes(chat_id, user_id)
        except Exception as e:
            logger.error(f"[UNBAN] Ошибка сброса страйков: {e}")
        if announce:
            api_send(chat_id, announce)
    else:
        api_send(chat_id,
                 f"⚠️ Не удалось вернуть **{name or user_id}** в чат автоматически. "
                 f"Если он всё ещё заблокирован — разблокируй его вручную в настройках чата "
                 f"(«Заблокированные участники»).")


def kick_spammer(chat_id, user_id, name=None, announce=None):
    """Злостный спамер: удаляет все известные сообщения и удаляет из чата.
    Запускается в фоновом потоке: MAX разрешает не более 2 удалений сообщений/сек."""
    deleted = 0
    try:
        ids = get_user_message_ids(chat_id, user_id, limit=ANTISPAM.get("kick_delete_limit", 100))
        delay = ANTISPAM.get("delete_rate_sec", 0.6)
        for mid in ids:
            if api_delete(chat_id, mid):
                deleted += 1
            time.sleep(delay)
        logger.info(f"[KICK] Удалено сообщений {user_id}: {deleted} из {len(ids)}")
    except Exception as e:
        logger.error(f"[KICK] Ошибка удаления сообщений {user_id}: {e}")

    ok = api_remove_member(chat_id, user_id, block=ANTISPAM.get("kick_block", True))
    if ok:
        try:
            reset_spam_strikes(chat_id, user_id)
            clear_user_recent_messages(chat_id, user_id)
        except Exception as e:
            logger.error(f"[KICK] Ошибка очистки БД: {e}")
        if announce:
            api_send(chat_id, announce)
    else:
        # Не хватило прав администратора — хотя бы мут на 24 часа
        try:
            until = set_mute(chat_id, user_id, 24)
            antispam.mark_muted(chat_id, user_id, until, name or f"ID:{user_id}")
        except Exception as e:
            logger.error(f"[KICK] Не удалось выдать мут: {e}")
        api_send(chat_id,
                 f"⚠️ Не удалось удалить **{name or user_id}** из чата "
                 f"(нужны права администратора «Добавление и удаление участников»). "
                 f"Выдан мут на 24 часа.")


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"ok": True})


@app.route("/webhook", methods=["POST"])
def webhook():
    """Отвечаем MAX 200 OK сразу: MAX не ждёт нашей БД/ответов и присылает следующее событие без задержки."""
    try:
        data = request.get_json(force=True)
        update_type = data.get("update_type")

        # Создаем уникальный ключ запроса для защиты от дублей
        msg_data = data.get("message", {}).get("body", {})
        sender_id = data.get("message", {}).get("sender", {}).get("user_id")
        text = msg_data.get("text", "")
        msg_mid = msg_data.get("mid") or msg_data.get("message_id")

        # Ключ: тип_события + ID_юзера + ID_сообщения (или текст) + округленное время.
        # ID сообщения обязателен: иначе два одинаковых сообщения подряд (например,
        # от замьюченного) склеиваются, и второе не удаляется.
        timestamp_bucket = int(time.time() / 2)  # Группируем по 2 секунды
        request_key = f"{update_type}:{sender_id}:{msg_mid or text}:{timestamp_bucket}"

        # Проверяем, не обрабатывали ли мы этот запрос недавно
        if request_key in recent_requests:
            last_time = recent_requests[request_key]
            if time.time() - last_time < REQUEST_TIMEOUT:
                logger.info(f"[DUPLICATE] Ignored duplicate request: {request_key}")
                return jsonify({"ok": True})

        # Запоминаем время обработки
        recent_requests[request_key] = time.time()

        # Чистим старые записи, чтобы не забивать память
        if len(recent_requests) > 500:
            keys_to_remove = [k for k, v in recent_requests.items() if time.time() - v > 10]
            for k in keys_to_remove:
                del recent_requests[k]

        logger.info(f"[WEBHOOK] Processing: {update_type}, User: {sender_id}, Text: {text[:30]}")

        # ⚡ Мгновенный путь для замьюченного: проверка только по памяти (без БД)
        # и удаление сразу же в потоке вебхука (при неудаче — очередь повторов).
        if update_type == "message_created" and sender_id and msg_mid is not None:
            chat_id = data.get("message", {}).get("recipient", {}).get("chat_id")
            if chat_id and antispam.is_muted_fast(chat_id, sender_id):
                sender = data.get("message", {}).get("sender", {}) or {}
                spam = antispam.check(chat_id, sender_id, text.strip(), sender=sender,
                                      attachments=msg_data.get("attachments"))
                if spam:
                    # Приоритет №1: удаляем сообщение немедленно
                    fast_delete_now(chat_id, msg_mid)
                    if spam.get("kick"):
                        username = sender.get("name") or sender.get("username") or "Пользователь"
                        threading.Thread(
                            target=kick_spammer,
                            args=(chat_id, sender_id, spam.get("name") or username, spam.get("announce")),
                            daemon=True,
                        ).start()
                    return jsonify({"ok": True})

        # Вся остальная обработка (антиспам для обычных, БД, команды, ответы) — в фоне.
        _update_pool.submit(_process_update, data)
        return jsonify({"ok": True})
    except Exception as e:
        logger.error(f"[WEBHOOK] EXCEPTION: {e}", exc_info=True)
        return jsonify({"ok": False, "error": str(e)})


_update_pool = ThreadPoolExecutor(max_workers=16, thread_name_prefix="update")


def _get_reply_mid(message):
    """mid сообщения, на которое ответили (или None)."""
    link = (message or {}).get("link")
    if link and link.get("type") == "reply":
        return link.get("message", {}).get("mid")
    return None


def _reply_target_id(chat_id, message):
    """ID автора сообщения, на которое ответили (или None)."""
    reply_mid = _get_reply_mid(message)
    if not reply_mid:
        return None
    return get_message_author(chat_id, reply_mid)


def _process_update(data):
    """Обработка события в фоне — вебхук к этому моменту уже ответил MAX 200 OK."""
    try:
        update_type = data.get("update_type")
        reply = None

        if update_type == "message_callback":
            callback = data.get("callback", {})
            callback_data = callback.get("payload", "")
            callback_id = callback.get("callback_id")
            user = callback.get("user", {})
            user_id = user.get("user_id")
            message = data.get("message", {})
            chat_id = message.get("recipient", {}).get("chat_id")

            if user_id and callback_data and chat_id:
                reply = handle_callback(chat_id, user_id, callback_data)
                touch_last_seen(chat_id, user_id)
                if reply:
                    if isinstance(reply, dict):
                        api_send(chat_id, reply["text"], buttons=reply.get("buttons"), callback_id=callback_id)
                    else:
                        api_send(chat_id, reply, callback_id=callback_id)
            return

        if update_type in ["message_created", "bot_started"]:
            message = data.get("message", {})
            body = message.get("body", {})
            sender = message.get("sender", {})
            recipient = message.get("recipient", {})

            text = body.get("text", "").strip()
            chat_id = recipient.get("chat_id")
            user_id = sender.get("user_id")
            username = sender.get("name") or sender.get("username") or "Пользователь"
            current_message_id = body.get("mid") or body.get("message_id")

            if not user_id or not chat_id:
                return

            # 🛡 Антиспам (для обычных сообщений; замьюченные сюда обычно не доходят —
            # их обрабатывает мгновенный путь в webhook). Нарушение → удаляем в фоне.
            if update_type == "message_created":
                spam = antispam.check(chat_id, user_id, text, sender=sender,
                                      attachments=body.get("attachments"))
                if spam:
                    if current_message_id:
                        fast_delete_now(chat_id, current_message_id)
                    if spam.get("kick"):
                        # злостный спамер: удалить все сообщения и выгнать из чата (в фоне)
                        threading.Thread(
                            target=kick_spammer,
                            args=(chat_id, user_id, spam.get("name") or username, spam.get("announce")),
                            daemon=True,
                        ).start()
                    elif spam.get("announce"):
                        api_send(chat_id, spam["announce"])
                    return

            if current_message_id:
                save_recent_message(chat_id, current_message_id, user_id)

            reply = None

            if text.startswith("/старт"):
                reply = cmd_start(chat_id, user_id, username)
            elif text.startswith("/профиль"):
                reply = cmd_profile(chat_id, user_id)
            elif text.startswith("/помощь") or text.startswith("/help"):
                reply = cmd_help(chat_id, user_id)
            elif text.startswith("/квесты"):
                reply = cmd_quests(chat_id, user_id)
            elif text.startswith("/топ недели") or text.startswith("/топ_недели"):
                reply = cmd_top_week(chat_id, user_id)
            elif text.startswith("/топ"):
                reply = cmd_top(chat_id, user_id)
            elif text.startswith("/достижения"):
                reply = cmd_achievements(chat_id, user_id)
            elif text.startswith("/работа"):
                reply = cmd_work_menu(chat_id, user_id)

            elif text.startswith("/рулетка"):
                parts = text.split()
                if len(parts) >= 2:
                    try:
                        bet = int(parts[1])
                        reply = casino_roulette_play(chat_id, user_id, bet)
                    except:
                        reply = "❌ Формат: `/рулетка <ставка>`"
                else:
                    reply = casino_bet_screen(chat_id, user_id, "roulette")
            elif text.startswith("/кости"):
                parts = text.split()
                if len(parts) >= 3:
                    try:
                        bet = int(parts[1])
                        guess = int(parts[2])
                        reply = casino_dice_guess(chat_id, user_id, bet, guess)
                    except:
                        reply = "❌ Формат: `/кости <ставка> <число 1-6>`"
                elif len(parts) == 2:
                    try:
                        bet = int(parts[1])
                        reply = casino_dice_screen(chat_id, user_id, bet)
                    except:
                        reply = "❌ Формат: `/кости <ставка> <число 1-6>`"
                else:
                    reply = casino_bet_screen(chat_id, user_id, "dice")

            elif text.startswith("/купить_питомца "):
                try:
                    parts = text.split(maxsplit=2)
                    pet_type = parts[1]
                    pet_name = parts[2] if len(parts) > 2 else None
                    success, msg = buy_pet(chat_id, user_id, pet_type, pet_name)
                    reply = f"{'✅' if success else '❌'} {msg}"
                except:
                    reply = "❌ Формат: `/купить_питомца <тип> [имя]`"

            elif text.startswith("/подарок"):
                reply_message_id = None
                link = message.get("link")
                if link and link.get("type") == "reply":
                    reply_message_id = link.get("message", {}).get("mid")
                if reply_message_id:
                    args = text.split(maxsplit=1)
                    if len(args) > 1:
                        reply = cmd_gift_reply(chat_id, user_id, reply_message_id, args[1].strip())
                    else:
                        reply = "❌ Формат: ответь на сообщение + `/подарок <сумма>`"
                else:
                    try:
                        parts = text.split()
                        target_id = parts[1]
                        amount = int(parts[2])
                        reply = cmd_gift(chat_id, user_id, target_id, amount)
                    except:
                        reply = "❌ Формат: `/подарок <ID> <сумма>` или ответь на сообщение + `/подарок <сумма>`"

            elif text.startswith("/мут"):
                reply_message_id = None
                link = message.get("link")
                if link and link.get("type") == "reply":
                    reply_message_id = link.get("message", {}).get("mid")

                if reply_message_id:
                    result = cmd_reply_mute(chat_id, user_id, reply_message_id)
                    if isinstance(result, dict):
                        api_send(chat_id, result["text"], reply_to_mid=current_message_id)
                    else:
                        api_send(chat_id, result, reply_to_mid=current_message_id)
                else:
                    args = text.split(maxsplit=2)
                    if len(args) >= 3:
                        reply = cmd_mute(chat_id, user_id, args[1].strip(), args[2].strip())
                    elif len(args) == 2:
                        reply = cmd_mute(chat_id, user_id, args[1].strip(), "1")
                    else:
                        reply = "❌ Ответь на сообщение + `/мут` или `/мут <ID> <часы>`"

                    if reply:
                        api_send(chat_id, reply)
                    reply = None

            elif text.startswith("/размут"):
                args = text.split(maxsplit=1)
                target_id = args[1].strip() if len(args) > 1 else _reply_target_id(chat_id, message)
                if target_id:
                    reply = cmd_unmute(chat_id, user_id, target_id)
                    if reply: api_send(chat_id, reply)
                    reply = None
                else:
                    api_send(chat_id, "❌ Формат: `/размут <ID>` или ответь на сообщение + `/размут`")

            elif text.startswith("/передать_владельца"):
                args = text.split(maxsplit=1)
                new_owner_id = args[1].strip() if len(args) > 1 else _reply_target_id(chat_id, message)
                if new_owner_id:
                    reply = cmd_transfer_owner(chat_id, user_id, new_owner_id)
                    if reply: api_send(chat_id, reply)
                    reply = None
                else:
                    api_send(chat_id,
                             "❌ Формат: `/передать_владельца <ID>` или ответь на сообщение + `/передать_владельца`")

            elif text.startswith("/назначить_владельца"):
                current_owner = get_bot_owner(chat_id)
                if current_owner:
                    api_send(chat_id, f"❌ Владелец уже назначен: ID {current_owner}")
                else:
                    set_bot_owner(chat_id, user_id)
                    api_send(chat_id, "✅ Теперь ты владелец!")
            elif text.startswith("/выдать"):
                if not is_bot_owner(user_id, chat_id):
                    api_send(chat_id, "❌ Только владелец!")
                else:
                    try:
                        parts = text.split(maxsplit=2)
                        if len(parts) >= 3:
                            target_id = parts[1].strip()
                            amount = int(parts[2])
                        elif len(parts) == 2:
                            target_id = _reply_target_id(chat_id, message)
                            amount = int(parts[1])
                            if not target_id:
                                raise ValueError
                        else:
                            raise ValueError
                        add_balance(chat_id, target_id, amount)
                        target = get_user(chat_id, target_id)
                        api_send(chat_id, f"✅ **{target.get('username') or target_id}** получил **{amount}** монет")
                    except:
                        api_send(chat_id, "❌ Формат: `/выдать <ID> <сумма>` или ответь на сообщение + `/выдать <сумма>`")
            elif text.startswith("/забрать"):
                if not is_bot_owner(user_id, chat_id):
                    api_send(chat_id, "❌ Только владелец!")
                else:
                    try:
                        parts = text.split(maxsplit=2)
                        if len(parts) >= 3:
                            target_id = parts[1].strip()
                            amount = int(parts[2])
                        elif len(parts) == 2:
                            target_id = _reply_target_id(chat_id, message)
                            amount = int(parts[1])
                            if not target_id:
                                raise ValueError
                        else:
                            raise ValueError
                        add_balance(chat_id, target_id, -amount)
                        target = get_user(chat_id, target_id)
                        api_send(chat_id, f"🚫 У **{target.get('username') or target_id}** изъято **{amount}** монет")
                    except:
                        api_send(chat_id, "❌ Формат: `/забрать <ID> <сумма>` или ответь на сообщение + `/забрать <сумма>`")
            elif text.startswith("/назначить"):
                if not is_bot_owner(user_id, chat_id):
                    api_send(chat_id, "❌ Только владелец!")
                else:
                    args_text = text[len("/назначить"):].strip()
                    valid_ranks = [r["name"] for r in RANKS]
                    target_id, rank_name = None, None
                    if args_text in valid_ranks:
                        # ответ на сообщение + /назначить <роль>
                        target_id, rank_name = _reply_target_id(chat_id, message), args_text
                    else:
                        parts = args_text.split(maxsplit=1)
                        if len(parts) == 2:
                            target_id, rank_name = parts[0].strip(), parts[1].strip()
                    if not target_id:
                        api_send(chat_id,
                                 "❌ Формат: `/назначить <ID> <роль>` или ответь на сообщение + `/назначить <роль>`")
                    elif rank_name in valid_ranks:
                        set_rank(chat_id, target_id, rank_name)
                        target = get_user(chat_id, target_id)
                        api_send(chat_id, f"✅ **{target.get('username') or target_id}** → **{rank_name}**")
                    else:
                        api_send(chat_id, f"❌ Доступные: {', '.join(valid_ranks)}")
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
                reply = None
            elif text.startswith("/кто"):
                link = message.get("link")
                reply_message_id = None
                if link and link.get("type") == "reply":
                    reply_message_id = link.get("message", {}).get("mid")
                if reply_message_id:
                    who = cmd_who_reply(chat_id, reply_message_id)
                else:
                    args = text.split(maxsplit=1)
                    if len(args) > 1:
                        who = cmd_who_is(chat_id, args[1].strip())
                    else:
                        who = "❌ Ответь на сообщение + `/кто` или `/кто <ник|ID>`"
                if who:
                    api_send(chat_id, who)
                reply = None

            elif text.startswith("/бан"):
                reply_message_id = None
                link = message.get("link")
                if link and link.get("type") == "reply":
                    reply_message_id = link.get("message", {}).get("mid")
                if reply_message_id:
                    result = cmd_reply_ban(chat_id, user_id, reply_message_id)
                    if isinstance(result, dict):
                        threading.Thread(
                            target=kick_spammer,
                            args=(chat_id, result["target_id"], result["target_name"], result["text"]),
                            daemon=True,
                        ).start()
                    else:
                        api_send(chat_id, result, reply_to_mid=current_message_id)
                else:
                    args = text.split(maxsplit=1)
                    if len(args) > 1:
                        result = cmd_ban(chat_id, user_id, args[1].strip())
                        if isinstance(result, dict):
                            threading.Thread(
                                target=kick_spammer,
                                args=(chat_id, result["target_id"], result["target_name"], result["text"]),
                                daemon=True,
                            ).start()
                        else:
                            api_send(chat_id, result)
                    else:
                        api_send(chat_id, "❌ Ответь на сообщение + `/бан` или `/бан <ID>`")
                reply = None

            elif text.startswith("/разбан"):
                reply_message_id = None
                link = message.get("link")
                if link and link.get("type") == "reply":
                    reply_message_id = link.get("message", {}).get("mid")
                if reply_message_id:
                    result = cmd_reply_unban(chat_id, user_id, reply_message_id)
                else:
                    args = text.split(maxsplit=1)
                    if len(args) > 1:
                        result = cmd_unban(chat_id, user_id, args[1].strip())
                    else:
                        result = "❌ Формат: `/разбан <ID>` (или ответь на сообщение)"
                if isinstance(result, dict):
                    threading.Thread(
                        target=unban_user,
                        args=(chat_id, result["target_id"], result["target_name"], result["text"]),
                        daemon=True,
                    ).start()
                else:
                    api_send(chat_id, result)
                reply = None

            elif text.startswith("/дуэль"):
                args = text.split(maxsplit=1)
                if len(args) > 1:
                    reply = cmd_duel(chat_id, user_id, args[1].strip())
                else:
                    reply = "❌ Формат: `/дуэль <ставка>`"

            elif text.startswith("/канал"):
                reply = cmd_channel(chat_id, user_id)

            elif text.startswith("/инфо"):
                reply = {"text": HOURLY_PROMO, "buttons": hourly_promo_buttons()}

            # ===== 🎲 Развлечения =====
            elif text.startswith("/слоты"):
                parts = text.split()
                if len(parts) >= 2:
                    try:
                        bet = int(parts[1])
                        reply = casino_slots_play(chat_id, user_id, bet)
                    except:
                        reply = "❌ Формат: `/слоты <ставка>`"
                else:
                    reply = casino_bet_screen(chat_id, user_id, "slots")
            elif text.startswith("/викторина"):
                reply = cmd_quiz(chat_id, user_id)
            elif text.startswith("/угадай"):
                reply = cmd_guess(chat_id, user_id)
            elif text.startswith("/кнб"):
                parts = text.split()
                if len(parts) >= 2:
                    bet_str = parts[2] if len(parts) >= 3 else None
                    reply = cmd_knb(chat_id, user_id, parts[1], bet_str)
                else:
                    reply = "❌ Формат: `/кнб камень|ножницы|бумага [ставка]`"
            elif text.startswith("/предсказание"):
                reply = cmd_prediction(chat_id, user_id)

            else:
                on_message(chat_id, user_id, text, username=username, message_id=current_message_id,
                           api_send_func=api_send, api_delete_func=api_delete)
                touch_last_seen(chat_id, user_id)
                return

        elif update_type == "user_added":
            chat_id = data.get("chat_id")
            inviter_id = data.get("inviter_id")
            new_user = data.get("user", {})
            new_id = new_user.get("user_id")
            new_username = new_user.get("name") or new_user.get("username")
            if data.get("is_channel") and new_id:
                # Пользователь подписался на канал (бот — админ канала): засчитываем подписку
                main_chat = os.getenv("MAIN_CHAT_ID", "-81561236299954")
                announce = on_channel_subscribe(main_chat, str(new_id))
                if announce:
                    api_send(main_chat, announce)
            else:
                inviter = get_user(str(chat_id), str(inviter_id)) if inviter_id else None
                inviter_username = inviter.get("username") if inviter else None

                if inviter_id and new_id and chat_id:
                    msg = on_invite(str(chat_id), str(inviter_id), str(new_id),
                                    inviter_username=inviter_username, new_username=new_username,
                                    api_send_func=api_send)
                    if msg:
                        api_send(str(chat_id), msg)

        elif update_type == "user_removed":
            if data.get("is_channel"):
                removed_user = data.get("user", {})
                removed_id = removed_user.get("user_id")
                if removed_id:
                    main_chat = os.getenv("MAIN_CHAT_ID", "-81561236299954")
                    on_channel_unsubscribe(main_chat, str(removed_id))

        if update_type in ("message_created", "bot_started") and user_id and chat_id:
            touch_last_seen(chat_id, user_id)

        if reply:
            if isinstance(reply, dict):
                api_send(chat_id, reply["text"], buttons=reply.get("buttons"))
            else:
                # Добавляем кнопку "Назад" ко всем текстовым ответам
                back_buttons = [[{"type": "callback", "text": "🔙 Назад", "payload": "back_to_start"}]]
                api_send(chat_id, reply, buttons=back_buttons)

    except Exception as e:
        logger.error(f"[UPDATE] EXCEPTION: {e}", exc_info=True)


def daily_bonuses_loop(interval_seconds=60):
    """Фоновый поток: раз в минуту начисляет ежедневные бонусы — подписчикам канала (CHANNEL_BONUS)
    и бонус ранга (daily_coins из RANKS), кому ещё не выдано за сегодня."""
    while True:
        try:
            granted = grant_daily_channel_bonus(CHANNEL_BONUS)
            if granted:
                logger.info(f"[CHANNEL] Ежедневный бонус +{CHANNEL_BONUS} начислен подписчикам: {granted}")
            rank_granted = grant_daily_rank_bonus()
            if rank_granted:
                logger.info(f"[RANK] Ежедневный бонус ранга начислен: {rank_granted}")
        except Exception as e:
            logger.error(f"[BONUS] Ошибка автоначисления: {e}")
        time.sleep(interval_seconds)


def lottery_auto_draw_loop(interval_seconds=60):
    """Фоновый поток: ежедневный авто-розыгрыш лотереи в LOTTERY['draw_hour'] (20:00).
    Розыгрыш проходит один раз в день на чат; результат отправляется в чат."""
    from config import LOTTERY
    draw_hour = LOTTERY.get("draw_hour", 20)
    while True:
        try:
            if datetime.now().hour >= draw_hour:
                for chat_id in get_lottery_chats_to_draw():
                    winners = draw_lottery(chat_id)
                    mark_lottery_drawn(chat_id)
                    if winners:
                        api_send(chat_id, lottery_results_text(chat_id, winners))
        except Exception as e:
            logger.error(f"[LOTTERY] Ошибка автозыгрыша: {e}")
        time.sleep(interval_seconds)


def quiz_schedule_loop(chat_id, api_send, interval_seconds=60):
    """Фоновый поток: авто-викторина в часы из GAMES['quiz_hours'] (19:00 и 21:00).
    В каждый час — одна попытка запуска; если викторина уже идёт, пропускаем."""
    hours = GAMES.get("quiz_hours") or []
    last_key = None
    while True:
        try:
            now = datetime.now()
            key = f"{now.date().isoformat()}-{now.hour}"
            if now.hour in hours and key != last_key:
                last_key = key
                if not games.quiz_active(chat_id):
                    reply = cmd_quiz(chat_id, "0")
                    if isinstance(reply, dict):
                        api_send(chat_id, reply["text"], buttons=reply.get("buttons"))
        except Exception as e:
            logger.error(f"[QUIZ] Ошибка автозапуска викторины: {e}")
        time.sleep(interval_seconds)


# Ненавязчивые подсказки участникам про приглашение друзей (фоновый поток)
try:
    start_hint_loop(os.getenv("MAIN_CHAT_ID", "-81561236299954"), api_send)
except Exception as e:
    logger.error(f"[HINTS] Не удалось запустить напоминания: {e}")

# Авто-рассылка о канале и приглашениях: 2 раза в день, не ночью (фоновый поток; /инфо — вручную)
try:
    start_hourly_promo(os.getenv("MAIN_CHAT_ID", "-81561236299954"), api_send)
except Exception as e:
    logger.error(f"[PROMO] Не удалось запустить рассылку: {e}")

# Ежедневное автоначисление: бонус канала + бонус ранга (фоновый поток)
try:
    threading.Thread(target=daily_bonuses_loop, daemon=True, name="daily-bonuses").start()
except Exception as e:
    logger.error(f"[BONUS] Не удалось запустить автоначисление: {e}")

# Ежедневный авто-розыгрыш лотереи в 20:00 (фоновый поток)
try:
    threading.Thread(target=lottery_auto_draw_loop, daemon=True, name="lottery-auto-draw").start()
except Exception as e:
    logger.error(f"[LOTTERY] Не удалось запустить автозыгрыш: {e}")

# Авто-викторина по расписанию (GAMES['quiz_hours']) (фоновый поток)
try:
    threading.Thread(target=quiz_schedule_loop,
                     args=(os.getenv("MAIN_CHAT_ID", "-81561236299954"), api_send),
                     daemon=True, name="quiz-schedule").start()
except Exception as e:
    logger.error(f"[QUIZ] Не удалось запустить расписание викторин: {e}")


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)