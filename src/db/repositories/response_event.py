"""Репозиторий для работы с событиями ответов."""

from datetime import datetime
from typing import Optional, Sequence

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.enums import ResponderRole
from src.db.models import ResponseEvent


class ResponseEventRepository:
    """Репозиторий событий ответов."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(
        self,
        project_id: int,
        request_id: int,
        responder_user_id: int,
        responder_role: ResponderRole,
        response_message_id: int,
        response_time_sec: int,
    ) -> ResponseEvent:
        """Создать событие ответа."""
        event = ResponseEvent(
            project_id=project_id,
            request_id=request_id,
            responder_user_id=responder_user_id,
            responder_role=responder_role,
            response_message_id=response_message_id,
            response_time_sec=response_time_sec,
        )
        self.session.add(event)
        await self.session.flush()
        return event

    async def get_avg_response_time(
        self,
        project_id: int,
        start_date: datetime,
        end_date: datetime,
        employees_only: bool = True,
    ) -> Optional[float]:
        """Получить среднее время ответа за период."""
        query = select(func.avg(ResponseEvent.response_time_sec)).where(
            and_(
                ResponseEvent.project_id == project_id,
                ResponseEvent.created_at >= start_date,
                ResponseEvent.created_at <= end_date,
            )
        )
        if employees_only:
            query = query.where(
                ResponseEvent.responder_role.in_(
                    [ResponderRole.EMPLOYEE, ResponderRole.OWNER]
                )
            )

        result = await self.session.execute(query)
        return result.scalar_one_or_none()

    async def get_min_max_response_time(
        self,
        project_id: int,
        start_date: datetime,
        end_date: datetime,
        employees_only: bool = True,
    ) -> dict:
        """
        Получить min/max время ответа с информацией о респонденте.

        Returns:
            {
                "min_time": int, "min_user_id": int,
                "max_time": int, "max_user_id": int
            }
        """
        base_filter = and_(
            ResponseEvent.project_id == project_id,
            ResponseEvent.created_at >= start_date,
            ResponseEvent.created_at <= end_date,
        )
        if employees_only:
            base_filter = and_(
                base_filter,
                ResponseEvent.responder_role.in_(
                    [ResponderRole.EMPLOYEE, ResponderRole.OWNER]
                ),
            )

        # Min
        min_result = await self.session.execute(
            select(ResponseEvent)
            .where(base_filter)
            .order_by(ResponseEvent.response_time_sec.asc())
            .limit(1)
        )
        min_event = min_result.scalar_one_or_none()

        # Max
        max_result = await self.session.execute(
            select(ResponseEvent)
            .where(base_filter)
            .order_by(ResponseEvent.response_time_sec.desc())
            .limit(1)
        )
        max_event = max_result.scalar_one_or_none()

        return {
            "min_time": min_event.response_time_sec if min_event else None,
            "min_user_id": min_event.responder_user_id if min_event else None,
            "max_time": max_event.response_time_sec if max_event else None,
            "max_user_id": max_event.responder_user_id if max_event else None,
        }

    async def get_all_projects_avg_response_time(
        self,
        start_date: datetime,
        end_date: datetime,
        employees_only: bool = True,
    ) -> list[dict]:
        """Получить среднее время ответа по всем проектам."""
        from src.db.models import Project

        query = (
            select(
                Project.project_code,
                func.avg(ResponseEvent.response_time_sec).label("avg_time"),
                func.count(ResponseEvent.id).label("count"),
            )
            .join(Project, ResponseEvent.project_id == Project.id)
            .where(
                and_(
                    ResponseEvent.created_at >= start_date,
                    ResponseEvent.created_at <= end_date,
                )
            )
        )
        if employees_only:
            query = query.where(
                ResponseEvent.responder_role.in_(
                    [ResponderRole.EMPLOYEE, ResponderRole.OWNER]
                )
            )

        query = query.group_by(Project.project_code).order_by(Project.project_code)

        result = await self.session.execute(query)
        return [
            {
                "project_code": row.project_code,
                "avg_response_time_sec": round(row.avg_time, 2) if row.avg_time else None,
                "responses_count": row.count,
            }
            for row in result.all()
        ]


