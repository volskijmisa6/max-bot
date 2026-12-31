"""Ненавязчивые подсказки участникам — в основном про приглашение друзей.

1. Короткая строка под меню /старт (только тем, у кого ещё мало приглашений).
2. Редкое напоминание в чате раз в несколько часов (не ночью).
"""
import logging
import threading
import time
from datetime import datetime

from config import INVITE_HINTS, ECONOMY, PROMO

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
OFFICIAL_CHAT_URL = "https://max.ru/join/TvtjntiEstZGYU6GVqBubmH-OxsCFgp6LpN8k7wyeY4"

HOURLY_PROMO = """📢 **Подпишись на канал проекта!**

Новости, анонсы и подарки: жми «📢 Подписаться на канал» ниже.
🎁 **1000 монет каждый день** автоматически за подписку — подробнее в `/канал`.

💬 **Официальный чат бота:** жми «💬 Официальный чат» ниже.

🤝 **Добавляй участников в чат!**
За каждого приглашённого — **+500 монет** и продвижение по карьерной лестнице.

🤖 А ещё в боте: казино, дуэли 1 на 1, питомцы, сундуки, бусты, лотерея, работа и квесты. Жми `/старт`!"""


def hourly_promo_buttons():
    """Кнопки сообщения /инфо и регулярной рассылки — канал и официальный чат."""
    return [
        [{"type": "link", "text": "📢 Подписаться на канал", "url": CHANNEL_URL}],
        [{"type": "link", "text": "💬 Официальный чат", "url": OFFICIAL_CHAT_URL}],
    ]


def start_hourly_promo(chat_id, api_send, interval_hours=None, interval_minutes=None):
    """Фоновый поток: реклама канала и приглашений раз в N минут, не ночью.
    Тот же текст по-прежнему можно вызвать вручную командой /инфо."""
    if interval_minutes is not None:
        interval_sec = interval_minutes * 60
    elif interval_hours is not None:
        interval_sec = interval_hours * 3600
    elif PROMO.get("interval_minutes"):
        interval_sec = PROMO["interval_minutes"] * 60
    else:
        interval_sec = PROMO.get("interval_hours", 12) * 3600

    def run():
        while True:
            time.sleep(interval_sec)
            try:
                hour = datetime.now().hour
                if hour >= PROMO.get("night_start", 0) or hour < PROMO.get("night_end", 7):
                    continue
                api_send(chat_id, HOURLY_PROMO, buttons=hourly_promo_buttons())
            except Exception as e:
                logger.error(f"[PROMO] Ошибка: {e}")

    threading.Thread(target=run, daemon=True, name="promo-loop").start()
    logger.info(f"[PROMO] Рассылка о канале: каждые {interval_sec // 60} мин, с паузой ночью")
