"""Железная защита от спама для чата MAX.

Что ловит:
  • флуд — больше N сообщений за короткое окно (считаются и команды);
  • массовый флуд — больше M сообщений за окно → немедленное удаление из чата;
  • повторы — одинаковые (после нормализации) сообщения несколько раз подряд;
  • спам-текст — «стены» из одинаковых символов/коротких повторов («аааааа», «ыыыыыы»);
  • стикерный спам — много стикеров подряд → мут сразу, без ожидания 2-го страйка;
  • ссылки — запрещены всем, кроме владельца бота и создателя чата.

Смех («ахаха», «хахаха», «хихи», «лол», «ржу») не считается спамом.

Нарушение: сообщение удаляется, пользователю добавляется страйк.
Со 2-го страйка — автоматический мут с эскалацией: 10 мин → 1 ч → 6 ч → 24 ч.
На kick_after_strikes-м страйке (или при массовом флуде) — удаление из чата.
Страйки сгорают через 24 часа без нарушений.
Владелец бота и модераторы (право mute_1h) не проверяются.
Действующий мут: любые сообщения (включая команды) молча удаляются.

Для экономии трафика строка пользователя кэшируется в памяти на несколько
секунд (user_cache_ttl_sec), а кэш сбрасывается при ручных /мут и /размут.
"""
import json
import os
import re
import ssl
import threading
import time
import urllib.request
from collections import Counter, deque
from datetime import datetime, timedelta

from config import ANTISPAM, RANKS
from database import get_user, get_bot_owner, set_mute, add_spam_strike, parse_datetime, is_bot_owner_anywhere

BOT_USER_ID = os.getenv("BOT_USER_ID", "627346903")

_URL_RE = re.compile(r"(https?://|www\.|t\.me/|telegram\.me/|vk\.com/|\.ru/|\.com/)", re.IGNORECASE)
_NON_WORD_RE = re.compile(r"[^\w\s]", re.UNICODE)
_MULTI_SPACE_RE = re.compile(r"\s+")
_REPEAT_CHAR_RE = re.compile(r"(.)\1+")

# Смех: слова-смешки и «слоговый» смех из букв а/х/е/и/о/у («ахахаха», «хаха», «хихи», «хехе»)
_LAUGH_WORDS = {"лол", "лолл", "lol", "кек", "ржу", "ору", "рофл", "rofl", "лмао", "lmao", "азаза", "заза", "хайп"}
_LAUGH_TOKEN_RE = re.compile(r"^[ахеиоуa]+$")


def is_laughter(text):
    """Похоже ли сообщение на смех («ахаха», «хахаха», «хихи», «лол», «ржу» и т.п.).
    Такой текст не считается «спам-текстом» и повтором сообщений."""
    words = re.findall(r"[a-zа-яё]+", (text or "").lower())
    if not words:
        return False
    for w in words:
        if w in _LAUGH_WORDS:
            continue
        core = w.lstrip("п")  # «пхаха» → «хаха»
        if len(core) < 2 or "х" not in core or not _LAUGH_TOKEN_RE.match(core):
            return False
    return True


def _has_sticker(attachments):
    """Есть ли среди вложений сообщения стикер (MAX: {"type": "sticker", ...})."""
    for a in attachments or []:
        if isinstance(a, dict) and str(a.get("type", "")).lower() == "sticker":
            return True
    return False


def normalize_text(text):
    """Нормализует текст для поиска повторов: нижний регистр, ё→е, без знаков,
    пробелы схлопнуты, серии одинаковых символов сжаты в один."""
    t = (text or "").lower().replace("ё", "е")
    t = _NON_WORD_RE.sub(" ", t)
    t = _MULTI_SPACE_RE.sub(" ", t).strip()
    t = _REPEAT_CHAR_RE.sub(r"\1", t)
    return t


def is_repetitive(text):
    """Похоже ли сообщение на спам-«стену» из повторов символов или коротких паттернов."""
    s = _MULTI_SPACE_RE.sub("", (text or "").lower())
    if len(s) < ANTISPAM.get("repeat_min_len", 10):
        return False
    top = Counter(s).most_common(1)[0][1]
    if top / len(s) >= ANTISPAM.get("repeat_dominant", 0.45):
        return True
    for size in (1, 2, 3, 4):
        if len(s) >= size * 3 and len(s) % size == 0:
            unit = s[:size]
            if unit * (len(s) // size) == s:
                return True
    return False


def has_link(text):
    return bool(_URL_RE.search(text or ""))


def _fmt_duration(minutes):
    if minutes < 60:
        return f"{minutes} мин"
    return f"{minutes // 60} ч"


class AntiSpam:
    def __init__(self):
        self._lock = threading.Lock()
        self._history = {}        # (chat_id, user_id) -> deque[(ts, text)]
        self._immune_cache = {}   # (chat_id, user_id) -> (is_immune, ts)
        self._owner_cache = {}    # chat_id -> (owner_id, ts)
        self._user_cache = {}     # (chat_id, user_id) -> (user_row, ts)
        self._muted_until = {}    # (chat_id, user_id) -> (until_datetime, display_name) — быстрый путь без БД
        self._sticker_streak = {} # (chat_id, user_id) -> deque[ts] — стикеры подряд (сбрасывается не-стикером)
        self._creator_cache = {}  # chat_id -> (creator_id, ts) — создатель чата (owner_id из MAX API)
        self._bot_owner_any_cache = {}  # user_id -> (is_owner, ts) — владелец бота в каком-либо чате
        self.stats = {"deleted": 0, "muted": 0}

    # ---- кэши (меньше запросов к БД на каждое сообщение) ----
    def invalidate(self, chat_id, user_id):
        """Сбросить кэш пользователя (после ручных /мут, /размут и т.п.)."""
        key = (str(chat_id), str(user_id))
        self._user_cache.pop(key, None)
        self._immune_cache.pop(key, None)
        self._muted_until.pop(key, None)

    def mark_muted(self, chat_id, user_id, until, name=None):
        """Запомнить мут в памяти: сообщения замьюченного удаляются без запроса к БД."""
        if until:
            self._muted_until[(str(chat_id), str(user_id))] = (until, name or f"ID:{user_id}")

    def is_muted_fast(self, chat_id, user_id):
        """Мгновенная проверка мута только по памяти (без запроса к БД)."""
        key = (str(chat_id), str(user_id))
        muted = self._muted_until.get(key)
        if muted:
            if muted[0] > datetime.now():
                return True
            self._muted_until.pop(key, None)
        return False

    def _muted_result(self, chat_id, user_id, now, display_name):
        """Сообщение от замьюченного: сигнал удалить (и кик при массовом флуде)."""
        flood_window = ANTISPAM.get("flood_window_sec", 10)
        flood_kick_max = ANTISPAM.get("flood_kick_max", 15)
        with self._lock:
            hist = self._history.setdefault((chat_id, user_id), deque(maxlen=80))
            hist.append((now, ""))
            recent_n = sum(1 for (t, _) in hist if now - t <= flood_window)
        if recent_n > flood_kick_max:
            add_spam_strike(chat_id, user_id)
            self._user_cache.pop((chat_id, user_id), None)
            self._muted_until.pop((chat_id, user_id), None)
            name = display_name or f"ID:{user_id}"
            return {
                "reason": "массовый флуд",
                "kick": True,
                "name": name,
                "announce": (f"🚫 **{name}** удалён из чата за массовый флуд — "
                             f"все его сообщения удалены (авто-антиспам)."),
            }
        return {"reason": "muted", "announce": None}

    def _cached_user(self, chat_id, user_id):
        ttl = ANTISPAM.get("user_cache_ttl_sec", 20)
        key = (chat_id, user_id)
        now = time.time()
        cached = self._user_cache.get(key)
        if cached and now - cached[1] < ttl:
            return cached[0]
        user = get_user(chat_id, user_id)
        if user:
            self._user_cache[key] = (user, now)
        return user

    def _owner_id(self, chat_id):
        now = time.time()
        cached = self._owner_cache.get(chat_id)
        if cached and now - cached[1] < 60:
            return cached[0]
        owner = get_bot_owner(chat_id)
        self._owner_cache[chat_id] = (owner, now)
        return owner

    def _chat_creator_id(self, chat_id):
        """ID создателя чата (owner_id из MAX API GET /chats/{chatId}), кэш 10 минут."""
        key = str(chat_id)
        now = time.time()
        cached = self._creator_cache.get(key)
        if cached and now - cached[1] < 600:
            return cached[0]
        creator = None
        try:
            token = os.getenv("MAX_API_TOKEN")
            if token:
                req = urllib.request.Request(
                    f"https://platform-api2.max.ru/chats/{key}",
                    headers={"Authorization": token},
                )
                ctx = ssl._create_unverified_context()
                with urllib.request.urlopen(req, timeout=5, context=ctx) as resp:
                    body = json.loads(resp.read().decode("utf-8", "replace"))
                if isinstance(body, dict) and body.get("owner_id") is not None:
                    creator = str(body["owner_id"])
        except Exception:
            creator = None
        if creator:
            self._creator_cache[key] = (creator, now)
        return creator

    def _is_bot_owner_anywhere(self, user_id):
        """Владелец бота хотя бы в одном чате (таблица bot_owners) — кэш 5 минут."""
        uid = str(user_id)
        now = time.time()
        cached = self._bot_owner_any_cache.get(uid)
        if cached and now - cached[1] < 300:
            return cached[0]
        try:
            ok = bool(is_bot_owner_anywhere(uid))
        except Exception:
            ok = False
        self._bot_owner_any_cache[uid] = (ok, now)
        return ok

    def _links_allowed(self, chat_id, user_id):
        """Ссылки в чат разрешены владельцу бота (в любом чате) и создателю чата."""
        uid = str(user_id)
        if str(self._owner_id(str(chat_id)) or "") == uid:
            return True
        if self._is_bot_owner_anywhere(uid):
            return True
        return self._chat_creator_id(chat_id) == uid

    def _is_immune(self, chat_id, user_id, user):
        now = time.time()
        cached = self._immune_cache.get((chat_id, user_id))
        if cached and now - cached[1] < 120:
            return cached[0]
        rank_name = (user or {}).get("rank") or ""
        rank_data = next((r for r in RANKS if r["name"] == rank_name), RANKS[0])
        immune = ("mute_1h" in rank_data.get("perms", [])) or (self._owner_id(chat_id) == user_id)
        self._immune_cache[(chat_id, user_id)] = (immune, now)
        return immune

    def check(self, chat_id, user_id, text, sender=None, attachments=None):
        """Проверяет сообщение. Возвращает None (всё ок) или словарь:
        {"reason": ..., "announce": str|None, "kick": bool, "name": str}.
        При нарушении мут уже выставлен в БД; при kick=True бот удалит
        пользователя из чата (это делает bot.py)."""
        if not ANTISPAM.get("enabled", True):
            return None
        if sender and sender.get("is_bot"):
            return None
        chat_id = str(chat_id)
        user_id = str(user_id)
        if user_id == BOT_USER_ID:
            return None
        text = (text or "").strip()
        key = (chat_id, user_id)
        now = time.time()

        # ⚡ Быстрый путь: если мут уже известен в памяти — ни одного запроса к БД.
        muted = self._muted_until.get(key)
        if muted:
            if muted[0] > datetime.now():
                return self._muted_result(chat_id, user_id, now, muted[1])
            self._muted_until.pop(key, None)

        user = self._cached_user(chat_id, user_id)
        if not user:
            return None

        flood_window = ANTISPAM.get("flood_window_sec", 10)
        flood_max = ANTISPAM.get("flood_max", 6)
        flood_kick_max = ANTISPAM.get("flood_kick_max", 15)

        # Действующий мут: любые сообщения (включая команды) молча удаляются.
        # Если в муте продолжает спамить (>15 сообщений за 10 с) — удаляем из чата.
        mute_until = parse_datetime(user.get("mute_until"))
        if mute_until and mute_until > datetime.now():
            name = user.get("username") or f"ID:{user_id}"
            self._muted_until[key] = (mute_until, name)
            return self._muted_result(chat_id, user_id, now, name)

        # Ссылки запрещены всем, кроме владельца бота и создателя чата.
        # Проверяем ДО иммунитета, чтобы правило действовало и для модераторов.
        link_violation = bool(text) and has_link(text) and not self._links_allowed(chat_id, user_id)

        # Иммунитет: владелец бота и модераторы (право mute_1h), но ссылки им не прощаем
        if self._is_immune(chat_id, user_id, user) and not link_violation:
            return None

        is_cmd = text.startswith("/")
        is_sticker = _has_sticker(attachments)
        dup_window = ANTISPAM.get("dup_window_sec", 60)
        dup_max = ANTISPAM.get("dup_max", 3)
        violation = None
        severe = False

        with self._lock:
            hist = self._history.setdefault((chat_id, user_id), deque(maxlen=80))
            hist.append((now, text))
            recent = [(t, tx) for (t, tx) in hist if now - t <= flood_window]

            # Стикеры подряд: серия сбрасывается любым сообщением без стикера
            streak = self._sticker_streak.setdefault((chat_id, user_id), deque(maxlen=60))
            if is_sticker:
                streak.append(now)
            else:
                streak.clear()
            sticker_window = ANTISPAM.get("sticker_window_sec", 30)
            sticker_recent = sum(1 for t in streak if now - t <= sticker_window)

            laugh = is_laughter(text)
            if len(recent) > flood_kick_max:
                violation = "массовый флуд"
                severe = True
            elif len(recent) > flood_max:
                violation = "флуд"
            elif sticker_recent >= ANTISPAM.get("sticker_max", 5):
                violation = "спам стикерами"
            elif link_violation:
                violation = "ссылка запрещена"
            elif not is_cmd and text:
                norm = normalize_text(text)
                if norm and 2 <= len(norm) <= 300 and not laugh:
                    same = sum(
                        1 for (t, tx) in hist
                        if now - t <= dup_window and normalize_text(tx) == norm
                    )
                    if same >= dup_max:
                        violation = "повтор сообщений"
                if not violation and not laugh and is_repetitive(text):
                    violation = "спам-текст"

        if not violation:
            return None

        # Наказание: страйк
        strikes = add_spam_strike(chat_id, user_id)
        self.stats["deleted"] += 1
        name = user.get("username") or f"ID:{user_id}"
        kick = severe or strikes >= ANTISPAM.get("kick_after_strikes", 5)
        if kick:
            # Удаление из чата (со всеми известными сообщениями) — делает bot.py
            self._user_cache.pop((chat_id, user_id), None)
            return {
                "reason": violation,
                "kick": True,
                "name": name,
                "announce": (f"🚫 **{name}** удалён из чата за {violation} — "
                             f"все его сообщения удалены (авто-антиспам)."),
            }

        mutes = ANTISPAM.get("strike_mutes", {})
        minutes = None
        if violation == "спам стикерами":
            # Стикерный спам — мут сразу, без ожидания второго страйка
            escalated = mutes.get(strikes, 0) if (strikes >= 2 and mutes) else 0
            minutes = max(ANTISPAM.get("sticker_mute_minutes", 60), escalated)
        elif strikes >= 2 and mutes:
            max_key = max(mutes)
            minutes = mutes.get(strikes, mutes[max_key])
        if minutes:
            until = set_mute(chat_id, user_id, minutes / 60.0)
            # обновляем кэш, чтобы мут сразу действовал (и без БД)
            self._muted_until[key] = (until or (datetime.now() + timedelta(minutes=minutes)), name)
            cached = self._user_cache.get((chat_id, user_id))
            if cached:
                u = dict(cached[0])
                u["mute_until"] = until or (datetime.now() + timedelta(minutes=minutes))
                self._user_cache[(chat_id, user_id)] = (u, cached[1])
            self.stats["muted"] += 1

        if minutes:
            announce = (f"🚫 **{name}** получил мут на **{_fmt_duration(minutes)}** "
                        f"(авто-антиспам: {violation}).")
        else:
            announce = (f"⚠️ **{name}**, сообщение удалено: {violation}. "
                        f"Следующее нарушение — мут.")
        return {"reason": violation, "announce": announce, "kick": False, "name": name}


antispam = AntiSpam()
