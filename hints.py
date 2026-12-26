"""Ненавязчивые подсказки участникам — в основном про приглашение друзей.

1. Короткая строка под меню /старт (только тем, у кого ещё мало приглашений).
2. Редкое напоминание в чате раз в несколько часов (не ночью).
"""
import logging
import threading
import time
from datetime import datetime

from config import INVITE_HINTS

logger = logging.getLogger(__name__)

CHAT_HINTS = [
    "💡 За каждого друга, приглашённого в чат, — **+100 монет** и рост ранга. Зовите друзей!",
    "📈 Подсказка: приглашения повышают ранг — открываются новые профессии, бонусы и множители дохода.",
    "🤝 Пригласили 5 друзей — и вы уже «Специалист». А за каждого друга — **+100 монет**!",
    "🎁 Знаете ли вы: за приглашённого друга бот начисляет **+100 монет** автоматически.",
]


def invite_hint_for(user):
    """Короткая подсказка под меню /старт. None — если подсказывать нечего."""
    inv = (user or {}).get("invites_total") or 0
    if inv == 0:
        return "💡 Пригласи друзей в чат — за каждого **+100 монет** и рост ранга!"
    if inv < 3:
        return "💡 Ещё немного приглашений — и новый ранг! За каждого друга **+100 монет**."
    return None


def start_hint_loop(chat_id, api_send, interval_hours=None):
    """Фоновый поток: раз в N часов (не ночью) — одна короткая подсказка в чат."""
    if interval_hours is None:
        interval_hours = INVITE_HINTS.get("interval_hours", 4)

    def run():
        idx = 0
        while True:
            time.sleep(interval_hours * 3600)
            try:
                hour = datetime.now().hour
                if INVITE_HINTS.get("night_start", 0) <= hour < INVITE_HINTS.get("night_end", 8):
                    continue
                api_send(chat_id, CHAT_HINTS[idx % len(CHAT_HINTS)])
                idx += 1
            except Exception as e:
                logger.error(f"[HINTS] Ошибка напоминания: {e}")

    threading.Thread(target=run, daemon=True, name="invite-hints").start()
    logger.info(f"[HINTS] Напоминания про приглашения: каждые {interval_hours} ч")
