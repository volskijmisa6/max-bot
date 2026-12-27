"""Ненавязчивые подсказки участникам — в основном про приглашение друзей.

1. Короткая строка под меню /старт (только тем, у кого ещё мало приглашений).
2. Редкое напоминание в чате раз в несколько часов (не ночью).
"""
import logging
import threading
import time
from datetime import datetime

from config import INVITE_HINTS, ECONOMY

logger = logging.getLogger(__name__)

INVITE_COINS = ECONOMY["invite_coins"]

CHAT_HINTS = [
    f"💡 За каждого друга, приглашённого в чат, — **+{INVITE_COINS} монет** и рост ранга. Зовите друзей!",
    "📈 Подсказка: приглашения повышают ранг — открываются новые профессии, бонусы и множители дохода.",
    f"🤝 Пригласили 5 друзей — и вы уже «Специалист». А за каждого друга — **+{INVITE_COINS} монет**!",
    f"🎁 Знаете ли вы: за приглашённого друга бот начисляет **+{INVITE_COINS} монет** автоматически.",
]


def invite_hint_for(user):
    """Короткая подсказка под меню /старт. None — если подсказывать нечего."""
    inv = (user or {}).get("invites_total") or 0
    if inv == 0:
        return f"💡 Пригласи друзей в чат — за каждого **+{INVITE_COINS} монет** и рост ранга!"
    if inv < 3:
        return f"💡 Ещё немного приглашений — и новый ранг! За каждого друга **+{INVITE_COINS} монет**."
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


CHANNEL_URL = "https://max.ru/channel_novogod32"

HOURLY_PROMO = """🤖 **Что умеет бот**

💰 Экономика: монеты за сообщения, работу и квесты
🎰 Казино: рулетка, кости, слоты
⚔️ Дуэли 1 на 1 на монеты — `/дуэль <ставка>`
🐾 Питомцы, 📦 сундуки, ⚡ бусты, 🎟️ лотерея
🏅 Ранги и «Мой ранг» — прогресс по карьерной лестнице

🤝 **Добавляй участников в чат!** За каждого приглашённого — **+500 монет** и рост ранга.

📢 **Подпишись на канал** — **1000 монет** за первую подписку и **500 монет каждый день** автоматически!
После подписки нажми «✅ Я подписался»."""


def hourly_promo_buttons():
    """Кнопки для ежечасного сообщения и команды /инфо."""
    return [
        [{"type": "link", "text": "📢 Подписаться на канал", "url": CHANNEL_URL}],
        [{"type": "callback", "text": "✅ Я подписался", "payload": "channel_bonus"}],
    ]


def start_hourly_promo(chat_id, api_send, interval_seconds=3600):
    """Фоновый поток: раз в час шлёт в чат сообщение о возможностях бота, приглашениях и канале."""
    def run():
        while True:
            time.sleep(interval_seconds)
            try:
                api_send(chat_id, HOURLY_PROMO, buttons=hourly_promo_buttons())
            except Exception as e:
                logger.error(f"[HOURLY] Ошибка: {e}")

    threading.Thread(target=run, daemon=True, name="hourly-promo").start()
    logger.info(f"[HOURLY] Часовое сообщение запущено (интервал {interval_seconds} с)")
