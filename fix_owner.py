import psycopg2

# Твоя строка подключения
DATABASE_URL = "postgresql://neondb_owner:npg_cGVBZA9Qb3xk@ep-bold-thunder-bfl53yah-pooler.c-5.us-west-2.aws.neon.tech/neondb?sslmode=require&channel_binding=require"
CHAT_ID = "-81561236299954"

# Твой ID (Михаил Вольский)
YOUR_USER_ID = "68361211"

print("🔧 Сброс и установка владельца бота...")

conn = psycopg2.connect(DATABASE_URL)
cur = conn.cursor()

try:
    # 1. Удаляем всех текущих владельцев этого чата
    cur.execute("DELETE FROM bot_owners WHERE chat_id = %s", (CHAT_ID,))
    deleted_count = cur.rowcount
    print(f"🗑️ Удалено старых записей владельцев: {deleted_count}")

    # 2. Добавляем тебя как единственного владельца
    cur.execute("""
        INSERT INTO bot_owners (chat_id, owner_id)
        VALUES (%s, %s)
        ON CONFLICT (chat_id) DO UPDATE SET owner_id = %s
    """, (CHAT_ID, YOUR_USER_ID, YOUR_USER_ID))

    conn.commit()
    print(f"✅ Успешно! Теперь единственный владелец бота — пользователь с ID: {YOUR_USER_ID} (Михаил Вольский)")

    # 3. Проверка
    cur.execute("SELECT owner_id FROM bot_owners WHERE chat_id = %s", (CHAT_ID,))
    current_owner = cur.fetchone()
    if current_owner and current_owner['owner_id'] == YOUR_USER_ID:
        print("🔍 Проверка пройдена: владелец установлен корректно.")
    else:
        print("⚠️ Что-то пошло не так при проверке.")

except Exception as e:
    conn.rollback()
    print(f"❌ Ошибка: {e}")
finally:
    cur.close()
    conn.close()