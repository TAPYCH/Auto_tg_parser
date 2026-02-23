import asyncio
import sys
import os

# --- ФИКС ДЛЯ WINDOWS И PYTHON 3.10+ (ДОЛЖЕН БЫТЬ В САМОМ НАЧАЛЕ) ---
# Это создает цикл событий до того, как Pyrogram успеет пожаловаться
if sys.platform == 'win32':
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

try:
    loop = asyncio.get_event_loop()
except RuntimeError:
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
# --------------------------------------------------------------------

import logging
from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage

import config
from database import init_db
from parser_app import userbot
from bot_handlers import router
from scheduler import preparation_worker, publisher_worker

# Настройка логов
logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
# Отключаем лишний шум от библиотек
logging.getLogger("aiogram").setLevel(logging.WARNING)
logging.getLogger("pyrogram").setLevel(logging.WARNING)

async def main():
    print("🚀 Инициализация базы данных...")
    await init_db()

    print("🤖 Запуск бота Aiogram...")
    bot = Bot(token=config.BOT_TOKEN)
    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(router)

    print("🕵️ Запуск Userbot (Pyrogram)...")
    await userbot.start()

    print("🔄 Прогрев кэша каналов (занимает пару секунд)...")
    try:
        # Пробегаемся по диалогам, чтобы Pyrogram запомнил ID каналов
        async for _ in userbot.get_dialogs(limit=50):
            pass
    except Exception as e:
        print(f"⚠️ Ошибка при прогреве (не критично): {e}")

    print("⚙️ Запуск фоновых воркеров (ИИ и Публикатор)...")
    asyncio.create_task(preparation_worker(bot, userbot))
    asyncio.create_task(publisher_worker(bot, userbot))

    print("✅ Система полностью запущена и готова к работе!")
    
    try:
        # Удаляем вебхуки, если они были (чтобы не конфликтовать с поллингом)
        await bot.delete_webhook(drop_pending_updates=True)
        await dp.start_polling(bot)
    except Exception as e:
        print(f"❌ Критическая ошибка: {e}")
    finally:
        print("🛑 Остановка бота...")
        await userbot.stop()

if __name__ == "__main__":
    try:
        loop.run_until_complete(main())
    except KeyboardInterrupt:
        print("👋 Бот остановлен вручную.")
    except Exception as e:
        print(f"💀 Ошибка запуска: {e}")