import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

TOKEN = "f9LHodD0cOJPum6edP_yWiIaDl-v7m0Cw63LVhHLARoUP78js5W0mZiI8-30qwEsAcWBIvwNgB1U-fi5dBc8"
RENDER_URL = "https://max-bot-ml6h.onrender.com/webhook"
API_URL = "https://platform-api2.max.ru/subscriptions"

print(f"🌐 Отправляем запрос на: {API_URL}")
print(f"🔗 С вебхуком: {RENDER_URL}")
print("-" * 50)

headers = {
    "Authorization": TOKEN,
    "Content-Type": "application/json"
}

# ⬇️ ДОБАВЛЕНЫ ВСЕ НУЖНЫЕ ТИПЫ СОБЫТИЙ
payload = {
    "url": RENDER_URL,
    "update_types": [
        "message_created",
        "message_callback",
        "bot_started",
        "user_added",  # ⬅️ ДОБАВЛЕНО: для отслеживания приглашений
        "user_removed",  # ⬅️ ДОБАВЛЕНО: если кого-то кикнули
        "bot_added",  # ⬅️ ДОБАВЛЕНО: если бота добавили в новый чат
        "bot_started"
    ]
}

try:
    response = requests.post(API_URL, json=payload, headers=headers, timeout=10, verify=False)
    print(f"✅ Статус: {response.status_code}")
    print(f"📩 Ответ: {response.text}")

    if response.status_code == 200:
        data = response.json()
        if data.get("success"):
            print("\n🎉 УСПЕХ! Бот теперь подписан на ВСЕ события, включая приглашения!")
        else:
            print(f"\n⚠️ Ошибка: {data.get('message')}")
    else:
        print("\n⚠️ Ошибка сервера.")
except Exception as e:
    print(f"\n❌ Ошибка: {e}")