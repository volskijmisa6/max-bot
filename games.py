"""Развлечения для участников чата.

  • 🎰 Слоты            — /слоты <ставка>
  • 🧠 Викторина        — /викторина (вопрос с кнопками-вариантами)
  • 🔢 Угадай число     — /угадай (число 1–100, отвечать числом в чат)
  • ✊ Камень-ножницы-бумага — /кнб <камень|ножницы|бумага> [ставка]
  • 🔮 Предсказание дня — /предсказание

Состояние викторин и «угадай число» хранится в памяти процесса —
это мини-игры, после перезапуска они просто сбрасываются.
"""
import random
import threading
import time

from config import GAMES

_lock = threading.Lock()

# ---------- Викторина ----------
QUIZ_QUESTIONS = [
    {"q": "Какая планета Солнечной системы самая большая?",
     "options": ["Земля", "Юпитер", "Сатурн", "Нептун"], "correct": 1},
    {"q": "Сколько будет 7 × 8?", "options": ["54", "56", "64", "48"], "correct": 1},
    {"q": "Какой газ преобладает в атмосфере Земли?",
     "options": ["Кислород", "Углекислый газ", "Азот", "Аргон"], "correct": 2},
    {"q": "Кто написал «Войну и мир»?",
     "options": ["Ф. Достоевский", "Л. Толстой", "А. Чехов", "И. Тургенев"], "correct": 1},
    {"q": "Столица Австралии?", "options": ["Сидней", "Мельбурн", "Канберра", "Перт"], "correct": 2},
    {"q": "Какое животное — самое быстрое на земле?",
     "options": ["Гепард", "Лев", "Лошадь", "Антилопа гну"], "correct": 0},
    {"q": "Сколько цветов в радуге?", "options": ["5", "6", "7", "9"], "correct": 2},
    {"q": "Какой химический элемент обозначается символом «O»?",
     "options": ["Золото", "Кислород", "Осмий", "Олово"], "correct": 1},
    {"q": "В какой стране изобрели бумагу?",
     "options": ["Египет", "Китай", "Греция", "Индия"], "correct": 1},
    {"q": "Сколько минут в сутках?", "options": ["1200", "1440", "1600", "1800"], "correct": 1},
    {"q": "Кто первым ступил на Луну?",
     "options": ["Ю. Гагарин", "Н. Армстронг", "Б. Олдрин", "Д. Гленн"], "correct": 1},
    {"q": "Какой океан самый большой?",
     "options": ["Атлантический", "Индийский", "Тихий", "Северный Ледовитый"], "correct": 2},
]

_quizzes = {}  # chat_id -> {"id", "q", "answered", "created", "answered_by"}
_quiz_cooldown = {}  # chat_id -> метка времени, раньше которой викторину не запустить
_quiz_daily = {}  # (chat_id, user_id, дата) -> сколько наград за викторину уже получено

# Анти-фарм: викторину нельзя запускать бесконечно — один вопрос на чат
# и кулдаун между запусками (GAMES["quiz_cooldown_sec"], по умолчанию 3 мин).
# Награду получает только тот, кто первым ответил правильно, и не больше
# GAMES["quiz_daily_limit"] раз в день (по умолчанию 3).
QUIZ_COOLDOWN = GAMES.get("quiz_cooldown_sec", 180)


def start_quiz(chat_id):
    """Начинает новую викторину в чате.
    Возвращает одно из:
      (quiz_id, вопрос)              — вопрос задан;
      (None, "active", остаток_сек)  — вопрос уже идёт;
      (None, "cooldown", остаток_сек)— викторина на кулдауне."""
    key = str(chat_id)
    now = time.time()
    with _lock:
        cur = _quizzes.get(key)
        if cur and not cur["answered"] and now - cur["created"] < GAMES.get("quiz_ttl_sec", 180):
            return None, "active", int(GAMES.get("quiz_ttl_sec", 180) - (now - cur["created"]))
        ready_at = _quiz_cooldown.get(key, 0)
        if now < ready_at:
            return None, "cooldown", int(ready_at - now)
        q = random.choice(QUIZ_QUESTIONS)
        quiz_id = int(time.time() * 1000) % 100000000
        _quizzes[key] = {"id": quiz_id, "q": q, "answered": False, "created": now, "answered_by": None}
        _quiz_cooldown[key] = now + QUIZ_COOLDOWN
        return quiz_id, q


def answer_quiz(chat_id, quiz_id, idx, user_id=None):
    """Проверяет ответ. Возвращает (result, вопрос|сообщение):
    result = True (верно, награда этому user_id), "limit" (верно, но дневной
    лимит наград исчерпан), False (неверно), None (викторина неактивна).
    Правильный ответ засчитывается только первому ответившему и только один раз."""
    with _lock:
        cur = _quizzes.get(str(chat_id))
        if not cur or cur["id"] != quiz_id:
            return None, "Эта викторина уже неактивна"
        if cur["answered"]:
            return None, "Ответ уже получен!"
        if time.time() - cur["created"] > GAMES.get("quiz_ttl_sec", 180):
            _quizzes.pop(str(chat_id), None)
            return None, "Время вышло — начни новую: /викторина"
        if idx == cur["q"]["correct"]:
            cur["answered"] = True
            cur["answered_by"] = str(user_id) if user_id is not None else None
            if user_id is not None:
                day = time.strftime("%Y-%m-%d")
                dkey = (str(chat_id), str(user_id), day)
                limit = GAMES.get("quiz_daily_limit")
                if limit is not None and _quiz_daily.get(dkey, 0) >= limit:
                    return "limit", cur["q"]
                _quiz_daily[dkey] = _quiz_daily.get(dkey, 0) + 1
            return True, cur["q"]
        return False, cur["q"]


def quiz_active(chat_id):
    """Есть ли в чате ещё не отвеченный вопрос (чтобы не плодить кнопки)."""
    with _lock:
        cur = _quizzes.get(str(chat_id))
        if not cur or cur["answered"]:
            return False
        if time.time() - cur["created"] > GAMES.get("quiz_ttl_sec", 180):
            _quizzes.pop(str(chat_id), None)
            return False
        return True


# ---------- Угадай число ----------
_guesses = {}  # chat_id -> {"number", "created", "started_by"}
_guess_cooldown = {}  # chat_id -> метка времени, раньше которой новую игру не начать
_guess_daily = {}  # (chat_id, дата) -> сколько игр с наградой уже было


def _guess_cooldown_left(chat_id):
    ready_at = _guess_cooldown.get(str(chat_id), 0)
    return max(0, int(ready_at - time.time()))


def start_guess(chat_id, user_id):
    """Начинает игру. Возвращает:
      (True, число)            — игра пошла (награда будет начислена за победу);
      (False, "active", N)     — игра уже идёт;
      (False, "cooldown", sec) — ещё рано (кулдаун на чат);
      (False, "limit", None)   — дневной лимит игр в чате исчерпан.
    Когда лимит наград на сегодня исчерпан, игра всё равно запускается,
    но с пометкой reward=False — чтобы не платить бесконечно."""
    key = str(chat_id)
    now = time.time()
    with _lock:
        cur = _guesses.get(key)
        if cur and now - cur["created"] < GAMES.get("guess_ttl_min", 10) * 60:
            return False, "active", int(GAMES.get("guess_ttl_min", 10) * 60 - (now - cur["created"]))
        left = _guess_cooldown_left(key)
        if left > 0:
            return False, "cooldown", left
        day = time.strftime("%Y-%m-%d")
        limit = GAMES.get("guess_daily_limit")
        reward = True
        if limit is not None and _guess_daily.get((key, day), 0) >= limit:
            reward = False
        number = random.randint(1, 100)
        _guesses[key] = {"number": number, "created": now, "started_by": str(user_id), "reward": reward}
        _guess_cooldown[key] = now + GAMES.get("guess_cooldown_sec", 300)
        if reward:
            _guess_daily[(key, day)] = _guess_daily.get((key, day), 0) + 1
        return True, number


def guess_active(chat_id):
    with _lock:
        cur = _guesses.get(str(chat_id))
        if not cur:
            return False
        if time.time() - cur["created"] > GAMES.get("guess_ttl_min", 10) * 60:
            _guesses.pop(str(chat_id), None)
            return False
        return True


def guess_reward_on(chat_id):
    """Начисляется ли награда за победу в текущей игре (дневной лимит не исчерпан)."""
    with _lock:
        cur = _guesses.get(str(chat_id))
        return bool(cur and cur.get("reward", True))


def try_guess(chat_id, number):
    """Проверяет догадку. Возвращает None (игры нет) или dict:
    {"status": "low"|"high"|"correct", "number": загаданное, "reward": bool}."""
    with _lock:
        cur = _guesses.get(str(chat_id))
        if not cur:
            return None
        if time.time() - cur["created"] > GAMES.get("guess_ttl_min", 10) * 60:
            _guesses.pop(str(chat_id), None)
            return None
        target = cur["number"]
        if number == target:
            _guesses.pop(str(chat_id), None)
            return {"status": "correct", "number": target, "reward": cur.get("reward", True)}
        return {"status": "low" if number < target else "high", "number": target}


# ---------- Камень-ножницы-бумага ----------
KNB_CHOICES = {"камень": "🪨", "ножницы": "✂️", "бумага": "📄"}
KNB_BEATS = {"камень": "ножницы", "ножницы": "бумага", "бумага": "камень"}


def parse_knb(choice):
    c = (choice or "").strip().lower()
    if c in ("к", "камень", "rock", "r"):
        return "камень"
    if c in ("н", "ножницы", "scissors", "s"):
        return "ножницы"
    if c in ("б", "бумага", "paper", "p"):
        return "бумага"
    return None


# ---------- Предсказание дня ----------
PREDICTIONS = [
    "🌟 Сегодня звёзды на твоей стороне — не упусти возможность!",
    "💰 Деньги любят тебя: возможно, скоро пополнится кошелёк.",
    "🍀 Удача уже рядом — сделай первый шаг!",
    "😎 Ты сегодня в ударе — окружающие это заметят.",
    "🔥 Запомни этот день: он может стать началом чего-то большого.",
    "🧘 Не спеши — спокойствие принесёт тебе победу.",
    "🎁 Приятный сюрприз ждёт тебя впереди.",
    "📚 Новые знания сегодня окупятся сторицей.",
    "🤝 Хороший разговор принесёт неожиданную пользу.",
    "🌙 Отдохни вечером — завтра будет новый виток удачи.",
    "⭐ Твоя настойчивость скоро будет вознаграждена.",
    "🎯 Сегодня отличный день, чтобы попробовать что-то новое.",
]


def prediction():
    return random.choice(PREDICTIONS)
