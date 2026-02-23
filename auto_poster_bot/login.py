import asyncio
import sys
import os

# Создаем цикл событий для Windows
if sys.platform == 'win32':
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

# Импортируем pyrogram после настройки цикла событий
try:
    from pyrogram import Client
    from pyrogram.errors import SessionPasswordNeeded, FloodWait
except ImportError:
    print("❌ Библиотека pyrogram не установлена!")
    print("📦 Установите её командой: pip install pyrogram")
    sys.exit(1)

# Официальные ключи Telegram Desktop
API_ID = 2040
API_HASH = "b18441a1ff607e10a989891a5462e627"


async def main():
    # Удаляем старую сломанную сессию, если она есть
    session_file = "parser_session.session"
    if os.path.exists(session_file):
        os.remove(session_file)
        print("🗑 Старая сессия удалена.")

    phone = input("📱 Введите номер телефона (в формате +79...): ").strip()

    print("\n⏳ Создаем клиента, маскируемся под Telegram Desktop...")
    
    # Маскируемся под официальный клиент ПК
    client = Client(
        "parser_session",
        api_id=API_ID,
        api_hash=API_HASH,
        device_model="Desktop",
        system_version="Windows 10",
        app_version="4.14.15 x64",
        lang_code="ru"
    )

    try:
        await client.connect()
        
        print("📨 Отправляем запрос на получение кода...")
        # Принудительно запрашиваем код
        sent_code = await client.send_code(phone)
        
        print(f"✅ Telegram принял запрос! Код отправлен (Тип: {sent_code.type})")
        print("🔔 Проверьте приложение Telegram на телефоне или ПК!")
        
        code = input("🔑 Введите 5-значный код: ").strip()
        
        # Пытаемся войти
        try:
            await client.sign_in(phone, sent_code.phone_code_hash, code)
        except SessionPasswordNeeded:
            # Если стоит двухфакторная аутентификация (облачный пароль)
            password = input("🔒 Введите ваш облачный пароль (2FA): ").strip()
            await client.check_password(password)
            
        me = await client.get_me()
        print(f"\n🎉 УРА! Успешный вход в аккаунт: {me.first_name}")
        print(f"✅ Файл {session_file} создан! Теперь запускай main.py")
        
    except FloodWait as e:
        print(f"❌ ОШИБКА: Слишком много попыток. Telegram заблокировал вход на {e.value} секунд.")
        print(f"⏳ Подождите {e.value} секунд и попробуйте снова.")
    except Exception as e:
        print(f"❌ ОШИБКА TELEGRAM API: {e}")
        print("💡 Возможные решения:")
        print("   1. Включите VPN")
        print("   2. Проверьте интернет-соединение")
        print("   3. Убедитесь, что номер телефона введен правильно")
    finally:
        await client.disconnect()


if __name__ == "__main__":
    # Запускаем main
    loop = asyncio.get_event_loop()
    loop.run_until_complete(main())