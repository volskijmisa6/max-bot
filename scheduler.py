import schedule
import time
import threading
import logging
from datetime import datetime
from database import get_all_active_votes, parse_datetime
from handlers import finalize_promotion_vote

logger = logging.getLogger(__name__)


def check_expired_votes(api_send_func):
    """Проверяет и завершает истёкшие голосования."""
    try:
        votes = get_all_active_votes()
        now = datetime.now()

        for vote in votes:
            ends_at = parse_datetime(vote["ends_at"])
            if ends_at and ends_at <= now:
                logger.info(f"[SCHEDULER] Завершаю голосование #{vote['id']} (истекло)")
                finalize_promotion_vote(vote["id"], api_send_func=api_send_func, chat_id=None)
    except Exception as e:
        logger.error(f"[SCHEDULER] Ошибка при проверке голосований: {e}")


def start_scheduler(api_send_func):
    """Запускает планировщик фоновых задач."""
    schedule.every(10).minutes.do(check_expired_votes, api_send_func)

    def run_scheduler():
        while True:
            schedule.run_pending()
            time.sleep(30)

    thread = threading.Thread(target=run_scheduler, daemon=True)
    thread.start()
    logger.info("[SCHEDULER] Планировщик запущен (проверка голосований каждые 10 минут)")