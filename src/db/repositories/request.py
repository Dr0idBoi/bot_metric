"""Репозиторий для работы с запросами пользователей."""

from datetime import datetime
from typing import Optional, Sequence

from sqlalchemy import and_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.enums import RequestStatus
from src.db.models import Request


class RequestRepository:
    """Репозиторий запросов пользователей."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_open_request(self, project_id: int) -> Optional[Request]:
        """Получить открытый запрос для проекта."""
        result = await self.session.execute(
            select(Request).where(
                and_(
                    Request.project_id == project_id,
                    Request.status == RequestStatus.OPEN,
                )
            )
        )
        return result.scalar_one_or_none()

    async def create_open(
        self,
        project_id: int,
        opened_at: datetime,
        last_user_message_id: int,
    ) -> Request:
        """Создать новый открытый запрос."""
        request = Request(
            project_id=project_id,
            status=RequestStatus.OPEN,
            opened_at=opened_at,
            last_user_message_id=last_user_message_id,
            merged_user_messages_count=1,
        )
        self.session.add(request)
        await self.session.flush()
        return request

    async def update_open_request(
        self,
        request_id: int,
        opened_at: datetime,
        last_user_message_id: int,
    ) -> None:
        """
        Обновить открытый запрос новым сообщением пользователя.

        Таймер перезапускается на последнее сообщение.
        """
        await self.session.execute(
            update(Request)
            .where(Request.id == request_id)
            .values(
                opened_at=opened_at,
                last_user_message_id=last_user_message_id,
                merged_user_messages_count=Request.merged_user_messages_count + 1,
            )
        )

    async def close_request(
        self,
        request_id: int,
        closed_at: datetime,
    ) -> None:
        """Закрыть запрос (получен ответ)."""
        await self.session.execute(
            update(Request)
            .where(Request.id == request_id)
            .values(
                status=RequestStatus.CLOSED,
                closed_at=closed_at,
            )
        )

    async def get_overdue_requests(
        self, threshold_datetime: datetime
    ) -> Sequence[Request]:
        """Получить открытые запросы с превышенным SLA."""
        result = await self.session.execute(
            select(Request).where(
                and_(
                    Request.status == RequestStatus.OPEN,
                    Request.opened_at < threshold_datetime,
                )
            )
        )
        return result.scalars().all()


