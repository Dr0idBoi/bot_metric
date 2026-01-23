"""Обработчик входящих сообщений."""

import json
import logging
import re
from datetime import datetime, timezone
from typing import Optional

from aiogram.types import Message, User

from src.config import get_settings
from src.db.base import get_async_session
from src.db.enums import MessageRole, MessageType, ProjectState, ResponderRole
from src.db.repositories import (
    EmployeeRepository,
    MessageRepository,
    ProjectRepository,
    RequestRepository,
    ResponseEventRepository,
)
from src.services.project_parser import ProjectParser

logger = logging.getLogger(__name__)


class MessageProcessor:
    """Процессор сообщений из Telegram."""

    @staticmethod
    def determine_message_type(message: Message) -> MessageType:
        """Определяет тип сообщения."""
        if message.text:
            return MessageType.TEXT
        if message.voice:
            return MessageType.VOICE
        if message.video_note:
            return MessageType.VIDEO_MESSAGE
        if message.audio:
            return MessageType.AUDIO
        if message.photo:
            return MessageType.PHOTO
        if message.video:
            return MessageType.VIDEO
        if message.document:
            return MessageType.DOCUMENT
        return MessageType.OTHER

    @staticmethod
    def get_message_text(message: Message) -> Optional[str]:
        """Извлекает текст сообщения."""
        if message.text:
            return message.text
        if message.caption:
            return message.caption
        return None

    @staticmethod
    async def determine_role(user_id: int, session) -> MessageRole:
        """Определяет роль отправителя."""
        settings = get_settings()

        # Владелец
        if user_id == settings.owner_tg_id:
            employee_repo = EmployeeRepository(session)
            await employee_repo.add_or_update(user_id, is_admin=True)
            return MessageRole.OWNER

        # Сотрудник
        employee_repo = EmployeeRepository(session)
        if await employee_repo.is_employee(user_id):
            return MessageRole.EMPLOYEE

        # Обычный пользователь
        return MessageRole.USER

    @staticmethod
    async def _store_client(session, project, user: User, chat_id: int) -> None:
        """Сохраняет клиента в проекте (если он не сотрудник/владелец/бот/админ)."""
        settings = get_settings()
        if not user or user.is_bot:
            return
        if user.id == settings.owner_tg_id:
            return

        employee_repo = EmployeeRepository(session)
        if await employee_repo.is_employee(user.id):
            return

        # Проверяем, что это не админ чата
        try:
            from src.bot.bot import create_bot

            bot = create_bot()
            member = await bot.get_chat_member(chat_id, user.id)
            if member.status in ("administrator", "creator"):
                await bot.session.close()
                return
            await bot.session.close()
        except Exception:
            logger.debug("Не удалось проверить статус участника, сохраняем как клиента", exc_info=True)

        clients = []
        if project.clients:
            try:
                clients = json.loads(project.clients)
            except Exception:
                logger.warning("Не удалось распарсить clients JSON, перезаписываем список")
                clients = []

        if any(c.get("user_id") == user.id for c in clients):
            return

        clients.append({"user_id": user.id, "username": user.username})
        project_repo = ProjectRepository(session)
        await project_repo.update_clients(project.id, json.dumps(clients))
        project.clients = json.dumps(clients)

    @classmethod
    async def process_message(cls, message: Message) -> None:
        """
        Обрабатывает входящее сообщение:
        1. Проверяет/создаёт проект по названию чата
        2. Сохраняет сообщение
        3. Обрабатывает SLA-таймер
        4. Проверяет state-machine согласования
        """
        if not message.chat or not message.from_user:
            return

        chat_id = message.chat.id
        chat_title = message.chat.title or ""
        user_id = message.from_user.id
        message_id = message.message_id
        settings = get_settings()
        tz = settings.timezone
        tzinfo = timezone.utc
        try:
            import pytz

            tzinfo = pytz.timezone(tz)
        except Exception:
            tzinfo = timezone.utc  # fallback

        # Telegram date is UTC; приводим к заданному часовому поясу
        message_date = (
            message.date.replace(tzinfo=timezone.utc).astimezone(tzinfo)
            if message.date.tzinfo is None
            else message.date.astimezone(tzinfo)
        )

        async with get_async_session() as session:
            project_repo = ProjectRepository(session)

            # Получаем или создаём проект
            project = await project_repo.get_by_chat_id(chat_id)

            if not project:
                # Пробуем создать проект из названия
                parsed = ProjectParser.parse(chat_title)
                if not parsed:
                    logger.debug(f"Чат {chat_id} не соответствует формату проекта")
                    return

                project, is_created = await project_repo.upsert(
                    project_code=parsed.project_code,
                    chat_id=chat_id,
                    title=chat_title,
                    deadline_date=parsed.deadline_date,
                )
                if is_created:
                    logger.info(
                        f"Создан проект {parsed.project_code} "
                        f"для чата {chat_id}, дедлайн {parsed.deadline_date}"
                    )
                    # Уведомление владельцу отправляется в handlers

            # Определяем роль отправителя
            role = await cls.determine_role(user_id, session)

            # Определяем тип сообщения
            msg_type = cls.determine_message_type(message)

            # Получаем текст
            text = cls.get_message_text(message)

            # Сохраняем сообщение
            message_repo = MessageRepository(session)
            await message_repo.create(
                project_id=project.id,
                chat_id=chat_id,
                message_id=message_id,
                from_user_id=user_id,
                from_role=role,
                date_ts=message_date,
                msg_type=msg_type,
                reply_to_message_id=(
                    message.reply_to_message.message_id
                    if message.reply_to_message
                    else None
                ),
                has_text=bool(text),
                text_excerpt=text[:200] if text else None,
            )

            # Обновляем last_message_at
            await project_repo.update_last_message_at(project.id, message_date)

            # Фиксируем клиентов в проекте (по сообщениям)
            if role == MessageRole.USER:
                try:
                    await cls._store_client(session, project, message.from_user, chat_id)
                except Exception:
                    logger.exception("Не удалось обновить список клиентов для проекта")

            # Обрабатываем SLA-таймер
            await cls._process_sla_timer(
                session, project.id, user_id, role, message_id, message_date
            )

            # Проверяем state-machine согласования
            await cls._process_agreement_state(
                session,
                project,
                role,
                message_id,
                message_date,
                text,
                message.reply_to_message.message_id if message.reply_to_message else None,
            )

    @classmethod
    async def _process_sla_timer(
        cls,
        session,
        project_id: int,
        user_id: int,
        role: MessageRole,
        message_id: int,
        message_date: datetime,
    ) -> None:
        """Обрабатывает логику SLA-таймера."""
        request_repo = RequestRepository(session)
        open_request = await request_repo.get_open_request(project_id)

        if role == MessageRole.USER:
            # Пользователь пишет - создаём/обновляем запрос
            if open_request:
                # Обновляем opened_at на последнее сообщение
                await request_repo.update_open_request(
                    open_request.id, message_date, message_id
                )
                logger.debug(
                    f"Обновлён запрос {open_request.id}, "
                    f"merged_count будет увеличен"
                )
            else:
                # Создаём новый запрос
                new_request = await request_repo.create_open(
                    project_id, message_date, message_id
                )
                logger.debug(f"Создан запрос {new_request.id}")

        elif role in (MessageRole.EMPLOYEE, MessageRole.OWNER):
            # Сотрудник или владелец отвечает - закрываем запрос
            if open_request:
                response_time = int(
                    (message_date - open_request.opened_at).total_seconds()
                )

                # Закрываем запрос
                await request_repo.close_request(open_request.id, message_date)

                # Создаём событие ответа
                responder_role = (
                    ResponderRole.OWNER
                    if role == MessageRole.OWNER
                    else ResponderRole.EMPLOYEE
                )

                response_repo = ResponseEventRepository(session)
                await response_repo.create(
                    project_id=project_id,
                    request_id=open_request.id,
                    responder_user_id=user_id,
                    responder_role=responder_role,
                    response_message_id=message_id,
                    response_time_sec=response_time,
                )

                logger.info(
                    f"Закрыт запрос {open_request.id}, "
                    f"время ответа: {response_time}с, роль: {responder_role}"
                )

    @classmethod
    async def _process_agreement_state(
        cls,
        session,
        project,
        role: MessageRole,
        message_id: int,
        message_date: datetime,
        text: Optional[str],
        replied_to_message_id: Optional[int] = None,
    ) -> None:
        """Обрабатывает вспомогательные действия по согласованию ТЗ и закрытию проекта.

        Логика:
        - Если сотрудник/владелец/админ отправил шаблон (на согласование ТЗ или на закрывающий акт),
          фиксируем id сообщения в проекте (agreement_message_id).
        - Если клиент ответил (reply) на зафиксированный шаблон:
          - при совпадении паттерна согласования (agreement_confirm_pattern) переводим в AGREED
            и уведомляем админов (без владельца) о необходимости отправить ссылку на подпись,
            затем уведомляем всех о смене статуса;
          - при ответе с "закрыто" переводим в CLOSED, исключаем из мониторинга и уведомляем всех.
        """
        logger.debug(f"Обработка состояния проекта {project.project_code}, роль: {role}, текст: {text[:50] if text else None}")
        if not text:
            logger.debug("Пустой текст, пропускаем обработку состояния")
            return
            
        settings = get_settings()
        project_repo = ProjectRepository(session)
        
        # Логируем текущее состояние проекта
        logger.debug(
            f"Текущее состояние проекта {project.project_code}: {project.state}, "
            f"excluded_from_monitoring: {project.excluded_from_monitoring}"
        )

        # 1) Сотрудник/владелец/админ прислал шаблон — сохраняем его как шаблон согласования/закрытия
        if role in (MessageRole.EMPLOYEE, MessageRole.OWNER):
            # Шаблон на согласование ТЗ (ищем ключевые слова)
            if re.search(r"подписани[яе]\s+тз", text, flags=re.IGNORECASE):
                logger.debug(f"Обнаружен шаблон согласования ТЗ в сообщении {message_id}")
                await project_repo.set_agreement_template(project.id, message_id, message_date)
                logger.info(
                    f"Проект {project.project_code}: сохранён шаблон согласования ТЗ (message_id={message_id})"
                )
                return

            # Шаблон на закрывающий акт / завершение проекта
            if re.search(r"подписани[яe].{0,30}закрыва", text, flags=re.IGNORECASE) or re.search(
                r"проект\s+закончен", text, flags=re.IGNORECASE
            ):
                logger.debug(f"Обнаружен шаблон закрытия проекта в сообщении {message_id}")
                await project_repo.set_agreement_template(project.id, message_id, message_date)
                logger.info(
                    f"Проект {project.project_code}: сохранён шаблон закрытия проекта (message_id={message_id})"
                )
                return

        # 2) Клиент ответил/написал после шаблона — обрабатываем подтверждение
        if role == MessageRole.USER:
            if project.state == ProjectState.CLOSED:
                logger.debug("Проект закрыт, ответы клиента игнорируются")
                return

            if project.agreement_message_id:
                if replied_to_message_id:
                    logger.debug(
                        f"Клиент ответил на сообщение {replied_to_message_id}, шаблон: {project.agreement_message_id}"
                    )
                    if replied_to_message_id != project.agreement_message_id:
                        logger.debug("Ответ не на шаблон, пропускаем")
                        return
                else:
                    if project.agreement_sent_at and message_date < project.agreement_sent_at:
                        logger.debug("Сообщение пришло до отправки шаблона, пропускаем")
                        return
            else:
                logger.debug(
                    f"Для проекта {project.project_code} нет зафиксированного шаблона, но пришло сообщение от клиента; проверяем по тексту."
                )

            if settings.close_confirm_pattern.search(text):
                logger.debug(f"Обнаружено подтверждение закрытия в сообщении {message_id}")

                if project.state == ProjectState.CLOSED:
                    logger.info(f"Проект {project.project_code} уже в состоянии CLOSED, проверяем мониторинг")
                    if not project.excluded_from_monitoring:
                        logger.info(f"Исключаем проект {project.project_code} из мониторинга")
                        await project_repo.exclude_from_monitoring(project.id)
                        project.excluded_from_monitoring = True

                        from src.services.notifications import NotificationService
                        from src.bot.bot import create_bot
                        bot = create_bot()
                        notif = NotificationService(bot)
                        await notif.notify_state_changed(project)
                        await bot.session.close()
                    return

                await project_repo.update_state(project.id, ProjectState.CLOSED)
                await project_repo.exclude_from_monitoring(project.id)
                logger.info(
                    f"Проект {project.project_code}: клиент подтвердил закрытие и исключен из мониторинга (message_id={message_id})"
                )
                from src.services.notifications import NotificationService
                from src.bot.bot import create_bot

                bot = create_bot()
                notif = NotificationService(bot)
                project.state = ProjectState.CLOSED
                project.excluded_from_monitoring = True
                await notif.notify_state_changed(project)
                await bot.session.close()
                return

            if settings.agreement_confirm_pattern.search(text):
                logger.debug(f"Обнаружено подтверждение согласования в сообщении {message_id}")

                if project.state == ProjectState.AGREED:
                    logger.info(f"Проект {project.project_code} уже в состоянии AGREED, пропускаем")
                    return

                await project_repo.set_agreed(project.id, message_id, message_date)
                logger.info(
                    f"Проект {project.project_code}: клиент подтвердил согласование (message_id={message_id})"
                )
                from src.services.notifications import NotificationService
                from src.bot.bot import create_bot

                bot = create_bot()
                notif = NotificationService(bot)
                await notif.notify_admin_action(
                    project,
                    "✓ Клиент подтвердил согласование. Пожалуйста, отправьте ему ссылку на цифровую подпись/подписание документов.",
                )
                project.state = ProjectState.AGREED
                await notif.notify_state_changed(project)
                await bot.session.close()
                return

            if settings.close_confirm_pattern.search(text):
                logger.debug(f"Обнаружено подтверждение закрытия в сообщении {message_id}")

                if project.state == ProjectState.CLOSED:
                    logger.info(f"Проект {project.project_code} уже в состоянии CLOSED, проверяем мониторинг")
                    if not project.excluded_from_monitoring:
                        logger.info(f"Исключаем проект {project.project_code} из мониторинга")
                        await project_repo.exclude_from_monitoring(project.id)
                        project.excluded_from_monitoring = True

                        from src.services.notifications import NotificationService
                        from src.bot.bot import create_bot
                        bot = create_bot()
                        notif = NotificationService(bot)
                        await notif.notify_state_changed(project)
                        await bot.session.close()
                    return

                await project_repo.update_state(project.id, ProjectState.CLOSED)
                await project_repo.exclude_from_monitoring(project.id)
                logger.info(
                    f"Проект {project.project_code}: клиент подтвердил закрытие и исключен из мониторинга (message_id={message_id})"
                )
                from src.services.notifications import NotificationService
                from src.bot.bot import create_bot

                bot = create_bot()
                notif = NotificationService(bot)
                project.state = ProjectState.CLOSED
                project.excluded_from_monitoring = True
                await notif.notify_state_changed(project)
                await bot.session.close()
                return
