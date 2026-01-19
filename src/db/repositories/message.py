"""Репозиторий для работы с сообщениями."""

from datetime import datetime
from typing import Optional, Sequence

from sqlalchemy import and_, distinct, func, select, case
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.enums import MessageRole, MessageType
from src.db.models import Message


class MessageRepository:
    """Репозиторий сообщений."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(
        self,
        project_id: int,
        chat_id: int,
        message_id: int,
        from_user_id: int,
        from_role: MessageRole,
        date_ts: datetime,
        msg_type: MessageType,
        reply_to_message_id: Optional[int] = None,
        has_text: bool = False,
        text_excerpt: Optional[str] = None,
    ) -> Message:
        """Создать запись сообщения."""
        message = Message(
            project_id=project_id,
            chat_id=chat_id,
            message_id=message_id,
            from_user_id=from_user_id,
            from_role=from_role,
            date_ts=date_ts,
            type=msg_type,
            reply_to_message_id=reply_to_message_id,
            has_text=has_text,
            text_excerpt=text_excerpt[:200] if text_excerpt else None,
        )
        self.session.add(message)
        await self.session.flush()
        return message

    async def get_employees_in_project(self, project_id: int) -> Sequence[int]:
        """Получить ID сотрудников, которые писали в проекте."""
        result = await self.session.execute(
            select(distinct(Message.from_user_id)).where(
                and_(
                    Message.project_id == project_id,
                    Message.from_role.in_(
                        [MessageRole.EMPLOYEE, MessageRole.OWNER]
                    ),
                )
            )
        )
        return result.scalars().all()

    async def get_messages_count_by_role(
        self,
        project_id: int,
        start_date: datetime,
        end_date: datetime,
    ) -> dict[str, int]:
        """Получить количество сообщений по ролям за период."""
        result = await self.session.execute(
            select(Message.from_role, func.count(Message.id))
            .where(
                and_(
                    Message.project_id == project_id,
                    Message.date_ts >= start_date,
                    Message.date_ts <= end_date,
                )
            )
            .group_by(Message.from_role)
        )
        counts = {row[0].value: row[1] for row in result.all()}
        return counts

    async def get_total_messages_count(
        self,
        project_id: int,
        start_date: datetime,
        end_date: datetime,
    ) -> int:
        """Получить общее количество сообщений за период."""
        result = await self.session.execute(
            select(func.count(Message.id)).where(
                and_(
                    Message.project_id == project_id,
                    Message.date_ts >= start_date,
                    Message.date_ts <= end_date,
                )
            )
        )
        return result.scalar_one()

    async def get_activity_timeseries(
        self,
        project_id: int,
        start_date: datetime,
        end_date: datetime,
    ) -> list[dict]:
        """
        Получить временной ряд активности по дням.

        Returns:
            list of {date, total, user_count, employee_count}
        """
        result = await self.session.execute(
            select(
                func.date(Message.date_ts).label("day"),
                func.count(Message.id).label("total"),
                func.sum(case((Message.from_role == MessageRole.USER, 1), else_=0)).label("user_count"),
                func.sum(
                    case(
                        (Message.from_role.in_([MessageRole.EMPLOYEE, MessageRole.OWNER]), 1),
                        else_=0,
                    )
                ).label("employee_count"),
                
            )
            .where(
                and_(
                    Message.project_id == project_id,
                    Message.date_ts >= start_date,
                    Message.date_ts <= end_date,
                )
            )
            .group_by(func.date(Message.date_ts))
            .order_by(func.date(Message.date_ts))
        )
        return [
            {
                "date": str(row.day),
                "total": row.total,
                "user_count": row.user_count or 0,
                "employee_count": row.employee_count or 0,
            }
            for row in result.all()
        ]

    async def has_employee_messages_on_date(
        self,
        project_id: int,
        start_of_day: datetime,
        end_of_day: datetime,
    ) -> bool:
        """Проверить, есть ли сообщения от сотрудников за день."""
        result = await self.session.execute(
            select(func.count(Message.id)).where(
                and_(
                    Message.project_id == project_id,
                    Message.from_role.in_(
                        [MessageRole.EMPLOYEE, MessageRole.OWNER]
                    ),
                    Message.date_ts >= start_of_day,
                    Message.date_ts <= end_of_day,
                )
            )
        )
        return result.scalar_one() > 0

    async def get_all_projects_activity_timeseries(
        self,
        start_date: datetime,
        end_date: datetime,
    ) -> list[dict]:
        """Получить временной ряд активности по всем проектам."""
        from src.db.models import Project

        result = await self.session.execute(
            select(
                Project.project_code,
                func.date(Message.date_ts).label("day"),
                func.count(Message.id).label("total"),
                func.sum(case((Message.from_role == MessageRole.USER, 1), else_=0)).label("user_count"),
                func.sum(
                    case(
                        (Message.from_role.in_([MessageRole.EMPLOYEE, MessageRole.OWNER]), 1),
                        else_=0,
                    )
                ).label("employee_count"),
            )
            .join(Project, Message.project_id == Project.id)
            .where(
                and_(
                    Message.date_ts >= start_date,
                    Message.date_ts <= end_date,
                )
            )
            .group_by(Project.project_code, func.date(Message.date_ts))
            .order_by(Project.project_code, func.date(Message.date_ts))
        )
        return [
            {
                "project_code": row.project_code,
                "date": str(row.day),
                "total": row.total,
                "user_count": row.user_count or 0,
                "employee_count": row.employee_count or 0,
            }
            for row in result.all()
        ]

