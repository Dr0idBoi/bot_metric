"""Планировщик периодических задач."""

import logging
from datetime import date, datetime, timedelta

import pytz
from aiogram import Bot
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from src.config import get_settings
from src.db.base import get_async_session
from src.db.enums import RequestStatus
from src.db.repositories import MessageRepository, ProjectRepository, RequestRepository
from src.services.notifications import NotificationService

logger = logging.getLogger(__name__)


def create_scheduler() -> AsyncIOScheduler:
    """Создаёт планировщик задач."""
    settings = get_settings()
    return AsyncIOScheduler(timezone=pytz.timezone(settings.timezone))


def setup_jobs(scheduler: AsyncIOScheduler, bot: Bot) -> None:
    """Настраивает периодические задачи."""
    settings = get_settings()
    tz = pytz.timezone(settings.timezone)

    # 1. Проверка SLA (каждые N минут)
    scheduler.add_job(
        check_sla_breaches,
        trigger=IntervalTrigger(minutes=settings.sla_check_interval_minutes),
        kwargs={"bot": bot},
        id="check_sla",
        replace_existing=True,
    )

    # 2. Проверка неактивности (ежедневно 10:05 MSK)
    scheduler.add_job(
        check_inactivity,
        trigger=CronTrigger(hour=10, minute=5, timezone=tz),
        kwargs={"bot": bot},
        id="check_inactivity",
        replace_existing=True,
    )

    # 3. Напоминание о дедлайнах (вторник и суббота 10:00 MSK)
    scheduler.add_job(
        send_deadline_reminders,
        trigger=CronTrigger(day_of_week="tue,sat", hour=10, minute=0, timezone=tz),
        kwargs={"bot": bot},
        id="deadline_reminders",
        replace_existing=True,
    )

    # 4. Понедельник-чек (понедельник 23:55 MSK)
    scheduler.add_job(
        check_monday_activity,
        trigger=CronTrigger(day_of_week="mon", hour=23, minute=55, timezone=tz),
        kwargs={"bot": bot},
        id="monday_check",
        replace_existing=True,
    )

    logger.info("Периодические задачи настроены")


async def check_sla_breaches(bot: Bot) -> None:
    """Проверяет превышение SLA (нет ответа > 1 часа)."""
    settings = get_settings()
    threshold = datetime.now(pytz.UTC) - timedelta(
        seconds=settings.sla_reply_threshold_seconds
    )

    logger.debug(f"Проверка SLA, порог: {threshold}")

    async with get_async_session() as session:
        request_repo = RequestRepository(session)
        project_repo = ProjectRepository(session)

        overdue_requests = await request_repo.get_overdue_requests(threshold)

        if not overdue_requests:
            return

        notification_service = NotificationService(bot)

        for request in overdue_requests:
            project = await project_repo.get_by_id(request.project_id)
            if not project:
                continue

            # Получаем сотрудников в проекте
            employees = await notification_service.get_employees_in_project(
                project.id
            )

            await notification_service.notify_sla_breach(
                project=project,
                opened_at=request.opened_at,
                employees_in_chat=employees,
            )

            logger.warning(
                f"SLA breach: проект {project.project_code}, "
                f"запрос открыт с {request.opened_at}"
            )


async def check_inactivity(bot: Bot) -> None:
    settings = get_settings()
    tz = pytz.timezone(settings.timezone)

    threshold = datetime.now(tz) - timedelta(days=settings.inactivity_days_threshold)

    async with get_async_session() as session:
        project_repo = ProjectRepository(session)
        inactive_projects = await project_repo.get_inactive_projects(threshold)

        if not inactive_projects:
            return

        notification_service = NotificationService(bot)

        now_local = datetime.now(tz)

        for project in inactive_projects:
            if project.last_message_at:
                last = project.last_message_at

                # ✅ если last без tzinfo — считаем, что это локальное время и “локализуем”
                if last.tzinfo is None:
                    last = tz.localize(last)
                else:
                    last = last.astimezone(tz)

                days_inactive = (now_local - last).days
            else:
                days_inactive = settings.inactivity_days_threshold

            await notification_service.notify_inactivity(project, days_inactive)



async def send_deadline_reminders(bot: Bot) -> None:
    """Отправляет напоминания о дедлайнах."""
    logger.debug("Отправка напоминаний о дедлайнах")

    async with get_async_session() as session:
        project_repo = ProjectRepository(session)
        projects = await project_repo.get_projects_with_upcoming_deadline(days_ahead=7)

        if not projects:
            return

        today = date.today()
        projects_with_days = [
            (p, (p.deadline_date - today).days)
            for p in projects
            if (p.deadline_date - today).days >= 0
        ]

        if not projects_with_days:
            return

        notification_service = NotificationService(bot)
        await notification_service.notify_deadline_reminder(projects_with_days)

        logger.info(f"Отправлено напоминание о {len(projects_with_days)} дедлайнах")


async def check_monday_activity(bot: Bot) -> None:
    """Понедельник-чек: проверяет активность сотрудников за понедельник."""
    settings = get_settings()
    tz = pytz.timezone(settings.timezone)

    # Границы текущего понедельника
    now = datetime.now(tz)
    start_of_day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    end_of_day = now.replace(hour=23, minute=59, second=59, microsecond=999999)

    logger.debug(f"Понедельник-чек: {start_of_day} - {end_of_day}")

    async with get_async_session() as session:
        project_repo = ProjectRepository(session)
        message_repo = MessageRepository(session)

        projects = await project_repo.get_all_active()
        notification_service = NotificationService(bot)

        for project in projects:
            has_activity = await message_repo.has_employee_messages_on_date(
                project.id, start_of_day, end_of_day
            )

            if not has_activity:
                await notification_service.notify_monday_no_activity(project)
                logger.warning(
                    f"Понедельник-чек: нет активности в проекте {project.project_code}"
                )


