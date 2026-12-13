import re
from config import PROFANITY_SETTINGS

# Базовый список запрещённых слов (можно расширять)
# Используем транслитерацию и замены для обхода простых фильтров
PROFANITY_WORDS = [
    "блять", "бля", "блят", "блядь", "бляд",
    "пизд", "пиздец", "пизда", "пиздёж",
    "хуй", "хуя", "хуе", "хуёв", "хуйня",
    "еба", "ебан", "ебать", "ебёт", "ебал",
    "сука", "сук", "суки",
    "долбоёб", "долбоеб", "дебил",
    "мудак", "муда",
    "жопа", "жоп",
    "говн", "говно",
    "залуп", "залупа",
]


# Паттерны для обхода замен (например, "бл@ть", "п!зд@")
def normalize_text(text):
    """Заменяет типичные замены букв на оригиналы."""
    replacements = {
        '@': 'а', '4': 'ч', '0': 'о', '1': 'и', '3': 'з',
        '$': 'с', '#': 'ж', '!': 'и', '*': 'х',
        'ё': 'е', 'ъ': '', 'ь': '',
    }
    text = text.lower()
    for old, new in replacements.items():
        text = text.replace(old, new)
    # Убираем повторяющиеся буквы (например, "бблляя" -> "бля")
    text = re.sub(r'(.)\1+', r'\1', text)
    return text


def check_profanity(text):
    """
    Проверяет текст на наличие мата.
    Возвращает: (has_profanity, severity)
    severity: 'light' (лёгкий), 'medium' (средний), 'heavy' (тяжёлый)
    """
    if not text or len(text.strip()) < 3:
        return False, None

    normalized = normalize_text(text)

    # Проверяем на тяжёлый мат (полные слова)
    heavy_patterns = ["блять", "блядь", "пиздец", "ебать", "хуй"]
    for pattern in heavy_patterns:
        if pattern in normalized:
            return True, 'heavy'

    # Проверяем на средний мат (корни слов)
    medium_patterns = ["бля", "пизд", "еба", "хуя", "сука", "мудак", "долбо"]
    for pattern in medium_patterns:
        if pattern in normalized:
            return True, 'medium'

    # Проверяем на лёгкий мат (отдельные слова)
    light_patterns = ["жопа", "говн", "дебил", "залуп"]
    for pattern in light_patterns:
        if pattern in normalized:
            return True, 'light'

    return False, None


def get_penalty(severity):
    """Возвращает штраф в зависимости от тяжести мата."""
    return PROFANITY_SETTINGS.get(severity, PROFANITY_SETTINGS['light'])