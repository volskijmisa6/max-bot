import re
from config import MUTE_SETTINGS

# Расширенный список запрещённых слов и корней
PROFANITY_WORDS = {
    "heavy": [
        "блять", "блядь", "бляд",
        "пиздец", "пизда", "пиздёж", "пизд",
        "ебать", "ебёт", "ебал", "ебан", "еба",
        "хуй", "хуя", "хуе", "хуйня",
        "ёб", "еб",
    ],
    "medium": [
        "бля", "блят",
        "сука", "сук", "суки",
        "мудак", "муда",
        "долбоёб", "долбоеб", "дебил",
        "жопа", "жоп",
        "говно", "говн",
        "залупа", "залуп",
    ],
    "light": [
        "блин",
        "чёрт", "черт",
    ]
}

# Сообщения для каждого уровня
MESSAGES = {
    "heavy": "❌ Серьёзное нарушение! Мат в чате запрещён.",
    "medium": "🚫 Среднее нарушение. Следи за языком!",
    "light": "⚠️ Лёгкое нарушение. Избегай грубых выражений!"
}


def normalize_text(text):
    """Нормализует текст для проверки на мат."""
    if not text:
        return ""

    # Замены символов на буквы
    replacements = {
        '@': 'а', '4': 'ч', '0': 'о', '1': 'и', '3': 'з',
        '$': 'с', '#': 'ж', '!': 'и', '*': 'х',
        '6': 'б', '8': 'б',
        'ё': 'е', 'ъ': '', 'ь': '',
    }

    text = text.lower()

    # Применяем замены
    for old, new in replacements.items():
        text = text.replace(old, new)

    # Убираем повторяющиеся буквы (бббляя → бля)
    text = re.sub(r'(.)\1+', r'\1', text)

    # Убираем пробелы и спецсимволы внутри слов
    text = re.sub(r'[^а-яa-z\s]', '', text)

    return text


def check_profanity(text):
    """
    Проверяет текст на наличие мата.
    Возвращает: (has_profanity, severity)
    severity: 'light', 'medium', 'heavy' или None
    """
    if not text or len(text.strip()) < 3:
        return False, None

    normalized = normalize_text(text)

    # Проверяем слова по уровням тяжести (от тяжёлого к лёгкому)
    for severity in ["heavy", "medium", "light"]:
        for word in PROFANITY_WORDS[severity]:
            if word in normalized:
                return True, severity

    return False, None


def get_penalty(severity):
    """Возвращает штраф в зависимости от тяжести нарушения."""
    if severity == "heavy":
        return {
            "rep_penalty": MUTE_SETTINGS["profanity_heavy_penalty"],
            "message": MESSAGES["heavy"]
        }
    elif severity == "medium":
        # Средний штраф — между лёгким и тяжёлым
        light = MUTE_SETTINGS["profanity_light_penalty"]
        heavy = MUTE_SETTINGS["profanity_heavy_penalty"]
        medium_penalty = (light + heavy) // 2  # -10
        return {
            "rep_penalty": medium_penalty,
            "message": MESSAGES["medium"]
        }
    else:  # light
        return {
            "rep_penalty": MUTE_SETTINGS["profanity_light_penalty"],
            "message": MESSAGES["light"]
        }


def is_profanity(text):
    """Упрощённая проверка — возвращает только True/False."""
    has, _ = check_profanity(text)
    return has