"""Сервис уведомлений владельцу."""

import logging
import pytz
from datetime import datetime
from typing import Optional

from aiogram import Bot

from src.config import get_settings
from src.db.base import get_async_session
from src.db.enums import ProjectState
from src.db.models import Project
from src.db.repositories import EmployeeRepository, MessageRepository

logger = logging.getLogger(__name__)


class NotificationService:
    """Сервис отправки уведомлений владельцу."""

    def __init__(self, bot: Bot):
        self.bot = bot
        self.settings = get_settings()

    async def _get_admin_chat_ids(self, include_owner: bool = True) -> set[int]:
        """Собрать chat_id активных администраторов (по умолчанию с владельцем)."""
        admin_ids: set[int] = set()
        if include_owner:
            admin_ids.add(self.settings.owner_tg_id)
        async with get_async_session() as session:
            employee_repo = EmployeeRepository(session)
            admin_ids.update(await employee_repo.get_admin_ids())
        if not include_owner:
            admin_ids.discard(self.settings.owner_tg_id)
        return admin_ids

    async def notify_project_created(self, project: Project) -> None:
        """Уведомление о подключении к новому проекту."""
        text = (
            f"✅ Подключён к проекту {project.project_code}\n"
            f"📅 Дедлайн: {project.deadline_date.strftime('%d.%m.%Y')}\n"
            f"💬 Чат: {project.title}"
        )
        await self._broadcast(text, include_owner=True)

    async def notify_sla_breach(
        self,
        project: Project,
        opened_at: datetime,
        employees_in_chat: list[int],
    ) -> None:
        """Уведомление о превышении SLA (нет ответа > 1 часа)."""
        # Преобразуем время в МСК
        tz = pytz.timezone(self.settings.timezone)
        if opened_at.tzinfo is None:
            opened_at = tz.localize(opened_at)
        else:
            opened_at = opened_at.astimezone(tz)
            
        opened_at_str = opened_at.strftime("%d.%m.%Y %H:%M") + " (МСК)"

        # Получаем имена сотрудников
        employee_names = await self._get_employee_names(employees_in_chat)
        employees_str = ", ".join(employee_names) if employee_names else "—"

        text = (
            f"⚠️ Нет ответа пользователю > 1 часа по проекту {project.project_code}.\n\n"
            f"🕐 Последнее сообщение пользователя: {opened_at_str}\n"
            f"👥 Сотрудники в чате: {employees_str}"
        )
        await self._broadcast(text, include_owner=True)

    async def notify_inactivity(
        self,
        project: Project,
        days_inactive: int,
    ) -> None:
        """Уведомление о неактивности в проекте."""
        text = (
            f"⚠️ В проекте {project.project_code} нет сообщений "
            f"уже {days_inactive} дней."
        )
        await self._broadcast(text, include_owner=True)

    async def notify_deadline_reminder(
        self,
        projects: list[tuple[Project, int]],
    ) -> None:
        """Напоминание о дедлайнах (вторник/суббота)."""
        if not projects:
            return

        lines = []
        for project, days_left in projects:
            deadline_str = project.deadline_date.strftime("%d.%m.%Y")
            lines.append(f"• {project.project_code} — дедлайн {deadline_str} (осталось {days_left} дн.)")

        text = f"⏳ Напоминание по дедлайнам:\n\n" + "\n".join(lines)
        await self._broadcast(text, include_owner=True)

    async def notify_monday_no_activity(self, project: Project) -> None:
        """Уведомление: в понедельник не было сообщений от сотрудников."""
        text = (
            f"⚠️ Понедельник-чек: по проекту {project.project_code} "
            f"сегодня не было сообщений от сотрудников."
        )
        await self._broadcast(text, include_owner=True)

    async def notify_state_changed(self, project: Project) -> None:
        """Сообщить всем админам и владельцу о смене статуса проекта."""
        state_labels = {
            ProjectState.NOT_AGREED: "НЕ СОГЛАСОВАНО",
            ProjectState.AGREED: "СОГЛАСОВАНО",
            ProjectState.CLOSED: "ЗАКРЫТО",
        }
        state_str = state_labels.get(project.state, project.state.value)
        
        # Добавляем информацию о мониторинге
        monitoring_status = "исключен из мониторинга" if project.excluded_from_monitoring else "в мониторинге"
        
        # Разные сообщения в зависимости от статуса
        if project.state == ProjectState.AGREED:
            text = (
                f"✅ Проект {project.project_code} согласован!\n"
                f"📅 Дедлайн: {project.deadline_date.strftime('%d.%m.%Y')}\n"
                f"🔍 Статус мониторинга: {monitoring_status}"
            )
        elif project.state == ProjectState.CLOSED:
            text = (
                f"🎉 Проект {project.project_code} закрыт!\n"
                f"📅 Дедлайн был: {project.deadline_date.strftime('%d.%m.%Y')}\n"
                f"🔍 Статус мониторинга: {monitoring_status}"
            )
        else:
            text = (
                f"ℹ️ Статус проекта {project.project_code} обновлён: {state_str}\n"
                f"📅 Дедлайн: {project.deadline_date.strftime('%d.%m.%Y')}\n"
                f"🔍 Статус мониторинга: {monitoring_status}"
            )
        
        # Отправляем только одно уведомление владельцу
        await self._broadcast(text, include_owner=True)

    async def notify_admin_action(self, project: Project, text: str) -> None:
        """Сообщить только администраторам (без владельца) о требуемом действии."""
        action_text = (
            f"{text}\n\nПроект: {project.project_code}\n"
            f"Дедлайн: {project.deadline_date.strftime('%d.%m.%Y')}"
        )
        await self._broadcast(action_text, include_owner=False)

    async def _broadcast(self, text: str, include_owner: bool = True) -> None:
        """Отправляет сообщение всем администраторам (и владельцу, если нужно)."""
        recipients = await self._get_admin_chat_ids(include_owner=include_owner)
        
        # Логируем отправку уведомлений
        logger.info(f"Отправка уведомления {len(recipients)} получателям: {text[:50]}...")
        
        for chat_id in recipients:
            try:
                await self.bot.send_message(
                    chat_id=chat_id,
                    text=text,
                )
                logger.debug(f"Уведомление отправлено администратору {chat_id}")
            except Exception as e:
                logger.error(f"Ошибка отправки уведомления администратору {chat_id}: {e}")

    async def _get_employee_names(self, user_ids: list[int]) -> list[str]:
        """Получает имена сотрудников по их ID."""
        if not user_ids:
            return []

        async with get_async_session() as session:
            employee_repo = EmployeeRepository(session)
            names = []
            for uid in user_ids:
                emp = await employee_repo.get_by_id(uid)
                if emp:
                    names.append(emp.name or str(uid))
                else:
                    names.append(str(uid))
            return names

    async def get_employees_in_project(self, project_id: int) -> list[int]:
        """Получает список сотрудников, которые писали в проекте."""
        async with get_async_session() as session:
            message_repo = MessageRepository(session)
            employee_ids = await message_repo.get_employees_in_project(project_id)
            return list(employee_ids)
