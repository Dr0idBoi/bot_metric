"""
Telegram Bot для мониторинга проектных групп.

Точка входа приложения.
"""

import asyncio
import logging
import sys

from dotenv import load_dotenv

# Загружаем .env до импорта config
load_dotenv()

from src.bot.bot import create_bot, create_dispatcher
from src.config import get_settings
from src.db.base import close_db, init_db
from src.scheduler.scheduler import create_scheduler, setup_jobs

# Настройка логирования
logging.basicConfig(
    level=logging.DEBUG,  # Устанавливаем уровень DEBUG для более подробного логирования
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[
        logging.StreamHandler(sys.stdout),
        # Добавляем файловый обработчик для сохранения логов в файл
        logging.FileHandler("bot.log", encoding="utf-8"),
    ],
)

# Настраиваем логирование для разных модулей
logging.getLogger("src").setLevel(logging.DEBUG)  # Наш код с подробным логированием
logging.getLogger("src.services").setLevel(logging.DEBUG)
logging.getLogger("src.db").setLevel(logging.DEBUG)
logging.getLogger("src.bot").setLevel(logging.DEBUG)
logging.getLogger("src.scheduler").setLevel(logging.DEBUG)

# Уменьшаем уровень логирования для библиотек
logging.getLogger("aiogram").setLevel(logging.WARNING)
logging.getLogger("apscheduler").setLevel(logging.WARNING)
logging.getLogger("sqlalchemy").setLevel(logging.WARNING)

logger = logging.getLogger(__name__)


async def main() -> None:
    """Главная функция запуска бота."""
    logger.info("🚀 Запуск бота мониторинга проектов...")

    settings = get_settings()
    logger.info(f"📌 OWNER_TG_ID: {settings.owner_tg_id}")
    logger.info(f"🌍 Timezone: {settings.timezone}")
    logger.info(f"🤖 OpenAI: {'включён' if settings.is_openai_enabled else 'отключён'}")

    # Инициализация БД
    logger.info("📦 Инициализация базы данных...")
    await init_db()

    # Создание бота и диспетчера
    bot = create_bot()
    dp = create_dispatcher()

    # Создание и запуск планировщика
    scheduler = create_scheduler()
    setup_jobs(scheduler, bot)
    scheduler.start()
    logger.info("⏰ Планировщик задач запущен")

    # Отправляем уведомление владельцу о старте
    try:
        await bot.send_message(
            chat_id=settings.owner_tg_id,
            text="✅ Бот мониторинга запущен и готов к работе!",
        )
    except Exception as e:
        logger.warning(f"Не удалось отправить уведомление владельцу: {e}")

    try:
        # Запуск polling
        logger.info("📡 Запуск polling...")
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        # Cleanup
        logger.info("🛑 Остановка бота...")
        scheduler.shutdown(wait=False)
        await close_db()
        await bot.session.close()
        logger.info("👋 Бот остановлен")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("Получен сигнал остановки")
