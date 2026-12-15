import re
from config import MUTE_SETTINGS


def normalize_text(text):
    """Нормализует текст для обхода хитрых замен."""
    if not text:
        return ""

    replacements = {
        '@': 'а', '4': 'ч', '0': 'о', '1': 'и', '3': 'з',
        '$': 'с', '#': 'ж', '!': 'и', '*': 'х',
        '6': 'б', '8': 'б', 'ё': 'е'
    }

    text = text.lower()
    for old, new in replacements.items():
        text = text.replace(old, new)

    # Убираем повторяющиеся буквы (бббляя -> бля)
    text = re.sub(r'(.)\1+', r'\1', text)
    return text


def check_profanity(text):
    """
    Проверяет текст на мат.
    Возвращает: (has_profanity, severity, count)
    count — количество найденных матных слов в сообщении.
    """
    if not text or len(text.strip()) < 3:
        return False, None, 0

    normalized = normalize_text(text)

    # Используем более специфичные слова, чтобы избежать ложных срабатываний (хулиган, небывалый и т.д.)
    heavy_words = [
        "блять", "блядь", "пиздец", "пизда", "ебать", "ебал", "ебан",
        "хуй", "хуя", "хуе", "сука", "мудак", "долбоеб", "долбоёб"
    ]

    medium_words = [
        "бля", "пизд", "ебат", "ебал", "хуи", "хуя", "хуе",
        "дебил", "говно", "жопа"
    ]

    light_words = [
        "блин", "черт"
    ]

    # Считаем количество вхождений, начиная с самых тяжелых
    heavy_count = sum(normalized.count(w) for w in heavy_words)
    if heavy_count > 0:
        return True, "heavy", heavy_count

    medium_count = sum(normalized.count(w) for w in medium_words)
    if medium_count > 0:
        return True, "medium", medium_count

    light_count = sum(normalized.count(w) for w in light_words)
    if light_count > 0:
        return True, "light", light_count

    return False, None, 0


def get_penalty(severity):
    """Возвращает базовый штраф за один мат."""
    if severity == "heavy":
        return {
            "rep_penalty": MUTE_SETTINGS["profanity_heavy_penalty"],
            "message": "❌ Серьёзное нарушение! Мат в чате запрещён."
        }
    elif severity == "medium":
        light = MUTE_SETTINGS["profanity_light_penalty"]
        heavy = MUTE_SETTINGS["profanity_heavy_penalty"]
        return {
            "rep_penalty": (light + heavy) // 2,  # -10
            "message": "🚫 Среднее нарушение. Следи за языком!"
        }
    else:
        return {
            "rep_penalty": MUTE_SETTINGS["profanity_light_penalty"],
            "message": "⚠️ Лёгкое нарушение. Избегай грубых выражений!"
        }