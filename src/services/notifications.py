"""Сервис уведомлений владельцу."""

import logging
from datetime import datetime
from typing import Optional

from aiogram import Bot

from src.config import get_settings
from src.db.base import get_async_session
from src.db.models import Project
from src.db.repositories import EmployeeRepository, MessageRepository

logger = logging.getLogger(__name__)


class NotificationService:
    """Сервис отправки уведомлений владельцу."""

    def __init__(self, bot: Bot):
        self.bot = bot
        self.settings = get_settings()

    async def notify_project_created(self, project: Project) -> None:
        """Уведомление о подключении к новому проекту."""
        text = (
            f"✅ Подключён к проекту {project.project_code}\n"
            f"📅 Дедлайн: {project.deadline_date.strftime('%d.%m.%Y')}\n"
            f"💬 Чат: {project.title}"
        )
        await self._send_to_owner(text)

    async def notify_sla_breach(
        self,
        project: Project,
        opened_at: datetime,
        employees_in_chat: list[int],
    ) -> None:
        """Уведомление о превышении SLA (нет ответа > 1 часа)."""
        opened_at_str = opened_at.strftime("%d.%m.%Y %H:%M MSK")

        # Получаем имена сотрудников
        employee_names = await self._get_employee_names(employees_in_chat)
        employees_str = ", ".join(employee_names) if employee_names else "—"

        text = (
            f"⚠️ Нет ответа пользователю > 1 часа по проекту {project.project_code}.\n\n"
            f"🕐 Последнее сообщение пользователя: {opened_at_str}\n"
            f"👥 Сотрудники в чате: {employees_str}"
        )
        await self._send_to_owner(text)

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
        await self._send_to_owner(text)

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
        await self._send_to_owner(text)

    async def notify_monday_no_activity(self, project: Project) -> None:
        """Уведомление: в понедельник не было сообщений от сотрудников."""
        text = (
            f"⚠️ Понедельник-чек: по проекту {project.project_code} "
            f"сегодня не было сообщений от сотрудников."
        )
        await self._send_to_owner(text)

    async def _send_to_owner(self, text: str) -> None:
        """Отправляет сообщение владельцу."""
        try:
            await self.bot.send_message(
                chat_id=self.settings.owner_tg_id,
                text=text,
            )
        except Exception as e:
            logger.error(f"Ошибка отправки уведомления владельцу: {e}")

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


