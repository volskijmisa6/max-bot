import threading
import time
from economy import pay_salaries

def start_scheduler(api_send):
    """Раз в сутки начисляет зарплаты."""
    def loop():
        while True:
            time.sleep(24 * 3600)
            paid = pay_salaries()
            if paid:
                lines = ["💼 **Зарплата начислена:**"]
                for uid, amount in paid[:10]:
                    lines.append(f"• {uid}: +{amount}")
                if len(paid) > 10:
                    lines.append(f"... и ещё {len(paid) - 10} человек")
                api_send("\n".join(lines))
    t = threading.Thread(target=loop, daemon=True)
    t.start()