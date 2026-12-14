from database import get_user, record_message, check_daily_xp_cap, check_cooldown
from config import ANTIFARM
from datetime import datetime


class AntiFarm:
    def get_message_xp(self, chat_id, user_id, text):
        """Вычисляет XP за сообщение с учётом кулдауна и дневного лимита."""
        # Проверяем кулдаун
        ok, left = check_cooldown(chat_id, user_id)
        if not ok:
            # Всё равно записываем сообщение (для счётчиков), но XP не даём
            hour = datetime.now().hour
            is_night = 2 <= hour <= 4
            record_message(chat_id, user_id, is_night)
            return 0, f"cooldown_{left}"

        # Записываем сообщение
        hour = datetime.now().hour
        is_night = 2 <= hour <= 4
        record_message(chat_id, user_id, is_night)

        # Базовый XP
        base_xp = 1

        # Проверяем дневной лимит
        actual_xp = check_daily_xp_cap(chat_id, user_id, base_xp)

        if actual_xp <= 0:
            return 0, "daily_cap"

        return actual_xp, "ok"