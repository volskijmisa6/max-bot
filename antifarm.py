from database import get_conn, parse_datetime
from config import ANTIFARM
from datetime import datetime, timedelta


class AntiFarm:
    def __init__(self):
        pass

    def check_daily_cap(self, user_id, xp=0, coins=0):
        """Проверяет дневной лимит. Возвращает (ok, actual_xp, actual_coins)."""
        today = datetime.now().date().isoformat()
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT xp_earned, coins_earned FROM daily_limits WHERE user_id=%s AND date=%s",
                    (str(user_id), today)
                )
                row = cur.fetchone()
                if not row:
                    cur.execute("INSERT INTO daily_limits (user_id, date) VALUES (%s, %s)", (str(user_id), today))
                    return True, xp, coins
                used_xp, used_coins = row["xp_earned"], row["coins_earned"]
                allowed_xp = max(0, ANTIFARM["daily_xp_cap"] - used_xp)
                allowed_coins = max(0, ANTIFARM["daily_coins_cap"] - used_coins)
                actual_xp = min(xp, allowed_xp)
                actual_coins = min(coins, allowed_coins)
                if actual_xp > 0 or actual_coins > 0:
                    cur.execute("""
                        UPDATE daily_limits 
                        SET xp_earned = xp_earned + %s, coins_earned = coins_earned + %s
                        WHERE user_id=%s AND date=%s
                    """, (actual_xp, actual_coins, str(user_id), today))
                return (actual_xp > 0 or actual_coins > 0), actual_xp, actual_coins

    def check_cooldown(self, user_id, action):
        """Проверяет кулдаун. Возвращает (ok, seconds_left)."""
        cd = ANTIFARM.get(f"{action}_cd", 0)
        if cd == 0:
            return True, 0
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT created_at FROM antifarm_log 
                    WHERE user_id=%s AND action=%s 
                    ORDER BY created_at DESC LIMIT 1
                """, (str(user_id), action))
                row = cur.fetchone()
                if not row:
                    return True, 0
                last = parse_datetime(row["created_at"])
                elapsed = (datetime.now() - last).total_seconds()
                if elapsed < cd:
                    return False, int(cd - elapsed)
                return True, 0

    def log_action(self, user_id, action):
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO antifarm_log (user_id, action) VALUES (%s, %s)",
                            (str(user_id), action))

    def get_message_xp(self, user_id, text):
        """Вычисляет XP за сообщение с учётом затухания и детекторов."""
        # Проверка на спам
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT text FROM messages 
                    WHERE user_id=%s AND created_at > NOW() - INTERVAL '1 hour'
                    ORDER BY created_at DESC LIMIT 10
                """, (str(user_id),))
                recent = cur.fetchall()
                same_count = sum(1 for r in recent if r["text"] == text)
                if same_count >= ANTIFARM["max_same_messages"]:
                    return 0, "spam_detected"

        # Кулдаун
        ok, left = self.check_cooldown(user_id, "message_xp")
        if not ok:
            return 0, f"cooldown_{left}"

        # Затухание
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT COUNT(*) AS count FROM messages 
                    WHERE user_id=%s AND created_at > NOW() - INTERVAL '10 minutes'
                """, (str(user_id),))
                recent_count = cur.fetchone()["count"]

        base_xp = 1
        decay = ANTIFARM["message_decay"] ** (recent_count // 10)
        xp = max(base_xp * ANTIFARM["min_message_xp"], base_xp * decay)
        xp = int(xp)

        # Дневной лимит
        ok, actual_xp, _ = self.check_daily_cap(user_id, xp=xp)
        if not ok:
            return 0, "daily_cap"

        self.log_action(user_id, "message_xp")
        return actual_xp, "ok"

    def check_invite_suspicious(self, inviter_id, invitee_id):
        """Проверяет, не подозрительное ли приглашение (только альт-детектор)."""
        # Проверка на альта (общий fingerprint)
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT f1.fingerprint FROM device_fingerprints f1
                    JOIN device_fingerprints f2 ON f1.fingerprint = f2.fingerprint
                    WHERE f1.user_id=%s AND f2.user_id=%s
                """, (str(inviter_id), str(invitee_id)))
                fps = cur.fetchall()
                if fps:
                    return False, "alt_detected"
        return True, "ok"

    def record_fingerprint(self, user_id, fingerprint):
        """Записывает отпечаток устройства/IP."""
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO device_fingerprints (user_id, fingerprint) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                    (str(user_id), fingerprint))

    def check_mutual_likes(self, user1, user2):
        """Защита от взаимной накрутки репутации."""
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT COUNT(*) AS count FROM rep_log 
                    WHERE (user_id=%s AND reason LIKE %s)
                       OR (user_id=%s AND reason LIKE %s)
                    AND created_at > NOW() - INTERVAL '7 days'
                """, (str(user1), f"from_{user2}%", str(user2), f"from_{user1}%"))
                count = cur.fetchone()["count"]
                return count < ANTIFARM["alt_detection"]["mutual_like_threshold"]