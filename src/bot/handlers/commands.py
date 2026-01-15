"""Обработчики команд бота."""

import logging
from datetime import date, timedelta

from aiogram import F, Router
from aiogram.filters import Command, CommandObject
from aiogram.types import BufferedInputFile, Message

from src.config import get_settings
from src.db.base import get_async_session
from src.db.repositories import EmployeeRepository, ProjectRepository
from src.services.csv_generator import CSVGenerator
from src.services.metrics import MetricsService
from src.services.openai_service import OpenAIService

logger = logging.getLogger(__name__)
router = Router(name="commands")


def is_owner(user_id: int) -> bool:
    """Проверяет, является ли пользователь владельцем."""
    settings = get_settings()
    return user_id == settings.owner_tg_id


# === /whoami ===
@router.message(Command("whoami"))
async def cmd_whoami(message: Message) -> None:
    """Показывает user_id пользователя."""
    user_id = message.from_user.id if message.from_user else 0
    await message.reply(f"Ваш user_id: <code>{user_id}</code>")


# === /projects ===
@router.message(Command("projects"))
async def cmd_projects(message: Message) -> None:
    """Показывает список активных проектов."""
    if not message.from_user or not is_owner(message.from_user.id):
        await message.reply("⛔ Эта команда доступна только владельцу.")
        return

    async with get_async_session() as session:
        project_repo = ProjectRepository(session)
        projects = await project_repo.get_all_active()

        if not projects:
            await message.reply("📭 Нет активных проектов.")
            return

        lines = ["<b>Активные проекты:</b>\n"]
        for p in projects:
            deadline_str = p.deadline_date.strftime("%d.%m.%Y")
            lines.append(
                f"• <code>{p.project_code}</code> | дедлайн {deadline_str} | "
                f"chat_id {p.chat_id} | state {p.state.value}"
            )

        await message.reply("\n".join(lines))


# === /employees ===
@router.message(Command("employees"))
async def cmd_employees(message: Message) -> None:
    """Показывает список сотрудников."""
    if not message.from_user or not is_owner(message.from_user.id):
        await message.reply("⛔ Эта команда доступна только владельцу.")
        return

    async with get_async_session() as session:
        employee_repo = EmployeeRepository(session)
        employees = await employee_repo.get_all()

        if not employees:
            await message.reply("📭 Нет сотрудников.")
            return

        lines = ["<b>Сотрудники:</b>\n"]
        for e in employees:
            name = e.name or "—"
            active = "✅" if e.is_active else "❌"
            lines.append(f"• <code>{e.user_id}</code> | {name} | {active}")

        await message.reply("\n".join(lines))


# === /addemployee ===
@router.message(Command("addemployee"))
async def cmd_addemployee(message: Message, command: CommandObject) -> None:
    """Добавляет сотрудника."""
    if not message.from_user or not is_owner(message.from_user.id):
        await message.reply("⛔ Эта команда доступна только владельцу.")
        return

    if not command.args:
        await message.reply(
            "❌ Использование: /addemployee &lt;user_id&gt; [name]\n"
            "Пример: /addemployee 123456789 Иван Иванов"
        )
        return

    parts = command.args.split(maxsplit=1)
    try:
        user_id = int(parts[0])
    except ValueError:
        await message.reply("❌ user_id должен быть числом.")
        return

    name = parts[1] if len(parts) > 1 else None

    async with get_async_session() as session:
        employee_repo = EmployeeRepository(session)
        employee = await employee_repo.add_or_update(user_id, name)
        name_str = employee.name or "без имени"
        await message.reply(f"✅ Сотрудник добавлен: {user_id} ({name_str})")


# === /removeemployee ===
@router.message(Command("removeemployee"))
async def cmd_removeemployee(message: Message, command: CommandObject) -> None:
    """Деактивирует сотрудника."""
    if not message.from_user or not is_owner(message.from_user.id):
        await message.reply("⛔ Эта команда доступна только владельцу.")
        return

    if not command.args:
        await message.reply("❌ Использование: /removeemployee &lt;user_id&gt;")
        return

    try:
        user_id = int(command.args.strip())
    except ValueError:
        await message.reply("❌ user_id должен быть числом.")
        return

    async with get_async_session() as session:
        employee_repo = EmployeeRepository(session)
        success = await employee_repo.deactivate(user_id)

        if success:
            await message.reply(f"✅ Сотрудник {user_id} деактивирован.")
        else:
            await message.reply(f"❌ Сотрудник {user_id} не найден.")


# === /deadlines ===
@router.message(Command("deadlines"))
async def cmd_deadlines(message: Message) -> None:
    """Показывает ближайшие дедлайны (до 7 дней)."""
    if not message.from_user or not is_owner(message.from_user.id):
        await message.reply("⛔ Эта команда доступна только владельцу.")
        return

    async with get_async_session() as session:
        project_repo = ProjectRepository(session)
        projects = await project_repo.get_projects_with_upcoming_deadline(days_ahead=7)

        if not projects:
            await message.reply("📭 Нет проектов с дедлайном в ближайшие 7 дней.")
            return

        today = date.today()
        lines = ["<b>⏰ Ближайшие дедлайны:</b>\n"]

        for p in projects:
            days_left = (p.deadline_date - today).days
            deadline_str = p.deadline_date.strftime("%d.%m.%Y")
            emoji = "🔴" if days_left <= 2 else "🟡" if days_left <= 5 else "🟢"
            lines.append(
                f"{emoji} <code>{p.project_code}</code> — {deadline_str} "
                f"(осталось {days_left} дн.)"
            )

        await message.reply("\n".join(lines))


# === /stats ===
@router.message(Command("stats"))
async def cmd_stats(message: Message, command: CommandObject) -> None:
    """Показывает общую статистику по всем проектам."""
    if not message.from_user or not is_owner(message.from_user.id):
        await message.reply("⛔ Эта команда доступна только владельцу.")
        return

    # Парсим период
    periods = None
    if command.args:
        period = command.args.strip().lower()
        if period in ("week", "month", "quarter"):
            periods = [period]
        else:
            await message.reply("❌ Допустимые периоды: week, month, quarter")
            return

    await message.reply("⏳ Собираю статистику...")

    try:
        metrics = await MetricsService.get_global_metrics(periods)

        if not metrics:
            await message.reply("📭 Нет данных для отчёта.")
            return

        # Формируем текст
        text_parts = ["<b>📊 Общая статистика</b>\n"]

        for m in metrics:
            period_name = {"week": "Неделя", "month": "Месяц", "quarter": "Квартал"}
            text_parts.append(f"\n<b>{period_name.get(m.period, m.period)}:</b>")
            text_parts.append(f"• Всего сообщений: {m.total_messages}")

            if m.avg_response_time_sec:
                avg_min = int(m.avg_response_time_sec // 60)
                text_parts.append(f"• Среднее время ответа: {avg_min} мин")
            else:
                text_parts.append("• Среднее время ответа: —")

            if m.projects_stats:
                text_parts.append("\n<b>По проектам:</b>")
                for ps in m.projects_stats[:10]:  # Топ-10
                    avg = ps.get("avg_response_time_sec")
                    avg_str = f"{int(avg // 60)} мин" if avg else "—"
                    text_parts.append(
                        f"  • {ps['project_code']}: {ps['responses_count']} ответов, "
                        f"avg {avg_str}"
                    )

        # OpenAI резюме
        openai_service = OpenAIService()
        if openai_service.is_enabled:
            summary = await openai_service.generate_global_summary(metrics)
            if summary:
                text_parts.append(f"\n<b>🤖 AI-резюме:</b>\n{summary}")

        await message.reply("\n".join(text_parts))

        # CSV-файл
        csv_content = CSVGenerator.generate_global_stats_csv(metrics)
        csv_file = BufferedInputFile(
            csv_content.encode("utf-8-sig"),
            filename="stats.csv",
        )
        await message.answer_document(csv_file, caption="📎 Детальная статистика")

    except Exception as e:
        logger.exception(f"Ошибка при формировании статистики: {e}")
        await message.reply(f"❌ Ошибка: {e}")


# === /report ===
@router.message(Command("report"))
async def cmd_report(message: Message, command: CommandObject) -> None:
    """Показывает отчёт по конкретному проекту."""
    if not message.from_user or not is_owner(message.from_user.id):
        await message.reply("⛔ Эта команда доступна только владельцу.")
        return

    if not command.args:
        await message.reply(
            "❌ Использование: /report &lt;project_code&gt; [week|month|quarter]"
        )
        return

    parts = command.args.split()
    project_code = parts[0].lower()

    periods = None
    if len(parts) > 1:
        period = parts[1].lower()
        if period in ("week", "month", "quarter"):
            periods = [period]
        else:
            await message.reply("❌ Допустимые периоды: week, month, quarter")
            return

    await message.reply(f"⏳ Формирую отчёт по {project_code}...")

    try:
        metrics = await MetricsService.get_project_metrics(project_code, periods)

        if not metrics:
            await message.reply(f"❌ Проект {project_code} не найден.")
            return

        # Формируем текст
        text_parts = [f"<b>📋 Отчёт по проекту {project_code}</b>\n"]

        # Общая информация
        first_m = metrics[0]
        text_parts.append(
            f"📅 Дедлайн: {first_m.deadline_date.strftime('%d.%m.%Y')}\n"
            f"📌 Статус: {first_m.project_state}"
        )

        period_name = {"week": "Неделя", "month": "Месяц", "quarter": "Квартал"}

        for m in metrics:
            text_parts.append(f"\n<b>{period_name.get(m.period, m.period)}:</b>")
            text_parts.append(f"• Всего сообщений: {m.total_messages}")
            text_parts.append(f"  • От пользователей: {m.user_messages}")
            text_parts.append(f"  • От сотрудников: {m.employee_messages}")

            if m.avg_response_time_sec:
                avg_min = int(m.avg_response_time_sec // 60)
                text_parts.append(f"• Среднее время ответа: {avg_min} мин")
            else:
                text_parts.append("• Среднее время ответа: —")

            if m.min_response_time_sec is not None:
                min_name = await MetricsService.get_employee_name(m.min_response_user_id)
                min_name = min_name or str(m.min_response_user_id)
                text_parts.append(
                    f"• Мин. время: {m.min_response_time_sec // 60} мин ({min_name})"
                )

            if m.max_response_time_sec is not None:
                max_name = await MetricsService.get_employee_name(m.max_response_user_id)
                max_name = max_name or str(m.max_response_user_id)
                text_parts.append(
                    f"• Макс. время: {m.max_response_time_sec // 60} мин ({max_name})"
                )

        # OpenAI резюме
        openai_service = OpenAIService()
        if openai_service.is_enabled:
            summary = await openai_service.generate_project_summary(metrics)
            if summary:
                text_parts.append(f"\n<b>🤖 AI-резюме:</b>\n{summary}")

        await message.reply("\n".join(text_parts))

        # CSV-файл
        csv_content = CSVGenerator.generate_project_report_csv(metrics)
        csv_file = BufferedInputFile(
            csv_content.encode("utf-8-sig"),
            filename=f"report_{project_code}.csv",
        )
        await message.answer_document(csv_file, caption=f"📎 Отчёт {project_code}")

    except Exception as e:
        logger.exception(f"Ошибка при формировании отчёта: {e}")
        await message.reply(f"❌ Ошибка: {e}")



@router.message(Command("runjob"))
async def cmd_runjob(message: Message, command: CommandObject) -> None:
    from src.scheduler.scheduler import (
    check_sla_breaches,
    check_inactivity,
    send_deadline_reminders,
    check_monday_activity,
    )
    if not message.from_user or not is_owner(message.from_user.id):
        await message.reply("⛔ Эта команда доступна только владельцу.")
        return

    job = (command.args or "").strip().lower()
    if job not in {"sla", "inactivity", "deadlines", "monday"}:
        await message.reply(
            "❌ Использование: /runjob sla|inactivity|deadlines|monday"
        )
        return

    await message.reply(f"▶️ Запускаю job: {job}")

    if job == "sla":
        await check_sla_breaches(message.bot)
    elif job == "inactivity":
        await check_inactivity(message.bot)
    elif job == "deadlines":
        await send_deadline_reminders(message.bot)
    elif job == "monday":
        await check_monday_activity(message.bot)

    await message.reply(f"✅ Job {job} выполнен")
