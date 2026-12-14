import schedule
import time
import threading
import logging
from datetime import datetime
from database import get_all_active_votes, get_all_active_quizzes, parse_datetime
from handlers import finalize_promotion_vote, finalize_quiz

logger = logging.getLogger(__name__)


def check_expired_votes(api_send_func):
    try:
        votes = get_all_active_votes()
        now = datetime.now()
        for vote in votes:
            ends_at = parse_datetime(vote["ends_at"])
            if ends_at and ends_at <= now:
                logger.info(f"[SCHEDULER] Завершаю голосование #{vote['id']}")
                finalize_promotion_vote(vote["id"], api_send_func=api_send_func)
    except Exception as e:
        logger.error(f"[SCHEDULER] Ошибка голосований: {e}")


def check_expired_quizzes(api_send_func):
    """Завершает истёкшие викторины."""
    try:
        quizzes = get_all_active_quizzes()
        now = datetime.now()
        for quiz in quizzes:
            ends_at = parse_datetime(quiz["ends_at"])
            if ends_at and ends_at <= now:
                logger.info(f"[SCHEDULER] Завершаю викторину #{quiz['id']}")
                finalize_quiz(quiz["id"], api_send_func=api_send_func)
    except Exception as e:
        logger.error(f"[SCHEDULER] Ошибка викторин: {e}")


def start_scheduler(api_send_func):
    schedule.every(10).minutes.do(check_expired_votes, api_send_func)
    schedule.every(1).minutes.do(check_expired_quizzes, api_send_func)

    def run():
        while True:
            schedule.run_pending()
            time.sleep(30)

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    logger.info("[SCHEDULER] Запущен")