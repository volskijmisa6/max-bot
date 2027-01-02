import os
import sys
import logging
import requests
import urllib3
import time
import queue
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor
from requests.adapters import HTTPAdapter
from flask import Flask, request, jsonify

from handlers import (cmd_start, cmd_help, cmd_profile, cmd_mute, cmd_unmute,
                      cmd_who_is, cmd_who_reply, cmd_statistics, on_message, on_invite, handle_callback,
                      cmd_reply_mute, cmd_reply_ban, cmd_ban, cmd_unban, cmd_reply_unban,
                      cmd_duel, cmd_channel,
                      cmd_rp, RP_COMMANDS,
                      cmd_marriage, cmd_marriage_info, cmd_divorce,
                      cmd_gift, cmd_gift_reply, cmd_top, cmd_top_week, cmd_achievements,
                      cmd_transfer_owner,
                      cmd_quests, cmd_work_menu,
                      cmd_quiz, cmd_guess, cmd_knb, cmd_prediction,
                      casino_bet_screen, casino_roulette_play, casino_dice_screen,
                      casino_dice_guess, casino_slots_play, casino_knb_screen, casino_knb_play, CHANNEL_BONUS,
                      on_channel_subscribe, on_channel_unsubscribe,
                      cmd_warn, cmd_warns, cmd_unwarn, cmd_delete_message, cmd_pin, cmd_unpin,
                      cmd_clean_user, cmd_stopword_add, cmd_stopword_remove, cmd_stopwords_list,
                      cmd_journal, cmd_give_coins, cmd_set_title, cmd_my_rank, mod_check,
                      get_user_name)
from database import (init_db, get_user, get_bot_owner, set_bot_owner, is_bot_owner,
                      add_balance, set_rank, set_mute, save_recent_message,
                      buy_pet,
                      get_user_message_ids, clear_user_recent_messages, reset_spam_strikes,
                      grant_daily_channel_bonus, grant_daily_rank_bonus, get_message_author, touch_last_seen,
                      get_channel_chats_for_draw, draw_channel_weekly, channel_week_key,
                      has_perm, log_mod_action, find_stopword, get_stopwords)
from config import RANKS, ANTISPAM, GAMES, CHANNEL_PROMO
from command_aliases import canonicalize_command, ranks_list_text
from antispam import antispam
import games
from hints import start_hint_loop, maybe_send_promo, HOURLY_PROMO, hourly_promo_buttons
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

# 🔎 Диагностика удаления сообщений замьюченных (видна в /health?debug=1)
_diag = {
    "fast_hits": 0,        # вебхук: is_muted_fast сработал (быстрый путь)
    "enqueued": 0,         # сколько сообщений поставлено в очередь удаления
    "deleted_ok": 0,       # успешных api_delete
    "deleted_fail": 0,     # неуспешных api_delete
    "spam_branch": 0,      # _process_update: antispam.check вернул нарушение/мут
    "last_fast": [],       # последние срабатывания быстрого пути
    "last_delete": [],     # последние попытки api_delete
}


def _diag_add(key, value, limit=15):
    lst = _diag.get(key)
    if isinstance(lst, list):
        lst.append(value)
        if len(lst) > limit:
            del lst[:-limit]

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


# === 🛡 КАНАЛЫ: бот никогда не пишет в канал ===
# id каналов узнаём из событий (user_added/user_removed с is_channel, сообщения с chat_type=channel)
_CHANNEL_IDS = set()
_chat_type_cache = {}  # chat_id -> "chat" | "channel" | "dialog"


def _remember_channel(chat_id):
    if chat_id is not None and str(chat_id):
        _CHANNEL_IDS.add(str(chat_id))
        _chat_type_cache[str(chat_id)] = "channel"


def _is_channel_chat(chat_id):
    """True, если chat_id — канал (бот не должен туда писать)."""
    if chat_id is None:
        return False
    key = str(chat_id)
    if key in _CHANNEL_IDS:
        return True
    cached = _chat_type_cache.get(key)
    if cached is not None:
        return cached == "channel"
    try:
        status, body = _api_request("GET", f"/chats/{key}", timeout=5)
        ctype = body.get("type") if status == 200 and isinstance(body, dict) else None
    except Exception:
        ctype = None
    if ctype:
        _chat_type_cache[key] = ctype
        if ctype == "channel":
            _CHANNEL_IDS.add(key)
        return ctype == "channel"
    return False


def api_send(chat_id, text, user_id=None, buttons=None, callback_id=None, reply_to_mid=None):
    if chat_id is not None and _is_channel_chat(chat_id):
        logger.info(f"[API] Блокирую отправку в канал {chat_id}: бот не пишет в каналы")
        return None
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
        try:
            return response.json()
        except Exception:
            return None
    except Exception as e:
        logger.error(f"[API] Ошибка: {e}")
        return None


def api_delete(chat_id, message_id, timeout=3):
    if not message_id: return False
    if chat_id is not None and _is_channel_chat(chat_id):
        _diag_add("last_delete", (time.time(), str(chat_id), str(message_id), False, "channel-block"))
        _diag["deleted_fail"] += 1
        return False
    api_url = "https://platform-api2.max.ru/messages"
    params = {"message_id": str(message_id)}
    headers = {"Authorization": MAX_API_TOKEN, "Content-Type": "application/json"}
    try:
        response = _api_session().delete(api_url, params=params, headers=headers, timeout=timeout)
        if response.status_code == 200:
            ok = response.json().get("success") is True
            if ok:
                _diag["deleted_ok"] += 1
            else:
                _diag["deleted_fail"] += 1
            _diag_add("last_delete", (time.time(), str(chat_id), str(message_id), ok,
                                      f"200 {response.text[:80]}"))
            return ok
        logger.warning(f"[API DELETE] {message_id}: статус {response.status_code} {response.text[:150]}")
        _diag["deleted_fail"] += 1
        _diag_add("last_delete", (time.time(), str(chat_id), str(message_id), False,
                                  f"status {response.status_code} {response.text[:80]}"))
        return False
    except Exception as e:
        logger.error(f"[API DELETE] Ошибка: {e}")
        _diag["deleted_fail"] += 1
        _diag_add("last_delete", (time.time(), str(chat_id), str(message_id), False, f"exc {e}"))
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
        # get с таймаутом: если пробуждение по notify() потерялось (в проде на Python 3.15
        # видели: элемент в очереди, а все воркеры спят в Condition.wait), воркер сам
        # проснётся через секунду и заберёт элемент.
        try:
            chat_id, message_id, attempt = _delete_queue.get(timeout=1.0)
        except queue.Empty:
            continue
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


def _alive_delete_workers():
    """Сколько воркеров удаления реально живо в этом процессе прямо сейчас."""
    return sum(1 for t in threading.enumerate()
               if t.name == "delete-worker" and t.is_alive())


def _start_delete_workers(count):
    global _delete_workers_started
    with _delete_workers_lock:
        alive = _alive_delete_workers()
        for _ in range(count):
            if alive >= DELETE_MAX_WORKERS:
                break
            threading.Thread(target=_delete_worker, daemon=True, name="delete-worker").start()
            _delete_workers_started += 1
            alive += 1


_start_delete_workers(DELETE_WORKERS)


def enqueue_delete(chat_id, message_id):
    """Поставить сообщение на немедленное удаление (не блокирует вызывающий поток).
    Перед постановкой проверяем, что воркеры удаления живы в ЭТОМ процессе: потоки,
    запущенные при импорте модуля, могут не пережить fork при старте сервера — тогда
    очередь молча копилась бы, и сообщения замьюченных не удалялись бы. Если воркеров
    не хватает — поднимаем их здесь же (из потока вебхука). Если очередь растёт —
    пул воркеров автоматически расширяется (до DELETE_MAX_WORKERS)."""
    if not message_id:
        return
    _diag["enqueued"] += 1
    _delete_queue.put((chat_id, message_id, 1))
    alive = _alive_delete_workers()
    if alive < DELETE_WORKERS:
        _start_delete_workers(DELETE_WORKERS - alive)
        return
    pending = _delete_queue.qsize()
    if pending > alive and alive < DELETE_MAX_WORKERS:
        _start_delete_workers(min(DELETE_MAX_WORKERS - alive, pending - alive))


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


def _api_request(method, path, json_body=None, params=None, timeout=10):
    """Универсальный запрос к MAX API. Возвращает (status_code, body_dict)."""
    url = f"https://platform-api2.max.ru{path}"
    headers = {"Authorization": MAX_API_TOKEN, "Content-Type": "application/json"}
    try:
        r = _api_session().request(method, url, json=json_body, params=params, headers=headers, timeout=timeout)
        try:
            body = r.json()
        except Exception:
            body = {}
        logger.info(f"[API {method}] {path}: {r.status_code}")
        if isinstance(body, dict) and body.get("success") in (False, "false"):
            logger.warning(f"[API {method}] {path}: неуспех {body.get('code')}: {body.get('message')}")
        return r.status_code, body if isinstance(body, dict) else {}
    except Exception as e:
        logger.error(f"[API {method}] Ошибка {path}: {e}")
        return 0, {}


def api_pin_message(chat_id, message_id, notify=True):
    """Закрепление сообщения: PUT /chats/{chatId}/pin. Возвращает (ok, status)."""
    status, body = _api_request("PUT", f"/chats/{chat_id}/pin",
                                json_body={"message_id": str(message_id), "notify": bool(notify)})
    return status == 200 and body.get("success") in (True, "true"), status


def api_unpin_message(chat_id):
    """Открепление сообщения: DELETE /chats/{chatId}/pin. Возвращает (ok, status).

    ВАЖНО: MAX API отвечает HTTP 200 даже на неуспех: {"success": false, "code": ..., "message": ...}
    (например, "Chat ... has no pinned message"). Поэтому успех — только success == true,
    иначе бот писал бы «Сообщение откреплено.», когда ничего не откреплено."""
    status, body = _api_request("DELETE", f"/chats/{chat_id}/pin")
    return status == 200 and body.get("success") in (True, "true"), status


def api_patch_chat(chat_id, fields):
    """Изменение информации о чате: PATCH /chats/{chatId}. Возвращает (ok, status)."""
    status, body = _api_request("PATCH", f"/chats/{chat_id}", json_body=fields)
    return status == 200, status


def api_add_chat_admin(chat_id, user_id, permissions=None, alias="Администратор чата"):
    """Назначение администратора MAX в чате: POST /chats/{chatId}/members/admins."""
    if permissions is None:
        permissions = ["read_all_messages", "add_remove_members", "add_admins",
                       "change_chat_info", "pin_message", "write"]
    uid = int(user_id) if str(user_id).lstrip("-").isdigit() else str(user_id)
    payload = {"admins": [{"user_id": uid, "permissions": permissions, "alias": alias}]}
    status, body = _api_request("POST", f"/chats/{chat_id}/members/admins", json_body=payload)
    return status == 200, status


def api_remove_chat_admin(chat_id, user_id):
    """Снятие администратора MAX в чате: DELETE /chats/{chatId}/members/admins/{userId}."""
    status, body = _api_request("DELETE", f"/chats/{chat_id}/members/admins/{user_id}")
    return status == 200, status


def _extract_mid(response):
    """mid отправленного сообщения из ответа POST /messages (или None)."""
    if not isinstance(response, dict):
        return None
    body = response.get("body") if isinstance(response.get("body"), dict) else {}
    if body.get("mid"):
        return body["mid"]
    if response.get("mid"):
        return response["mid"]
    msg = response.get("message") if isinstance(response.get("message"), dict) else {}
    mbody = msg.get("body") if isinstance(msg.get("body"), dict) else {}
    return mbody.get("mid")


def clean_user_messages(chat_id, target_id, limit, announce_text=None):
    """Фоновое удаление последних N сообщений пользователя (MAX: не более 2 удалений/сек)."""
    deleted = 0
    try:
        ids = get_user_message_ids(chat_id, target_id, limit=limit)
        delay = ANTISPAM.get("delete_rate_sec", 0.6)
        for mid in ids:
            if api_delete(chat_id, mid):
                deleted += 1
            time.sleep(delay)
        logger.info(f"[CLEAN] Удалено сообщений {target_id} в {chat_id}: {deleted} из {len(ids)}")
    except Exception as e:
        logger.error(f"[CLEAN] Ошибка удаления сообщений {target_id}: {e}")
    if announce_text:
        api_send(chat_id, announce_text.format(deleted=deleted))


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


APP_VERSION = "render-2027-01-01"


@app.route("/health", methods=["GET"])
def health():
    info = {"ok": True, "version": APP_VERSION,
            "delete_workers": _alive_delete_workers()}
    if request.args.get("debug"):
        try:
            info["diag"] = {k: (list(v) if isinstance(v, list) else v) for k, v in _diag.items()}
            info["chat_types"] = dict(_chat_type_cache)
            info["channels"] = sorted(_CHANNEL_IDS)
            info["qsize"] = _delete_queue.qsize()
            info["unfinished"] = _delete_queue.unfinished_tasks
            chat_arg = request.args.get("chat")
            user_arg = request.args.get("user")
            if chat_arg and user_arg:
                info["muted_fast"] = bool(antispam.is_muted_fast(chat_arg, user_arg))
            if request.args.get("stacks"):
                frames = sys._current_frames()
                names = {t.ident: t.name for t in threading.enumerate()}
                stacks = []
                for tid, fr in frames.items():
                    nm = names.get(tid, "?")
                    if nm == "delete-worker":
                        chain = []
                        f = fr
                        for _ in range(5):
                            if f is None:
                                break
                            chain.append(f"{os.path.basename(f.f_code.co_filename)}:{f.f_lineno} {f.f_code.co_name}")
                            f = f.f_back
                        stacks.append(chain)
                info["delete_worker_stacks"] = stacks
        except Exception as e:
            info["diag_error"] = str(e)
    return jsonify(info)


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

        # Ключ: тип_события + ID_юзера + ID_сообщения (или текст + округленное время).
        # ID сообщения обязателен: иначе два одинаковых сообщения подряд (например,
        # от замьюченного) склеиваются, и второе не удаляется. Если mid есть —
        # временной бакет НЕ добавляем: один и тот же mid, пришедший повторно на
        # границе 2-секундного окна, должен считаться дублем (тот же request_key).
        timestamp_bucket = int(time.time() / 2)  # Группируем по 2 секунды
        mid_part = str(msg_mid) if msg_mid is not None else f"{text}:{timestamp_bucket}"
        request_key = f"{update_type}:{sender_id}:{mid_part}"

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

        # ⚡ Мгновенный путь для замьюченного: только проверка по памяти + постановка
        # удаления в очередь воркеров. В потоке вебхука НЕЛЬЗЯ обращаться к MAX API
        # и к БД: при наплыве сообщений блокирующие вызовы забивали все потоки
        # gunicorn (16 шт.), и сервис переставал отвечать даже на /health.
        if update_type == "message_created" and sender_id and msg_mid is not None:
            chat_id = data.get("message", {}).get("recipient", {}).get("chat_id")
            if chat_id and antispam.is_muted_fast(chat_id, sender_id):
                sender = data.get("message", {}).get("sender", {}) or {}
                _diag["fast_hits"] += 1
                _diag_add("last_fast", (time.time(), str(chat_id), str(sender_id), str(msg_mid)))
                # Приоритет №1: ставим сообщение на удаление (воркеры очереди удаления)
                enqueue_delete(chat_id, msg_mid)
                # Учёт флуда и страйков (может ходить в БД) — в фоне
                _update_pool.submit(_handle_muted_message, chat_id, sender_id, text.strip(),
                                    sender, msg_data.get("attachments"))
                return jsonify({"ok": True})

        # Вся остальная обработка (антиспам для обычных, БД, команды, ответы) — в фоне.
        _submit_update(_process_update, data)
        return jsonify({"ok": True})
    except Exception as e:
        logger.error(f"[WEBHOOK] EXCEPTION: {e}", exc_info=True)
        return jsonify({"ok": False, "error": str(e)})


_update_pool = ThreadPoolExecutor(max_workers=16, thread_name_prefix="update")

# ⏱ Сторож пула обработки: Python-поток нельзя прервать извне, поэтому если задачи
# пришли, а ни одна не завершается дольше WATCHDOG_STUCK_SEC — завершаем процесс,
# и gunicorn поднимает свежий воркер (иначе бот молча перестаёт отвечать).
_update_stats = {"submitted": 0, "completed": 0, "last_done": time.time()}
_update_stats_lock = threading.Lock()
WATCHDOG_STUCK_SEC = 90


def _submit_update(fn, *args):
    with _update_stats_lock:
        _update_stats["submitted"] += 1
    return _update_pool.submit(fn, *args)


def update_pool_watchdog(interval_seconds=15, stuck_seconds=WATCHDOG_STUCK_SEC):
    while True:
        time.sleep(interval_seconds)
        try:
            with _update_stats_lock:
                pending = _update_stats["submitted"] - _update_stats["completed"]
                idle = time.time() - _update_stats["last_done"]
            if pending > 0 and idle > stuck_seconds:
                logger.error(f"[WATCHDOG] Пул обработки завис: в очереди {pending} задач, "
                             f"последняя завершилась {int(idle)} с назад — перезапускаю воркер")
                sys.stderr.flush()
                os._exit(1)
        except Exception as e:
            logger.error(f"[WATCHDOG] Ошибка: {e}")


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


# 🚫 Стоп-слова чата: кэш в памяти (меньше запросов к БД на каждое сообщение)
_stopwords_cache = {}
STOPWORDS_CACHE_TTL = 60


def _chat_stopwords(chat_id):
    key = str(chat_id)
    cached = _stopwords_cache.get(key)
    now = time.time()
    if cached and now - cached[1] < STOPWORDS_CACHE_TTL:
        return cached[0]
    words = get_stopwords(chat_id)
    _stopwords_cache[key] = (words, now)
    return words


def _stopword_bypass(chat_id, user_id):
    """Модераторы с правом stopwords (ранг 11+) и владелец бота — не под фильтром."""
    user = antispam._cached_user(str(chat_id), str(user_id))
    if not user:
        return False
    if antispam._owner_id(str(chat_id)) == str(user_id):
        return True
    rank_name = user.get("rank") or ""
    rank_data = next((r for r in RANKS if r["name"] == rank_name), RANKS[0])
    return "stopwords" in rank_data.get("perms", [])


_CHAT_ADMIN_403 = ("⚠️ Не удалось изменить чат: бот должен быть администратором чата "
                   "с правом «Изменение информации о чате».")
_CHAT_ADMIN_403_ADMIN = ("⚠️ Не удалось выполнить: бот должен быть администратором чата "
                         "с правом «Добавление администраторов».")


def _handle_muted_message(chat_id, user_id, text, sender, attachments):
    """Учёт сообщения замьюченного в фоне (может ходить в БД за страйками/кипом)."""
    try:
        spam = antispam.check(chat_id, user_id, text, sender=sender, attachments=attachments)
        if not spam:
            return
        if spam.get("kick"):
            username = (sender or {}).get("name") or (sender or {}).get("username") or "Пользователь"
            threading.Thread(
                target=kick_spammer,
                args=(chat_id, user_id, spam.get("name") or username, spam.get("announce")),
                daemon=True,
            ).start()
    except Exception as e:
        logger.error(f"[MUTED] Ошибка обработки сообщения замьюченного: {e}")


def _process_update(data):
    """Обработка события в фоне — вебхук к этому моменту уже ответил MAX 200 OK."""
    try:
        update_type = data.get("update_type")

        # 🛡 Каналы: запоминаем id канала и НИКОГДА не обрабатываем сообщения/нажатия из канала
        # (бот не пишет в канал — только события подписки user_added/user_removed с is_channel).
        recipient_ev = ((data.get("message") or {}).get("recipient") or {})
        event_chat_id = recipient_ev.get("chat_id") or data.get("chat_id")
        event_chat_type = recipient_ev.get("chat_type")
        if event_chat_id:
            if event_chat_type:
                _chat_type_cache[str(event_chat_id)] = event_chat_type
            if data.get("is_channel") or event_chat_type == "channel":
                _remember_channel(event_chat_id)
        is_channel_event = bool(data.get("is_channel")) or event_chat_type == "channel"
        if is_channel_event and update_type in ("message_created", "message_callback", "bot_started"):
            logger.info(f"[CHANNEL] Игнорирую событие из канала {event_chat_id} ({update_type}) — бот в канал не пишет")
            return

        # 📢 /инфо: ленивая рассылка при активности бота (без фонового таймера и ночной паузы).
        # Пока бот спит (нет входящих событий), ничего не отправляется.
        try:
            maybe_send_promo(os.getenv("MAIN_CHAT_ID", "-81561236299954"), api_send)
        except Exception as e:
            logger.error(f"[PROMO] Ошибка рассылки: {e}")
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

        if update_type == "bot_started":
            # MAX присылает bot_started БЕЗ объекта message: chat_id и user лежат на верхнем уровне
            chat_id = data.get("chat_id") or (data.get("chat") or {}).get("chat_id")
            user = data.get("user") or {}
            user_id = user.get("user_id")
            username = user.get("name") or user.get("username") or "Пользователь"
            if chat_id and user_id:
                reply = cmd_start(chat_id, user_id, username)
                touch_last_seen(chat_id, user_id)
                if reply:
                    if isinstance(reply, dict):
                        api_send(chat_id, reply["text"], buttons=reply.get("buttons"))
                    else:
                        api_send(chat_id, reply)
            return

        if update_type == "message_created":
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
                    _diag["spam_branch"] += 1
                    _diag_add("last_spam", (time.time(), str(chat_id), str(user_id),
                                            str(current_message_id), str(spam.get("reason"))))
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

            # 🚫 Стоп-слова чата: удалить сообщение с запрещённым словом
            if (update_type == "message_created" and text and not text.startswith("/")
                    and current_message_id):
                words = _chat_stopwords(chat_id)
                if words and not _stopword_bypass(chat_id, user_id):
                    banned = find_stopword(chat_id, text, words=words)
                    if banned:
                        fast_delete_now(chat_id, current_message_id)
                        api_send(chat_id, f"🚫 **{username}**, слово «{banned}» запрещено в этом чате.")
                        return

            if current_message_id:
                save_recent_message(chat_id, current_message_id, user_id)

            reply = None

            # «Наивные» команды игроков (/работы, /ранги, /коси, /прафиль, /снять варн...)
            # сводим к каноническим до разбора команд ниже.
            if text.startswith("/"):
                text = canonicalize_command(text)

            if text.startswith("/старт"):
                reply = cmd_start(chat_id, user_id, username)
            elif text.startswith("/профиль"):
                reply = cmd_profile(chat_id, user_id)
            elif text.startswith("/мой_ранг"):
                reply = cmd_my_rank(chat_id, user_id)
            elif text.startswith("/ранги"):
                reply = ranks_list_text(RANKS)
            elif text.startswith("/казино"):
                reply = handle_callback(chat_id, user_id, "casino_menu")
            elif text.startswith("/питомцы"):
                reply = handle_callback(chat_id, user_id, "pets")
            elif text.startswith("/бусты"):
                reply = handle_callback(chat_id, user_id, "boosts")
            elif text.startswith("/магазин_рангов"):
                reply = handle_callback(chat_id, user_id, "rank_shop")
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

            elif text.startswith("/купить_питомца"):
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

            elif text.startswith("/варны"):
                args = text.split(maxsplit=1)
                target_id = args[1].strip() if len(args) > 1 else _reply_target_id(chat_id, message)
                if not target_id:
                    target_id = user_id
                reply = cmd_warns(chat_id, user_id, target_id)

            elif text.startswith("/варн"):
                args_rest = text[len("/варн"):].strip()
                target_id, reason = None, ""
                if args_rest:
                    parts = args_rest.split(maxsplit=1)
                    if parts[0].isdigit():
                        target_id = parts[0]
                        reason = parts[1].strip() if len(parts) > 1 else ""
                    else:
                        reason = args_rest
                if not target_id:
                    target_id = _reply_target_id(chat_id, message)
                if not target_id:
                    reply = "❌ Формат: `/варн <ID> [причина]` или ответь на сообщение + `/варн [причина]`"
                else:
                    reply = cmd_warn(chat_id, user_id, target_id, reason)

            elif text.startswith("/снять_варн"):
                args = text.split(maxsplit=1)
                target_id = args[1].strip() if len(args) > 1 else _reply_target_id(chat_id, message)
                if not target_id:
                    reply = "❌ Формат: `/снять_варн <ID>` или ответь на сообщение + `/снять_варн`"
                else:
                    reply = cmd_unwarn(chat_id, user_id, target_id)

            elif text.startswith("/удалить"):
                reply_mid = _get_reply_mid(message)
                if not reply_mid:
                    reply = "❌ Ответь на сообщение, которое нужно удалить: `/удалить`"
                else:
                    res = cmd_delete_message(chat_id, user_id, reply_mid)
                    if isinstance(res, dict):
                        ok = fast_delete_now(chat_id, res["mid"])
                        api_send(chat_id, res["text"] if ok
                                 else "⚠️ Не удалось удалить сообщение (нужны права администратора чата).")
                    else:
                        api_send(chat_id, res)
                    reply = None

            elif text.startswith("/закрепить"):
                reply_mid = _get_reply_mid(message)
                if not reply_mid:
                    reply = "❌ Ответь на сообщение, которое нужно закрепить: `/закрепить`"
                else:
                    res = cmd_pin(chat_id, user_id, reply_mid)
                    if isinstance(res, dict):
                        ok, status = api_pin_message(chat_id, res["mid"])
                        if ok:
                            api_send(chat_id, res["text"])
                        elif status == 403:
                            api_send(chat_id, "⚠️ Не удалось закрепить: бот должен быть администратором чата "
                                              "с правом «Закреплённые сообщения».")
                        elif status == 404:
                            api_send(chat_id, "⚠️ Сообщение не найдено — возможно, оно уже удалено.")
                        else:
                            api_send(chat_id, "⚠️ Не удалось закрепить сообщение.")
                    else:
                        api_send(chat_id, res)
                    reply = None

            elif text.startswith("/открепить"):
                err = cmd_unpin(chat_id, user_id)
                if err:
                    api_send(chat_id, err)
                else:
                    ok, status = api_unpin_message(chat_id)
                    if ok:
                        api_send(chat_id, "📌 Сообщение откреплено.")
                    elif status == 403:
                        api_send(chat_id, "⚠️ Не удалось открепить: бот должен быть администратором чата "
                                          "с правом «Закреплённые сообщения».")
                    elif status == 200:
                        # MAX ответил 200, но success=false — например, «Chat ... has no pinned message».
                        api_send(chat_id, "⚠️ В чате нет закреплённого сообщения, которое бот может открепить. "
                                          "Если закреплённые сообщения остались — снимите их вручную в приложении MAX.")
                    else:
                        api_send(chat_id, "⚠️ Не удалось открепить сообщение.")
                reply = None

            elif text.startswith("/очистить"):
                args = text[len("/очистить"):].strip().split()
                reply_target = _reply_target_id(chat_id, message)
                target_id, limit = None, None
                if reply_target:
                    target_id = reply_target
                    if args and args[0].isdigit():
                        limit = int(args[0])
                elif args:
                    target_id = args[0]
                    if len(args) > 1 and args[1].isdigit():
                        limit = int(args[1])
                if not target_id:
                    reply = "❌ Формат: `/очистить <ID> [N]` или ответь на сообщение + `/очистить [N]`"
                else:
                    res = cmd_clean_user(chat_id, user_id, target_id, limit)
                    if isinstance(res, dict):
                        api_send(chat_id, res["text"])
                        threading.Thread(target=clean_user_messages,
                                         args=(chat_id, res["target_id"], res["limit"], res["announce"]),
                                         daemon=True).start()
                    else:
                        api_send(chat_id, res)
                    reply = None

            elif text.startswith("/стопслова"):
                reply = cmd_stopwords_list(chat_id, user_id)

            elif text.startswith("/стопслово"):
                word = text[len("/стопслово"):].strip()
                reply = cmd_stopword_add(chat_id, user_id, word)
                _stopwords_cache.pop(str(chat_id), None)

            elif text.startswith("/разстопслово"):
                word = text[len("/разстопслово"):].strip()
                reply = cmd_stopword_remove(chat_id, user_id, word)
                _stopwords_cache.pop(str(chat_id), None)

            elif text.startswith("/журнал"):
                args = text.split(maxsplit=1)
                reply = cmd_journal(chat_id, user_id, args[1].strip() if len(args) > 1 else None)

            elif text.startswith("/титул"):
                reply = cmd_set_title(chat_id, user_id, text[len("/титул"):].strip())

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
                    args_text = text[len("/выдать"):].strip()
                    reply_target = _reply_target_id(chat_id, message)
                    target_id, amount_str = None, None
                    if reply_target:
                        target_id, amount_str = reply_target, args_text
                    else:
                        parts = args_text.split(maxsplit=1)
                        if len(parts) == 2:
                            target_id, amount_str = parts[0].strip(), parts[1].strip()
                    if not target_id or not amount_str:
                        api_send(chat_id, "❌ Формат: `/выдать <ID> <сумма>` или ответь на сообщение + `/выдать <сумма>`")
                    else:
                        api_send(chat_id, cmd_give_coins(chat_id, user_id, target_id, amount_str))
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
                if not (is_bot_owner(user_id, chat_id) or has_perm(chat_id, user_id, "assign_roles")):
                    api_send(chat_id, "❌ Нет прав!")
                else:
                    err = mod_check(chat_id, user_id, "assign_roles")
                    if err:
                        api_send(chat_id, err)
                        reply = None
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
                            log_mod_action(chat_id, user_id, "assign_rank", target_id, rank_name)
                            target = get_user(chat_id, target_id)
                            api_send(chat_id, f"✅ **{target.get('username') or target_id}** → **{rank_name}**")
                        else:
                            api_send(chat_id, f"❌ Доступные: {', '.join(valid_ranks)}")
            elif text.startswith("/статистика"):
                if not has_perm(chat_id, user_id, "stats"):
                    api_send(chat_id, "❌ Нет прав!")
                else:
                    stats = cmd_statistics(chat_id, user_id)
                    if isinstance(stats, dict):
                        api_send(chat_id, stats["text"], buttons=stats.get("buttons"))
                    else:
                        api_send(chat_id, stats)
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
                api_send(chat_id, result)
                reply = None

            elif text.startswith("/дуэль"):
                args = text.split(maxsplit=1)
                if len(args) > 1:
                    reply = cmd_duel(chat_id, user_id, args[1].strip())
                else:
                    reply = "❌ Формат: `/дуэль <ставка>`"

            elif text.startswith("/") and text.split(maxsplit=1)[0][1:].lower() in RP_COMMANDS:
                # 🤗 РП-команды: цель — ответ на сообщение или ID вторым словом
                rp_cmd = text.split(maxsplit=1)[0][1:].lower()
                args = text.split(maxsplit=1)
                arg = args[1].strip() if len(args) > 1 else ""
                if arg:
                    target_id = arg if arg.isdigit() else None
                else:
                    target_id = _reply_target_id(chat_id, message)
                if not target_id:
                    reply = (f"❌ Формат: `/{rp_cmd} <ID>` или ответь на сообщение + `/{rp_cmd}`")
                else:
                    reply = cmd_rp(chat_id, user_id, rp_cmd, str(target_id))

            elif text.startswith("/брак"):
                # 💍 /брак — инфо о своём браке; /брак <ID> или ответ + /брак — предложение
                args = text.split(maxsplit=1)
                arg = args[1].strip() if len(args) > 1 else ""
                target_id = arg if arg.isdigit() else None
                if not target_id and not arg:
                    target_id = _reply_target_id(chat_id, message)
                if target_id:
                    reply = cmd_marriage(chat_id, user_id, str(target_id))
                elif arg:
                    reply = "❌ Формат: `/брак <ID>` или ответь на сообщение + `/брак`"
                else:
                    reply = cmd_marriage_info(chat_id, user_id)

            elif text.startswith("/развод"):
                reply = cmd_divorce(chat_id, user_id)

            elif text.startswith("/канал"):
                reply = cmd_channel(chat_id, user_id)

            elif text.startswith("/инфо"):
                reply = {"text": HOURLY_PROMO, "buttons": hourly_promo_buttons()}

            # ===== 🛡 Редактирование чата (ранги 13–14) =====
            elif text.startswith("/название"):
                err = mod_check(chat_id, user_id, "edit_chat_title")
                title = text[len("/название"):].strip()
                if err:
                    api_send(chat_id, err)
                elif not title or len(title) > 200:
                    api_send(chat_id, "❌ Формат: `/название <текст>` (1–200 символов)")
                else:
                    ok, status = api_patch_chat(chat_id, {"title": title})
                    if ok:
                        log_mod_action(chat_id, user_id, "chat_title", None, title[:80])
                        api_send(chat_id, f"✏️ Название чата изменено: **{title}**")
                    elif status == 403:
                        api_send(chat_id, _CHAT_ADMIN_403)
                    else:
                        api_send(chat_id, "⚠️ Не удалось изменить название чата.")
                reply = None

            elif text.startswith("/описание"):
                err = mod_check(chat_id, user_id, "edit_chat_desc")
                desc = text[len("/описание"):].strip()
                if err:
                    api_send(chat_id, err)
                elif not desc:
                    api_send(chat_id, "❌ Формат: `/описание <текст>` (`/описание сбросить` — очистить)")
                else:
                    clearing = desc.lower() in ("сбросить", "очистить")
                    if not clearing and len(desc) > 16000:
                        api_send(chat_id, "❌ Описание — до 16000 символов")
                    else:
                        ok, status = api_patch_chat(chat_id, {"description": "" if clearing else desc})
                        if ok:
                            log_mod_action(chat_id, user_id, "chat_desc", None,
                                           "" if clearing else desc[:80])
                            api_send(chat_id, "✏️ Описание чата очищено." if clearing
                                     else "✏️ Описание чата обновлено.")
                        elif status == 403:
                            api_send(chat_id, _CHAT_ADMIN_403)
                        else:
                            api_send(chat_id, "⚠️ Не удалось изменить описание чата.")
                reply = None

            elif text.startswith("/аватар"):
                err = mod_check(chat_id, user_id, "edit_chat_icon")
                url = text[len("/аватар"):].strip()
                if err:
                    api_send(chat_id, err)
                elif not (url.startswith("http://") or url.startswith("https://")):
                    api_send(chat_id, "❌ Формат: `/аватар <ссылка http(s)://…>`")
                else:
                    ok, status = api_patch_chat(chat_id, {"icon": {"url": url}})
                    if ok:
                        log_mod_action(chat_id, user_id, "chat_icon", None, url[:80])
                        api_send(chat_id, "🖼 Аватар чата обновлён.")
                    elif status == 403:
                        api_send(chat_id, _CHAT_ADMIN_403)
                    else:
                        api_send(chat_id, "⚠️ Не удалось изменить аватар чата.")
                reply = None

            elif text.startswith("/объявление"):
                err = mod_check(chat_id, user_id, "announce")
                ann = text[len("/объявление"):].strip()
                if err:
                    api_send(chat_id, err)
                elif not ann:
                    api_send(chat_id, "❌ Формат: `/объявление <текст>`")
                elif len(ann) > 4000:
                    api_send(chat_id, "❌ Слишком длинное объявление (до 4000 символов)")
                else:
                    sent = api_send(chat_id, ann)
                    mid = _extract_mid(sent)
                    pinned = False
                    if mid:
                        pinned, _ = api_pin_message(chat_id, mid)
                    log_mod_action(chat_id, user_id, "announce", None, ann[:80])
                    api_send(chat_id, "📢 Объявление опубликовано и закреплено." if pinned
                             else "📢 Объявление опубликовано (закрепить не удалось — проверь права бота).")
                reply = None

            elif text.startswith("/админ"):
                err = mod_check(chat_id, user_id, "chat_admins")
                args = text.split(maxsplit=1)
                target_id = args[1].strip() if len(args) > 1 else _reply_target_id(chat_id, message)
                if err:
                    api_send(chat_id, err)
                elif not target_id:
                    api_send(chat_id, "❌ Формат: `/админ <ID>` или ответь на сообщение + `/админ`")
                else:
                    ok, status = api_add_chat_admin(chat_id, target_id)
                    target = get_user(chat_id, target_id)
                    name = get_user_name(target) if target else f"ID:{target_id}"
                    if ok:
                        log_mod_action(chat_id, user_id, "chat_admin_add", target_id)
                        api_send(chat_id, f"👑 **{name}** назначен администратором MAX в чате.")
                    elif status == 403:
                        api_send(chat_id, _CHAT_ADMIN_403_ADMIN)
                    else:
                        api_send(chat_id, "⚠️ Не удалось назначить администратора.")
                reply = None

            elif text.startswith("/снять_админа"):
                err = mod_check(chat_id, user_id, "chat_admins")
                args = text.split(maxsplit=1)
                target_id = args[1].strip() if len(args) > 1 else _reply_target_id(chat_id, message)
                if err:
                    api_send(chat_id, err)
                elif not target_id:
                    api_send(chat_id, "❌ Формат: `/снять_админа <ID>` или ответь на сообщение + `/снять_админа`")
                else:
                    ok, status = api_remove_chat_admin(chat_id, target_id)
                    target = get_user(chat_id, target_id)
                    name = get_user_name(target) if target else f"ID:{target_id}"
                    if ok:
                        log_mod_action(chat_id, user_id, "chat_admin_remove", target_id)
                        api_send(chat_id, f"✅ **{name}** снят с администраторов MAX в чате.")
                    elif status == 403:
                        api_send(chat_id, _CHAT_ADMIN_403_ADMIN)
                    else:
                        api_send(chat_id, "⚠️ Не удалось снять администратора.")
                reply = None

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
                    # КНБ перенесена во вкладку казино: без аргументов — экран ставок
                    reply = casino_bet_screen(chat_id, user_id, "knb")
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
    finally:
        with _update_stats_lock:
            _update_stats["completed"] += 1
            _update_stats["last_done"] = time.time()


def daily_bonuses_loop(interval_seconds=60):
    """Фоновый поток: раз в минуту начисляет ежедневные бонусы — подписчикам канала (CHANNEL_BONUS,
    растёт со стажем подписки) и бонус ранга (daily_coins из RANKS), кому ещё не выдано за сегодня."""
    while True:
        try:
            granted = grant_daily_channel_bonus(
                CHANNEL_BONUS,
                weekly_growth=CHANNEL_PROMO.get("weekly_growth", 100),
                max_growth_weeks=CHANNEL_PROMO.get("max_growth_weeks", 10),
            )
            if granted:
                logger.info(f"[CHANNEL] Ежедневный бонус +{CHANNEL_BONUS} (+рост со стажем) начислен подписчикам: {granted}")
            rank_granted = grant_daily_rank_bonus()
            if rank_granted:
                logger.info(f"[RANK] Ежедневный бонус ранга начислен: {rank_granted}")
        except Exception as e:
            logger.error(f"[BONUS] Ошибка автоначисления: {e}")
        time.sleep(interval_seconds)


def _channel_draw_pass(now=None):
    """Один проход еженедельного розыгрыша среди подписчиков канала.
    Проводит розыгрыш в каждом чате, где есть подписчики и в этом чате за неделю ещё не проводили.
    Возвращает число проведённых розыгрышей. Вызывается из channel_draw_loop (и из тестов)."""
    now = now or datetime.now()
    weekday = CHANNEL_PROMO.get("weekly_draw_weekday", 6)
    draw_hour = CHANNEL_PROMO.get("weekly_draw_hour", 20)
    prize = CHANNEL_PROMO.get("weekly_draw_prize", 5000)
    due = (now.weekday() > weekday) or (now.weekday() == weekday and now.hour >= draw_hour)
    if not due:
        return 0
    done = 0
    week_key = channel_week_key(now)
    for chat_id in get_channel_chats_for_draw(week_key):
        try:
            res = draw_channel_weekly(chat_id, week_key, prize)
            if not res:
                continue
            winner_id, won_prize = res
            winner = get_user(chat_id, winner_id)
            name = (winner or {}).get("username") or f"ID:{winner_id}"
            text = (f"🎉 **Еженедельный розыгрыш среди подписчиков канала!**\n\n"
                    f"🏆 Победитель: **{name}** — **+{won_prize} монет**!\n\n"
                    f"Хочешь участвовать? Подпишись на канал — кнопка ниже.")
            api_send(chat_id, text, buttons=[[
                {"type": "link", "text": "📢 Подписаться на канал",
                 "url": "https://max.ru/channel_novogod32"}
            ]])
            logger.info(f"[CHANNEL DRAW] {chat_id} {week_key}: победитель {winner_id}, +{won_prize}")
            done += 1
        except Exception as e:
            logger.error(f"[CHANNEL DRAW] Ошибка в чате {chat_id}: {e}")
    return done


def channel_draw_loop(interval_seconds=60):
    """Фоновый поток: еженедельный розыгрыш среди подписчиков канала (по проходу не чаще раза в 10 минут)."""
    retry_after = 0
    while True:
        try:
            if time.time() >= retry_after:
                _channel_draw_pass()
                retry_after = time.time() + 600
        except Exception as e:
            logger.error(f"[CHANNEL DRAW] Ошибка: {e}")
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

# Авто-рассылка /инфо: без фонового потока — отправляется из _process_update при входящих
# событиях, если прошло PROMO["interval_minutes"] минут (бот при простое может уснуть).

# Ежедневное автоначисление: бонус канала + бонус ранга (фоновый поток)
try:
    threading.Thread(target=daily_bonuses_loop, daemon=True, name="daily-bonuses").start()
except Exception as e:
    logger.error(f"[BONUS] Не удалось запустить автоначисление: {e}")

# Еженедельный розыгрыш среди подписчиков канала (фоновый поток)
try:
    threading.Thread(target=channel_draw_loop, daemon=True, name="channel-draw").start()
except Exception as e:
    logger.error(f"[CHANNEL DRAW] Не удалось запустить розыгрыш: {e}")

# Авто-викторина по расписанию (GAMES['quiz_hours']) (фоновый поток)
try:
    threading.Thread(target=quiz_schedule_loop,
                     args=(os.getenv("MAIN_CHAT_ID", "-81561236299954"), api_send),
                     daemon=True, name="quiz-schedule").start()
except Exception as e:
    logger.error(f"[QUIZ] Не удалось запустить расписание викторин: {e}")

# Сторож пула обработки обновлений: если пул завис — перезапускает воркер
try:
    threading.Thread(target=update_pool_watchdog, daemon=True, name="update-watchdog").start()
except Exception as e:
    logger.error(f"[WATCHDOG] Не удалось запустить: {e}")


def keep_alive_loop(interval_seconds=600):
    """Render бесплатно усыпляет веб-сервис после 15 минут без входящих запросов.
    Пингуем собственный публичный /health, чтобы бот не засыпал (744 ч/мес в лимите 750 ч).
    На не-Render окружении RENDER_EXTERNAL_URL не задан — поток ничего не делает."""
    base = (os.getenv("RENDER_EXTERNAL_URL") or "").strip().rstrip("/")
    if not base:
        return
    url = base + "/health"
    while True:
        time.sleep(interval_seconds)
        try:
            r = requests.get(url, timeout=20)
            logger.info(f"[KEEPALIVE] {url} -> {r.status_code}")
        except Exception as e:
            logger.error(f"[KEEPALIVE] Ошибка: {e}")


# Не даём Render усыплять сервис (работает только при заданном RENDER_EXTERNAL_URL)
try:
    if os.getenv("RENDER_EXTERNAL_URL"):
        threading.Thread(target=keep_alive_loop, daemon=True, name="keep-alive").start()
except Exception as e:
    logger.error(f"[KEEPALIVE] Не удалось запустить: {e}")


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)