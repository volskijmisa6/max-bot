from database import get_conn, parse_datetime
from config import ANTIFARM
from datetime import datetime


class AntiFarm:
    def check_daily_cap(self, chat_id, user_id, xp=0, coins=0):
        today = datetime.now().date().isoformat()
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT xp_earned, coins_earned FROM daily_limits WHERE chat_id=%s AND user_id=%s AND date=%s",
                    (str(chat_id), str(user_id), today))
                row = cur.fetchone()
                if not row:
                    cur.execute("INSERT INTO daily_limits (chat_id, user_id, date) VALUES (%s, %s, %s)",
                                (str(chat_id), str(user_id), today))
                    return True, xp, coins
                used_xp, used_coins = row["xp_earned"], row["coins_earned"]
                allowed_xp = max(0, ANTIFARM["daily_xp_cap"] - used_xp)
                allowed_coins = max(0, ANTIFARM["daily_coins_cap"] - used_coins)
                actual_xp = min(xp, allowed_xp)
                actual_coins = min(coins, allowed_coins)
                if actual_xp > 0 or actual_coins > 0:
                    cur.execute("""
                        UPDATE daily_limits SET xp_earned = xp_earned + %s, coins_earned = coins_earned + %s
                        WHERE chat_id=%s AND user_id=%s AND date=%s
                    """, (actual_xp, actual_coins, str(chat_id), str(user_id), today))
                return (actual_xp > 0 or actual_coins > 0), actual_xp, actual_coins

    def check_cooldown(self, chat_id, user_id, action):
        cd = ANTIFARM.get(f"{action}_cd", 0)
        if cd == 0:
            return True, 0
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT created_at FROM antifarm_log 
                    WHERE chat_id=%s AND user_id=%s AND action=%s 
                    ORDER BY created_at DESC LIMIT 1
                """, (str(chat_id), str(user_id), action))
                row = cur.fetchone()
                if not row:
                    return True, 0
                last = parse_datetime(row["created_at"])
                elapsed = (datetime.now() - last).total_seconds()
                if elapsed < cd:
                    return False, int(cd - elapsed)
                return True, 0

    def log_action(self, chat_id, user_id, action):
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO antifarm_log (chat_id, user_id, action) VALUES (%s, %s, %s)",
                            (str(chat_id), str(user_id), action))

    def get_message_xp(self, chat_id, user_id, text):
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT text FROM messages 
                    WHERE chat_id=%s AND user_id=%s AND created_at > NOW() - INTERVAL '1 hour'
                    ORDER BY created_at DESC LIMIT 10
                """, (str(chat_id), str(user_id)))
                recent = cur.fetchall()
                same_count = sum(1 for r in recent if r["text"] == text)
                if same_count >= ANTIFARM["max_same_messages"]:
                    return 0, "spam_detected"

        ok, left = self.check_cooldown(chat_id, user_id, "message_xp")
        if not ok:
            return 0, f"cooldown_{left}"

        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT COUNT(*) AS count FROM messages 
                    WHERE chat_id=%s AND user_id=%s AND created_at > NOW() - INTERVAL '10 minutes'
                """, (str(chat_id), str(user_id)))
                recent_count = cur.fetchone()["count"]

        base_xp = 1
        decay = ANTIFARM["message_decay"] ** (recent_count // 10)
        xp = max(base_xp * ANTIFARM["min_message_xp"], base_xp * decay)
        xp = int(xp)

        ok, actual_xp, _ = self.check_daily_cap(chat_id, user_id, xp=xp)
        if not ok:
            return 0, "daily_cap"

        self.log_action(chat_id, user_id, "message_xp")
        return actual_xp, "ok"

    def record_fingerprint(self, chat_id, user_id, fingerprint):
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO device_fingerprints (chat_id, user_id, fingerprint) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
                    (str(chat_id), str(user_id), fingerprint))