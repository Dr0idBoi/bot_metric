"""Обработчики сообщений (не команд)."""

import logging

from aiogram import F, Router
from aiogram.types import ChatMemberUpdated, Message

from src.bot.handlers.commands import HELP_TEXT
from src.config import get_settings
from src.db.base import get_async_session
from src.db.enums import MessageRole, ProjectState
from src.db.repositories import ProjectRepository
from src.services.message_processor import MessageProcessor
from src.services.notifications import NotificationService
from src.services.project_parser import ProjectParser

logger = logging.getLogger(__name__)
router = Router(name="messages")


# === Обработка добавления бота в чат ===
@router.my_chat_member()
async def on_bot_added_to_chat(event: ChatMemberUpdated) -> None:
    """Обрабатывает добавление бота в чат."""
    # Проверяем, что бот был добавлен (стал участником)
    if event.new_chat_member.status not in ("member", "administrator"):
        return

    chat = event.chat
    if not chat.title:
        return

    # Пробуем распарсить название чата
    parsed = ProjectParser.parse(chat.title)
    if not parsed:
        logger.info(f"Чат {chat.id} не соответствует формату проекта: {chat.title}")
        return

    async with get_async_session() as session:
        project_repo = ProjectRepository(session)
        project, is_created = await project_repo.upsert(
            project_code=parsed.project_code,
            chat_id=chat.id,
            title=chat.title,
            deadline_date=parsed.deadline_date,
        )

        if is_created:
            logger.info(
                f"Создан проект {parsed.project_code} "
                f"для чата {chat.id}, дедлайн {parsed.deadline_date}"
            )

            # Отправляем уведомление владельцу
            from src.bot.bot import create_bot

            bot = create_bot()
            notification_service = NotificationService(bot)
            await notification_service.notify_project_created(project)
            await bot.session.close()


# === Обработка всех сообщений в группах ===
@router.message(F.chat.type.in_({"group", "supergroup"}))
async def on_group_message(message: Message) -> None:
    """Обрабатывает все сообщения в группах."""
    if not message.from_user:
        return

    # Игнорируем сервисные сообщения
    if message.new_chat_members:
        async with get_async_session() as session:
            project_repo = ProjectRepository(session)
            project = await project_repo.get_by_chat_id(message.chat.id)
            if not project and message.chat.title:
                parsed = ProjectParser.parse(message.chat.title)
                if parsed:
                    project, _ = await project_repo.upsert(
                        project_code=parsed.project_code,
                        chat_id=message.chat.id,
                        title=message.chat.title,
                        deadline_date=parsed.deadline_date,
                    )
            if project:
                for user in message.new_chat_members:
                    try:
                        await MessageProcessor._store_client(session, project, user, message.chat.id)
                    except Exception:
                        logger.exception("Не удалось сохранить клиента при добавлении в чат")
        return

    if message.left_chat_member:
        return

    # Обрабатываем сообщение
    try:
        await MessageProcessor.process_message(message)

        # Обработка state-machine согласования выполняется в MessageProcessor

    except Exception as e:
        logger.exception(f"Ошибка обработки сообщения: {e}")


async def _check_agreement_confirmation(message: Message) -> None:
    """
    Проверяет, является ли сообщение подтверждением согласования.

    Условие: сообщение от USER содержит "согласовано" и является
    ответом на сообщение с agreement_message_id.
    """
    if not message.text:
        return

    settings = get_settings()

    # Проверяем роль отправителя
    user_id = message.from_user.id if message.from_user else 0
    if user_id == settings.owner_tg_id:
        return  # Владелец не считается USER

    async with get_async_session() as session:
        from src.db.repositories import EmployeeRepository

        employee_repo = EmployeeRepository(session)
        if await employee_repo.is_employee(user_id):
            return  # Сотрудники не считаются USER

        # Это USER — проверяем текст
        if not settings.agreement_confirm_pattern.search(message.text):
            return

        project_repo = ProjectRepository(session)
        project = await project_repo.get_by_chat_id(message.chat.id)

        if not project:
            return

        if project.state == ProjectState.CLOSED:
            return

        # Все условия выполнены — подтверждаем согласование
        await project_repo.set_agreed(
            project.id, message.message_id, message.date
        )

        logger.info(f"Проект {project.project_code}: переход в AGREED")

        project.state = ProjectState.AGREED
        notification_service = NotificationService(message.bot)
        await notification_service.notify_admin_action(
            project,
            "Клиент ответил «согласовано». Отправьте ссылку на подписание документов.",
        )
        await notification_service.notify_state_changed(project)


async def _check_close_confirmation(message: Message) -> None:
    """
    Проверяет ответ клиента на сообщение о закрытии проекта.
    Условие: USER отвечает "закрыто" (регулярка CLOSE_CONFIRM_REGEX) на сообщение в чате проекта.
    """
    if not message.text:
        return

    settings = get_settings()

    user_id = message.from_user.id if message.from_user else 0
    if user_id == settings.owner_tg_id:
        return

    async with get_async_session() as session:
        from src.db.repositories import EmployeeRepository

        employee_repo = EmployeeRepository(session)
        if await employee_repo.is_employee(user_id):
            return

        if not settings.close_confirm_pattern.search(message.text):
            return

        project_repo = ProjectRepository(session)
        project = await project_repo.get_by_chat_id(message.chat.id)
        if not project:
            return

        if project.state == ProjectState.CLOSED:
            return

        # Закрываем проект
        await project_repo.update_state(project.id, ProjectState.CLOSED)
        project.state = ProjectState.CLOSED

        notification_service = NotificationService(message.bot)
        await notification_service.notify_state_changed(project)


# === Обработка сообщений в личке (для будущих расширений) ===
@router.message(F.chat.type == "private")
async def on_private_message(message: Message) -> None:
    """Обрабатывает личные сообщения."""
    # Пока просто отвечаем справкой
    await message.reply(HELP_TEXT)


