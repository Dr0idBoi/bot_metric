"""Сервис метрик и статистики."""

import logging
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Optional

import pytz

from src.config import get_settings
from src.db.base import get_async_session
from src.db.models import Project
from src.db.repositories import (
    EmployeeRepository,
    MessageRepository,
    ProjectRepository,
    ResponseEventRepository,
)

logger = logging.getLogger(__name__)


@dataclass
class PeriodRange:
    """Диапазон дат для периода."""

    name: str
    start: datetime
    end: datetime
    days: int


@dataclass
class ProjectMetrics:
    """Метрики проекта за период."""

    project_code: str
    period: str
    total_messages: int
    user_messages: int
    employee_messages: int
    avg_response_time_sec: Optional[float]
    min_response_time_sec: Optional[int]
    min_response_user_id: Optional[int]
    max_response_time_sec: Optional[int]
    max_response_user_id: Optional[int]
    activity_timeseries: list[dict]
    project_state: str
    deadline_date: date


@dataclass
class GlobalMetrics:
    """Общие метрики по всем проектам."""

    period: str
    total_messages: int
    avg_response_time_sec: Optional[float]
    projects_stats: list[dict]
    activity_timeseries: list[dict]


class MetricsService:
    """Сервис расчёта метрик."""

    PERIODS = {
        "week": 7,
        "month": 30,
        "quarter": 90,
    }

    @classmethod
    def get_period_range(cls, period: str) -> PeriodRange:
        """Получает диапазон дат для периода."""
        settings = get_settings()
        tz = pytz.timezone(settings.timezone)

        days = cls.PERIODS.get(period, 7)
        now = datetime.now(tz)
        start = now - timedelta(days=days)

        return PeriodRange(
            name=period,
            start=start,
            end=now,
            days=days,
        )

    @classmethod
    async def get_project_metrics(
        cls,
        project_code: str,
        periods: list[str] | None = None,
    ) -> list[ProjectMetrics]:
        """Получает метрики проекта за указанные периоды."""
        if periods is None:
            periods = ["week", "month", "quarter"]

        results = []

        async with get_async_session() as session:
            project_repo = ProjectRepository(session)
            project = await project_repo.get_by_code(project_code)

            if not project:
                logger.warning(f"Проект {project_code} не найден")
                return []

            message_repo = MessageRepository(session)
            response_repo = ResponseEventRepository(session)

            for period in periods:
                range_ = cls.get_period_range(period)

                # Сообщения по ролям
                counts = await message_repo.get_messages_count_by_role(
                    project.id, range_.start, range_.end
                )

                # Общее количество
                total = await message_repo.get_total_messages_count(
                    project.id, range_.start, range_.end
                )

                # Среднее время ответа (только сотрудники)
                avg_time = await response_repo.get_avg_response_time(
                    project.id, range_.start, range_.end, employees_only=True
                )

                # Min/Max время ответа
                min_max = await response_repo.get_min_max_response_time(
                    project.id, range_.start, range_.end, employees_only=True
                )

                # Таймсерия активности
                timeseries = await message_repo.get_activity_timeseries(
                    project.id, range_.start, range_.end
                )

                results.append(
                    ProjectMetrics(
                        project_code=project.project_code,
                        period=period,
                        total_messages=total,
                        user_messages=counts.get("USER", 0),
                        employee_messages=counts.get("EMPLOYEE", 0)
                        + counts.get("OWNER", 0),
                        avg_response_time_sec=round(avg_time, 2) if avg_time else None,
                        min_response_time_sec=min_max["min_time"],
                        min_response_user_id=min_max["min_user_id"],
                        max_response_time_sec=min_max["max_time"],
                        max_response_user_id=min_max["max_user_id"],
                        activity_timeseries=timeseries,
                        project_state=project.state.value,
                        deadline_date=project.deadline_date,
                    )
                )

        return results

    @classmethod
    async def get_global_metrics(
        cls,
        periods: list[str] | None = None,
    ) -> list[GlobalMetrics]:
        """Получает общие метрики по всем проектам."""
        if periods is None:
            periods = ["week", "month", "quarter"]

        results = []

        async with get_async_session() as session:
            message_repo = MessageRepository(session)
            response_repo = ResponseEventRepository(session)
            project_repo = ProjectRepository(session)

            projects = await project_repo.get_all_active()

            for period in periods:
                range_ = cls.get_period_range(period)

                # Общее количество сообщений
                total_messages = 0
                for project in projects:
                    count = await message_repo.get_total_messages_count(
                        project.id, range_.start, range_.end
                    )
                    total_messages += count

                # Статистика по проектам
                projects_stats = await response_repo.get_all_projects_avg_response_time(
                    range_.start, range_.end, employees_only=True
                )

                # Общее среднее время ответа
                avg_times = [
                    p["avg_response_time_sec"]
                    for p in projects_stats
                    if p["avg_response_time_sec"] is not None
                ]
                global_avg = (
                    round(sum(avg_times) / len(avg_times), 2) if avg_times else None
                )

                # Таймсерия по всем проектам
                timeseries = await message_repo.get_all_projects_activity_timeseries(
                    range_.start, range_.end
                )

                results.append(
                    GlobalMetrics(
                        period=period,
                        total_messages=total_messages,
                        avg_response_time_sec=global_avg,
                        projects_stats=projects_stats,
                        activity_timeseries=timeseries,
                    )
                )

        return results

    @classmethod
    async def get_employee_name(cls, user_id: int) -> Optional[str]:
        """Получает имя сотрудника."""
        async with get_async_session() as session:
            employee_repo = EmployeeRepository(session)
            emp = await employee_repo.get_by_id(user_id)
            return emp.name if emp else None


