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

_quizzes = {}  # chat_id -> {"id", "q", "answered", "created", "message_id"}


def start_quiz(chat_id):
    """Начинает новую викторину в чате, возвращает (quiz_id, вопрос)."""
    q = random.choice(QUIZ_QUESTIONS)
    with _lock:
        quiz_id = int(time.time() * 1000) % 100000000
        _quizzes[str(chat_id)] = {"id": quiz_id, "q": q, "answered": False, "created": time.time()}
    return quiz_id, q


def answer_quiz(chat_id, quiz_id, idx):
    """Проверяет ответ. Возвращает (result, вопрос):
    result = True (верно), False (неверно), None (викторина неактивна) + текст причины."""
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
            return True, cur["q"]
        return False, cur["q"]


# ---------- Угадай число ----------
_guesses = {}  # chat_id -> {"number", "created", "started_by"}


def start_guess(chat_id, user_id):
    """Начинает игру. Возвращает (ok, число|None): ok=False — игра уже идёт."""
    with _lock:
        cur = _guesses.get(str(chat_id))
        if cur and time.time() - cur["created"] < GAMES.get("guess_ttl_min", 10) * 60:
            return False, cur["number"]
        number = random.randint(1, 100)
        _guesses[str(chat_id)] = {"number": number, "created": time.time(), "started_by": str(user_id)}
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


def try_guess(chat_id, number):
    """Проверяет догадку. Возвращает None (игры нет) или dict:
    {"status": "low"|"high"|"correct", "number": загаданное}."""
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
            return {"status": "correct", "number": target}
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
