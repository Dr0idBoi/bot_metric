"""Репозиторий для работы с проектами."""

from datetime import date, datetime
from typing import Optional, Sequence

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.enums import ProjectState
from src.db.models import Project


class ProjectRepository:
    """Репозиторий проектов."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_by_id(self, project_id: int) -> Optional[Project]:
        """Получить проект по ID."""
        result = await self.session.execute(
            select(Project).where(Project.id == project_id)
        )
        return result.scalar_one_or_none()

    async def get_by_chat_id(self, chat_id: int) -> Optional[Project]:
        """Получить проект по chat_id."""
        result = await self.session.execute(
            select(Project).where(Project.chat_id == chat_id)
        )
        return result.scalar_one_or_none()

    async def get_by_code(self, project_code: str) -> Optional[Project]:
        """Получить проект по коду."""
        result = await self.session.execute(
            select(Project).where(Project.project_code == project_code)
        )
        return result.scalar_one_or_none()

    async def get_all_active(self) -> Sequence[Project]:
        """Получить все проекты, кроме закрытых и исключенных из мониторинга."""
        result = await self.session.execute(
            select(Project)
            .where(Project.state != ProjectState.CLOSED)
            .where(Project.excluded_from_monitoring == False)
            .order_by(Project.deadline_date)
        )
        return result.scalars().all()

    async def get_all_for_listing(self) -> Sequence[Project]:
        """Получить все проекты для вывода списков (включая закрытые)."""
        result = await self.session.execute(
            select(Project).order_by(Project.deadline_date)
        )
        return result.scalars().all()

    async def create(
        self,
        project_code: str,
        chat_id: int,
        title: str,
        deadline_date: date,
    ) -> Project:
        """Создать новый проект."""
        project = Project(
            project_code=project_code,
            chat_id=chat_id,
            title=title,
            deadline_date=deadline_date,
            state=ProjectState.NOT_AGREED,
        )
        self.session.add(project)
        await self.session.flush()
        return project

    async def upsert(
        self,
        project_code: str,
        chat_id: int,
        title: str,
        deadline_date: date,
    ) -> tuple[Project, bool]:
        """
        Создать или обновить проект.

        Returns:
            (project, is_created) - проект и флаг создания
        """
        existing = await self.get_by_chat_id(chat_id)
        if existing:
            existing.project_code = project_code
            existing.title = title
            existing.deadline_date = deadline_date
            await self.session.flush()
            return existing, False
        else:
            project = await self.create(project_code, chat_id, title, deadline_date)
            return project, True

    async def update_last_message_at(
        self, project_id: int, timestamp: datetime
    ) -> None:
        """Обновить время последнего сообщения."""
        await self.session.execute(
            update(Project)
            .where(Project.id == project_id)
            .values(last_message_at=timestamp)
        )

    async def update_state(self, project_id: int, state: ProjectState) -> None:
        """Обновить состояние проекта."""
        await self.session.execute(
            update(Project).where(Project.id == project_id).values(state=state)
        )

    async def set_agreement_link(
        self,
        project_id: int,
        link: str,
        message_id: int,
        sent_at: datetime,
    ) -> None:
        """Установить ссылку согласования (переход в IN_APPROVAL)."""
        await self.session.execute(
            update(Project)
            .where(Project.id == project_id)
            .values(
                agreement_link=link,
                agreement_message_id=message_id,
                agreement_sent_at=sent_at,
                # Сбрасываем поля согласования
                agreed_message_id=None,
                agreed_at=None,
            )
        )

    async def set_agreement_template(
        self,
        project_id: int,
        message_id: int,
        sent_at: datetime,
    ) -> None:
        """Зафиксировать сообщение-шаблон для согласования ТЗ (без ссылки)."""
        await self.session.execute(
            update(Project)
            .where(Project.id == project_id)
            .values(
                agreement_message_id=message_id,
                agreement_sent_at=sent_at,
                agreement_link=None,
                agreed_message_id=None,
                agreed_at=None,
            )
        )

    async def set_agreed(
        self,
        project_id: int,
        message_id: int,
        agreed_at: datetime,
    ) -> None:
        """Подтвердить согласование (переход в AGREED)."""
        await self.session.execute(
            update(Project)
            .where(Project.id == project_id)
            .values(
                state=ProjectState.AGREED,
                agreed_message_id=message_id,
                agreed_at=agreed_at,
            )
        )

    async def get_projects_with_upcoming_deadline(
        self, days_ahead: int = 7
    ) -> Sequence[Project]:
        """Получить проекты с дедлайном в ближайшие N дней."""
        from datetime import timedelta
        from src.config import get_settings
        import pytz

        settings = get_settings()
        tz = pytz.timezone(settings.timezone)
        today = datetime.now(tz).date()
        end_date = today + timedelta(days=days_ahead)

        result = await self.session.execute(
            select(Project)
            .where(Project.deadline_date >= today)
            .where(Project.deadline_date <= end_date)
            .where(Project.state != ProjectState.CLOSED)
            .where(Project.excluded_from_monitoring == False)
            .order_by(Project.deadline_date)
        )
        return result.scalars().all()

    async def get_inactive_projects(
        self, threshold_datetime: datetime
    ) -> Sequence[Project]:
        """Получить проекты без активности после указанного времени."""
        result = await self.session.execute(
            select(Project).where(
                (Project.last_message_at.is_(None))
                | (Project.last_message_at < threshold_datetime)
            )
            .where(Project.state != ProjectState.CLOSED)
            .where(Project.excluded_from_monitoring == False)
        )
        return result.scalars().all()

    async def update_clients(self, project_id: int, clients_json: str) -> None:
        """Обновить список клиентов проекта."""
        await self.session.execute(
            update(Project)
            .where(Project.id == project_id)
            .values(clients=clients_json)
        )
        
    async def exclude_from_monitoring(self, project_id: int) -> None:
        """Исключить проект из мониторинга."""
        await self.session.execute(
            update(Project)
            .where(Project.id == project_id)
            .values(excluded_from_monitoring=True)
        )
        
    async def include_in_monitoring(self, project_id: int) -> None:
        """Включить проект в мониторинг."""
        await self.session.execute(
            update(Project)
            .where(Project.id == project_id)
            .values(excluded_from_monitoring=False)
        )

    async def get_clients_in_project(self, chat_id: int) -> list[dict]:
        """Получить список клиентов в проекте из сообщений."""
        from src.db.models import Message
        from src.db.enums import MessageRole
        from src.config import get_settings
        
        settings = get_settings()
        
        # Получаем всех уникальных пользователей, которые писали в чате
        result = await self.session.execute(
            select(Message.from_user_id)
            .where(Message.chat_id == chat_id)
            .where(Message.from_role == MessageRole.USER)
            .distinct()
        )
        user_ids = result.scalars().all()
        
        return [{"user_id": uid} for uid in user_ids]
