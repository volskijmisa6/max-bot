"""Ненавязчивые подсказки участникам — в основном про приглашение друзей.

1. Короткая строка под меню /старт (только тем, у кого ещё мало приглашений).
2. Редкое напоминание в чате раз в несколько часов (не ночью).
"""
import logging
import threading
import time
from datetime import datetime

from config import INVITE_HINTS, ECONOMY, PROMO, CHANNEL_PROMO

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

HOURLY_PROMO = f"""📢 **Подпишись на канал проекта!**

Новости, анонсы и подарки: жми «📢 Подписаться на канал» ниже.
🎁 **+{CHANNEL_PROMO.get('welcome_bonus', 2000)} монет сразу** за подписку и **+{CHANNEL_PROMO.get('daily_bonus', 1000)} каждый день** (бонус растёт со стажем) — подробнее в `/канал`.
🔑 Подписчикам — двойная награда за кодовые слова и еженедельный розыгрыш **{CHANNEL_PROMO.get('weekly_draw_prize', 5000)}** монет!

💬 **Официальный чат бота:** жми «💬 Официальный чат» ниже.

🤝 **Добавляй участников в чат!**
За каждого приглашённого — **+500 монет** и продвижение по карьерной лестнице.

🤖 А ещё в боте: казино, дуэли 1 на 1, прокачка питомцев, бусты, работа, квесты и кодовое слово. Жми `/старт`!"""


def hourly_promo_buttons():
    """Кнопки сообщения /инфо и регулярной рассылки — канал и официальный чат."""
    return [
        [{"type": "link", "text": "📢 Подписаться на канал", "url": CHANNEL_URL}],
        [{"type": "link", "text": "💬 Официальный чат", "url": OFFICIAL_CHAT_URL}],
    ]


# 📢 /инфо: ленивая рассылка. Без фонового таймера — при простое бот может уснуть
# (хостинг усыпляет его без входящих событий). При первом входящем событии после
# сна/интервала бот один раз отправляет /инфо в основной чат. Ночной паузы нет.
_PROMO_STARTED_AT = time.time()
_promo_lock = threading.Lock()
_promo_last_sent = {}


def maybe_send_promo(target_chat_id, api_send, interval_minutes=None, now=None):
    """Отправляет /инфо в target_chat_id, если прошло >= interval минут с прошлой отправки.
    Вызывается при обработке входящих обновлений (без фонового потока).
    Возвращает True, если сообщение отправлено."""
    if interval_minutes is None:
        interval_minutes = PROMO.get("interval_minutes", 15)
    interval_sec = interval_minutes * 60
    now = time.time() if now is None else now
    key = str(target_chat_id)
    with _promo_lock:
        last = _promo_last_sent.setdefault(key, _PROMO_STARTED_AT)
        if now - last < interval_sec:
            return False
        _promo_last_sent[key] = now
    try:
        api_send(target_chat_id, HOURLY_PROMO, buttons=hourly_promo_buttons())
        return True
    except Exception as e:
        logger.error(f"[PROMO] Ошибка: {e}")
        return False
