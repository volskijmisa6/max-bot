from database import get_conn
from config import ANTIFARM
from datetime import datetime, timedelta


class AntiFarm:
    def __init__(self):
        pass

    def check_daily_cap(self, user_id, xp=0, coins=0):
        """Проверяет дневной лимит. Возвращает (ok, actual_xp, actual_coins)."""
        today = datetime.now().date().isoformat()
        with get_conn() as conn:
            row = conn.execute(
                "SELECT xp_earned, coins_earned FROM daily_limits WHERE user_id=? AND date=?",
                (user_id, today)
            ).fetchone()

            if not row:
                conn.execute("INSERT INTO daily_limits (user_id, date) VALUES (?, ?)", (user_id, today))
                return True, xp, coins

            used_xp, used_coins = row["xp_earned"], row["coins_earned"]
            allowed_xp = max(0, ANTIFARM["daily_xp_cap"] - used_xp)
            allowed_coins = max(0, ANTIFARM["daily_coins_cap"] - used_coins)

            actual_xp = min(xp, allowed_xp)
            actual_coins = min(coins, allowed_coins)

            if actual_xp > 0 or actual_coins > 0:
                conn.execute("""
                    UPDATE daily_limits 
                    SET xp_earned = xp_earned + ?, coins_earned = coins_earned + ?
                    WHERE user_id=? AND date=?
                """, (actual_xp, actual_coins, user_id, today))

            return (actual_xp > 0 or actual_coins > 0), actual_xp, actual_coins

    def check_cooldown(self, user_id, action):
        """Проверяет кулдаун. Возвращает (ok, seconds_left)."""
        cd = ANTIFARM.get(f"{action}_cd", 0)
        if cd == 0:
            return True, 0
        with get_conn() as conn:
            row = conn.execute("""
                SELECT created_at FROM antifarm_log 
                WHERE user_id=? AND action=? 
                ORDER BY created_at DESC LIMIT 1
            """, (user_id, action)).fetchone()
            if not row:
                return True, 0
            last = datetime.fromisoformat(row["created_at"])
            elapsed = (datetime.now() - last).total_seconds()
            if elapsed < cd:
                return False, int(cd - elapsed)
            return True, 0

    def log_action(self, user_id, action):
        with get_conn() as conn:
            conn.execute("INSERT INTO antifarm_log (user_id, action) VALUES (?, ?)",
                         (user_id, action))

    def get_message_xp(self, user_id, text):
        """Вычисляет XP за сообщение с учётом затухания и детекторов."""
        # Проверка на спам
        with get_conn() as conn:
            recent = conn.execute("""
                SELECT text FROM messages 
                WHERE user_id=? AND created_at > datetime('now', '-1 hour')
                ORDER BY created_at DESC LIMIT 10
            """, (user_id,)).fetchall()
            same_count = sum(1 for r in recent if r["text"] == text)
            if same_count >= ANTIFARM["max_same_messages"]:
                return 0, "spam_detected"

        # Кулдаун
        ok, left = self.check_cooldown(user_id, "message_xp")
        if not ok:
            return 0, f"cooldown_{left}"

        # Затухание
        with get_conn() as conn:
            recent_count = conn.execute("""
                SELECT COUNT(*) FROM messages 
                WHERE user_id=? AND created_at > datetime('now', '-10 minutes')
            """, (user_id,)).fetchone()[0]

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
            fps = conn.execute("""
                SELECT f1.fingerprint FROM device_fingerprints f1
                JOIN device_fingerprints f2 ON f1.fingerprint = f2.fingerprint
                WHERE f1.user_id=? AND f2.user_id=?
            """, (inviter_id, invitee_id)).fetchall()
            if fps:
                return False, "alt_detected"

        return True, "ok"

    def record_fingerprint(self, user_id, fingerprint):
        """Записывает отпечаток устройства/IP."""
        with get_conn() as conn:
            conn.execute("INSERT OR IGNORE INTO device_fingerprints VALUES (?, ?)",
                         (user_id, fingerprint))

    def check_mutual_likes(self, user1, user2):
        """Защита от взаимной накрутки репутации."""
        with get_conn() as conn:
            count = conn.execute("""
                SELECT COUNT(*) FROM rep_log 
                WHERE (user_id=? AND reason LIKE ?)
                   OR (user_id=? AND reason LIKE ?)
                AND created_at > datetime('now', '-7 days')
            """, (user1, f"from_{user2}%", user2, f"from_{user1}%")).fetchone()[0]
            return count < ANTIFARM["alt_detection"]["mutual_like_threshold"]