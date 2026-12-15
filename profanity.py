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
    Проверяет текст на сильные ругательства.
    Возвращает: (has_profanity, count)
    count — количество найденных запрещённых слов в сообщении.

    Разрешены: сука, жопа, тварь, говно, дебил и т.п. (считаются допустимыми).
    Запрещены ТОЛЬКО: блять, хуй, пизда, ебать и их производные.
    """
    if not text or len(text.strip()) < 3:
        return False, 0

    normalized = normalize_text(text)

    # ⬇️ ТОЛЬКО сильные ругательства и их производные
    forbidden_words = [
        # От "блять"
        "блять", "блядь", "бля", "блят",
        # От "хуй"
        "хуй", "хуя", "хуе", "хуи", "хуйня", "хуёв",
        # От "пизда"
        "пизда", "пиздец", "пизд", "пиздёж", "пиздеж",
        # От "ебать"
        "ебать", "ебал", "ебана", "ебан", "ебат", "ебёт", "ебет",
        "еблан", "ебуч", "ебанут",
        # От "ёб"
        "ёб", "еб", "ёба", "еба",
    ]

    # Считаем количество вхождений
    count = sum(normalized.count(w) for w in forbidden_words)

    if count > 0:
        return True, count

    return False, 0


def get_penalty():
    """Возвращает штраф за одно запрещённое слово."""
    return {
        "rep_penalty": MUTE_SETTINGS["profanity_heavy_penalty"],
        "message": "❌ Нарушение правил! Это слово запрещено в чате."
    }