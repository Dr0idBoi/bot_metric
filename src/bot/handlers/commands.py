"""Обработчики команд бота."""

import logging
from datetime import date, timedelta

from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandObject
from aiogram.types import BufferedInputFile, Message

from src.config import get_settings
from src.db.base import get_async_session
from src.db.enums import ProjectState
from src.db.repositories import EmployeeRepository, ProjectRepository
from src.services.csv_generator import CSVGenerator
from src.services.metrics import MetricsService
from src.services.openai_service import OpenAIService
from src.services.notifications import NotificationService

logger = logging.getLogger(__name__)
router = Router(name="commands")

ACCESS_DENIED_TEXT = "⛔ Эта команда доступна только администраторам."
OWNER_ONLY_TEXT = (
    "⛔ Только владелец может управлять списком администраторов."
)

HELP_TEXT = (
    "👋 Привет! Я бот мониторинга проектных групп.\n\n"
    "<b>Команды (для владельца и админов):</b>\n"
    "/whoami — показать ваш user_id\n"
    "/projects — список проектов\n"
    "/employees — список сотрудников\n"
    "/addemployee — добавить сотрудника\n"
    "/removeemployee — удалить сотрудника\n"
    "/addadmin — назначить администратора (только владелец)\n"
    "/removeadmin — снять администратора (только владелец)\n"
    "/project — вручную сменить статус проекта\n"
    "/excludeproject — исключить проект из мониторинга и закрыть\n"
    "/deadlines — ближайшие дедлайны\n"
    "/stats — общая статистика\n"
    "/report — отчёт по проекту\n\n"
    "<i>Добавьте меня в проектный чат с названием формата "
    "'c-XXXX до DD.MM' для начала мониторинга.</i>"
)


# === /help ===
@router.message(Command("help"))
async def cmd_help(message: Message) -> None:
    """Отправляет список доступных команд."""
    await message.reply(HELP_TEXT)


def is_owner(user_id: int) -> bool:
    """Проверяет, является ли пользователь владельцем."""
    settings = get_settings()
    return user_id == settings.owner_tg_id


async def ensure_owner_employee(session) -> None:
    """Гарантирует, что владелец отмечен как сотрудник и админ."""
    settings = get_settings()
    employee_repo = EmployeeRepository(session)
    await employee_repo.add_or_update(settings.owner_tg_id, is_admin=True)


async def has_admin_access(user_id: int, session) -> bool:
    """Проверяет, есть ли у пользователя права администратора."""
    settings = get_settings()
    if user_id == settings.owner_tg_id:
        await ensure_owner_employee(session)
        return True

    employee_repo = EmployeeRepository(session)
    return await employee_repo.is_admin(user_id)


# === /whoami ===
@router.message(Command("whoami"))
async def cmd_whoami(message: Message) -> None:
    """Показывает user_id пользователя."""
    user_id = message.from_user.id if message.from_user else 0
    await message.reply(f"Ваш user_id: <code>{user_id}</code>")


# === /projects ===
@router.message(Command("projects"))
async def cmd_projects(message: Message) -> None:
    """Показывает список активных проектов с клиентами."""
    if not message.from_user:
        return

    async with get_async_session() as session:
        if not await has_admin_access(message.from_user.id, session):
            await message.reply(ACCESS_DENIED_TEXT)
            return

        project_repo = ProjectRepository(session)
        projects = await project_repo.get_all_for_listing()

    if not projects:
        await message.reply("📭 Нет проектов.")
        return

    state_labels = {
        ProjectState.NOT_AGREED: "НЕ СОГЛАСОВАНО",
        ProjectState.AGREED: "СОГЛАСОВАНО",
        ProjectState.CLOSED: "ЗАКРЫТО",
    }

    settings = get_settings()
    bot = Bot(token=settings.bot_token)

    async def fmt(p):
        deadline_str = p.deadline_date.strftime("%d.%m.%Y")
        state_str = state_labels.get(p.state, p.state.value)

        clients_str = "—"
        try:
            async with get_async_session() as sess:
                employee_repo = EmployeeRepository(sess)
                project_repo = ProjectRepository(sess)

                employee_ids = await employee_repo.get_active_ids()
                employee_ids.add(settings.owner_tg_id)

                raw_clients = await project_repo.get_clients_in_project(p.chat_id)
                client_ids = {
                    c["user_id"] for c in raw_clients if c["user_id"] not in employee_ids
                }

                # Добавляем клиентов, зафиксированных в поле projects.clients
                if p.clients:
                    try:
                        import json

                        stored = json.loads(p.clients)
                        for item in stored:
                            uid = item.get("user_id")
                            if uid and uid not in employee_ids:
                                client_ids.add(uid)
                    except Exception:
                        logger.warning(f"Не удалось распарсить clients у {p.project_code}")

            clients: list[str] = []
            for uid in client_ids:
                try:
                    member = await bot.get_chat_member(p.chat_id, uid)
                    user = member.user
                    if user.is_bot:
                        continue
                    username = f"@{user.username}" if user.username else None
                    fullname = " ".join(
                        part for part in [user.first_name, user.last_name] if part
                    )
                    display = username or fullname or str(uid)
                    clients.append(display)
                except Exception as e:
                    logger.warning(
                        f"Не удалось получить клиента {uid} для проекта {p.project_code}: {e}"
                    )

            if clients:
                clients_str = ", ".join(sorted(set(clients)))
        except Exception as e:
            logger.error(f"Ошибка получения клиентов для проекта {p.project_code}: {e}")

        return (
            f"• <code>{p.project_code}</code> | дедлайн {deadline_str} | chat_id {p.chat_id} | "
            f"{state_str} | Клиенты: {clients_str}"
        )

    active = [p for p in projects if p.state == ProjectState.AGREED]
    not_agreed = [p for p in projects if p.state == ProjectState.NOT_AGREED]
    closed = [p for p in projects if p.state == ProjectState.CLOSED]

    lines: list[str] = []
    if active:
        lines.append("<b>Активные проекты:</b>")
        for p in sorted(active, key=lambda x: x.deadline_date):
            lines.append(await fmt(p))
        lines.append("")  # spacer

    if not_agreed:
        lines.append("<b>Несогласованные проекты:</b>")
        for p in sorted(not_agreed, key=lambda x: x.deadline_date):
            lines.append(await fmt(p))
        lines.append("")

    if closed:
        lines.append("<b>Закрытые проекты:</b>")
        for p in sorted(closed, key=lambda x: x.deadline_date):
            lines.append(await fmt(p))

    await message.reply("\n".join(line for line in lines if line != ""))
    await bot.session.close()


# === /employees ===
@router.message(Command("employees"))
async def cmd_employees(message: Message) -> None:
    """Показывает список сотрудников."""
    if not message.from_user:
        return

    async with get_async_session() as session:
        if not await has_admin_access(message.from_user.id, session):
            await message.reply(ACCESS_DENIED_TEXT)
            return

        employee_repo = EmployeeRepository(session)
        employees = await employee_repo.get_all()

        if not employees:
            await message.reply("📭 Нет сотрудников.")
            return

        lines = ["<b>Сотрудники:</b>\n"]
        for e in employees:
            name = e.name or "—"
            active = "✅" if e.is_active else "❌"
            admin_mark = " ⭐️" if e.is_admin else ""
            lines.append(f"• <code>{e.user_id}</code> | {name} | {active}{admin_mark}")

        await message.reply("\n".join(lines))


# === /addemployee ===
@router.message(Command("addemployee"))
async def cmd_addemployee(message: Message, command: CommandObject) -> None:
    """Добавляет сотрудника."""
    if not message.from_user:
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
        if not await has_admin_access(message.from_user.id, session):
            await message.reply(ACCESS_DENIED_TEXT)
            return

        employee_repo = EmployeeRepository(session)
        employee = await employee_repo.add_or_update(user_id, name)
        name_str = employee.name or "без имени"
        await message.reply(f"✅ Сотрудник добавлен: {user_id} ({name_str})")


# === /removeemployee ===
@router.message(Command("removeemployee"))
async def cmd_removeemployee(message: Message, command: CommandObject) -> None:
    """Деактивирует сотрудника."""
    if not message.from_user:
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
        if not await has_admin_access(message.from_user.id, session):
            await message.reply(ACCESS_DENIED_TEXT)
            return

        employee_repo = EmployeeRepository(session)
        success = await employee_repo.deactivate(user_id)

        if success:
            await message.reply(f"✅ Сотрудник {user_id} деактивирован.")
        else:
            await message.reply(f"❌ Сотрудник {user_id} не найден.")


# === /project ===
@router.message(Command("project"))
async def cmd_project_state(message: Message, command: CommandObject) -> None:
    """Ручное обновление статуса проекта: /project <id|code> <state>."""
    if not message.from_user:
        return

    if not command.args:
        await message.reply(
            "❌ Использование: /project &lt;project_id|project_code&gt; &lt;state&gt;\n"
            "state: NOT_AGREED | IN_APPROVAL | AGREED | CLOSED"
        )
        return

    parts = command.args.split(maxsplit=1)
    if len(parts) < 2:
        await message.reply("❌ Укажите state. Пример: /project c-1234 AGREED")
        return

    target, state_str = parts[0], parts[1].strip().lower()

    state_aliases = {
        "not_agreed": ProjectState.NOT_AGREED,
        "несогласовано": ProjectState.NOT_AGREED,
        "not": ProjectState.NOT_AGREED,
        "agreed": ProjectState.AGREED,
        "согласовано": ProjectState.AGREED,
        "closed": ProjectState.CLOSED,
        "закрыто": ProjectState.CLOSED,
    }
    state = state_aliases.get(state_str)
    if not state:
        await message.reply("❌ Неверный state. Допустимые: NOT_AGREED, AGREED, CLOSED")
        return

    async with get_async_session() as session:
        if not await has_admin_access(message.from_user.id, session):
            await message.reply(ACCESS_DENIED_TEXT)
            return

        project_repo = ProjectRepository(session)
        project = None

        if target.lstrip("-").isdigit():
            numeric_target = int(target)
            project = await project_repo.get_by_id(numeric_target)
            if not project:
                project = await project_repo.get_by_chat_id(numeric_target)

        if not project:
            project = await project_repo.get_by_code(target.lower())

        if not project:
            await message.reply("❌ Проект не найден.")
            return

        await project_repo.update_state(project.id, state)
        project.state = state
        
        # Если проект закрывается, исключаем его из мониторинга
        if state == ProjectState.CLOSED:
            await project_repo.exclude_from_monitoring(project.id)
            project.excluded_from_monitoring = True
            reply_text = (
                f"✅ Статус проекта {project.project_code} обновлён на {state.name}. "
                f"Проект исключен из мониторинга."
            )
        else:
            await project_repo.include_in_monitoring(project.id)
            project.excluded_from_monitoring = False
            reply_text = f"✅ Статус проекта {project.project_code} обновлён на {state.name}."

        await message.reply(reply_text)

        notification_service = NotificationService(message.bot)
        await notification_service.notify_state_changed(project)


# === /excludeproject ===
@router.message(Command("excludeproject"))
async def cmd_exclude_project(message: Message, command: CommandObject) -> None:
    """Исключить проект из мониторинга и перевести в CLOSED: /excludeproject <id|code>"""
    if not message.from_user:
        return

    if not command.args:
        await message.reply("❌ Использование: /excludeproject &lt;project_id|project_code&gt;")
        return

    target = command.args.strip()

    async with get_async_session() as session:
        if not await has_admin_access(message.from_user.id, session):
            await message.reply(ACCESS_DENIED_TEXT)
            return

        project_repo = ProjectRepository(session)
        project = None
        if target.lstrip("-").isdigit():
            num = int(target)
            project = await project_repo.get_by_id(num) or await project_repo.get_by_chat_id(num)
        if not project:
            project = await project_repo.get_by_code(target.lower())
        if not project:
            await message.reply("❌ Проект не найден.")
            return

        await project_repo.update_state(project.id, ProjectState.CLOSED)
        await project_repo.exclude_from_monitoring(project.id)
        project.state = ProjectState.CLOSED
        project.excluded_from_monitoring = True

        notification_service = NotificationService(message.bot)
        await notification_service.notify_state_changed(project)

    await message.reply(f"✅ Проект {project.project_code} исключён из мониторинга и закрыт.")


# === /addadmin ===
@router.message(Command("addadmin"))
async def cmd_addadmin(message: Message, command: CommandObject) -> None:
    """Назначает пользователя администратором (только владелец)."""
    if not message.from_user:
        return

    if not is_owner(message.from_user.id):
        await message.reply(OWNER_ONLY_TEXT)
        return

    if not command.args:
        await message.reply(
            "❌ Использование: /addadmin &lt;user_id&gt; [name]\n"
            "Пример: /addadmin 123456789 Иван Иванов"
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
        await ensure_owner_employee(session)
        employee_repo = EmployeeRepository(session)
        admin = await employee_repo.add_or_update(user_id, name, is_admin=True)
        name_str = admin.name or "без имени"
        await message.reply(f"✅ Админ добавлен: {user_id} ({name_str})")


# === /removeadmin ===
@router.message(Command("removeadmin"))
async def cmd_removeadmin(message: Message, command: CommandObject) -> None:
    """Снимает права администратора (только владелец)."""
    if not message.from_user:
        return

    settings = get_settings()
    if not is_owner(message.from_user.id):
        await message.reply(OWNER_ONLY_TEXT)
        return

    if not command.args:
        await message.reply("❌ Использование: /removeadmin &lt;user_id&gt;")
        return

    try:
        user_id = int(command.args.strip())
    except ValueError:
        await message.reply("❌ user_id должен быть числом.")
        return

    if user_id == settings.owner_tg_id:
        await message.reply("❌ Нельзя снять права с владельца.")
        return

    async with get_async_session() as session:
        employee_repo = EmployeeRepository(session)
        updated = await employee_repo.set_admin_status(user_id, False)

        if updated:
            await message.reply(f"✅ Права администратора сняты: {user_id}.")
        else:
            await message.reply(f"❌ Администратор {user_id} не найден.")


# === /deadlines ===
@router.message(Command("deadlines"))
async def cmd_deadlines(message: Message) -> None:
    """Показывает ближайшие дедлайны (до 7 дней)."""
    if not message.from_user:
        return

    async with get_async_session() as session:
        if not await has_admin_access(message.from_user.id, session):
            await message.reply(ACCESS_DENIED_TEXT)
            return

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
    if not message.from_user:
        return

    async with get_async_session() as session:
        if not await has_admin_access(message.from_user.id, session):
            await message.reply(ACCESS_DENIED_TEXT)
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
    if not message.from_user:
        return

    async with get_async_session() as session:
        if not await has_admin_access(message.from_user.id, session):
            await message.reply(ACCESS_DENIED_TEXT)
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



# === /exclude ===
@router.message(Command("exclude"))
async def cmd_exclude(message: Message, command: CommandObject) -> None:
    """Исключает проект из мониторинга."""
    if not message.from_user:
        return

    if not command.args:
        await message.reply(
            "❌ Использование: /exclude &lt;project_id|project_code&gt;\n"
            "Пример: /exclude c-1234"
        )
        return

    target = command.args.strip()

    async with get_async_session() as session:
        if not await has_admin_access(message.from_user.id, session):
            await message.reply(ACCESS_DENIED_TEXT)
            return

        project_repo = ProjectRepository(session)
        project = None

        if target.lstrip("-").isdigit():
            numeric_target = int(target)
            project = await project_repo.get_by_id(numeric_target)
            if not project:
                project = await project_repo.get_by_chat_id(numeric_target)

        if not project:
            project = await project_repo.get_by_code(target.lower())

        if not project:
            await message.reply("❌ Проект не найден.")
            return

        if project.excluded_from_monitoring:
            await message.reply(f"ℹ️ Проект {project.project_code} уже исключен из мониторинга.")
            return

        await project_repo.exclude_from_monitoring(project.id)
        
        # Если проект закрыт, просто сообщаем об исключении
        if project.state == ProjectState.CLOSED:
            await message.reply(f"✅ Проект {project.project_code} исключен из мониторинга.")
        else:
            # Если проект не закрыт, переводим его в состояние CLOSED и исключаем из мониторинга
            await project_repo.update_state(project.id, ProjectState.CLOSED)
            project.state = ProjectState.CLOSED
            project.excluded_from_monitoring = True
            
            notification_service = NotificationService(message.bot)
            await notification_service.notify_state_changed(project)
            
            await message.reply(
                f"✅ Проект {project.project_code} переведен в статус CLOSED и исключен из мониторинга."
            )


# === /include ===
@router.message(Command("include"))
async def cmd_include(message: Message, command: CommandObject) -> None:
    """Включает проект в мониторинг."""
    if not message.from_user:
        return

    if not command.args:
        await message.reply(
            "❌ Использование: /include &lt;project_id|project_code&gt;\n"
            "Пример: /include c-1234"
        )
        return

    target = command.args.strip()

    async with get_async_session() as session:
        if not await has_admin_access(message.from_user.id, session):
            await message.reply(ACCESS_DENIED_TEXT)
            return

        project_repo = ProjectRepository(session)
        project = None

        if target.lstrip("-").isdigit():
            numeric_target = int(target)
            project = await project_repo.get_by_id(numeric_target)
            if not project:
                project = await project_repo.get_by_chat_id(numeric_target)

        if not project:
            project = await project_repo.get_by_code(target.lower())

        if not project:
            await message.reply("❌ Проект не найден.")
            return

        if not project.excluded_from_monitoring:
            await message.reply(f"ℹ️ Проект {project.project_code} уже включен в мониторинг.")
            return

        await project_repo.include_in_monitoring(project.id)
        project.excluded_from_monitoring = False
        
        await message.reply(f"✅ Проект {project.project_code} включен в мониторинг.")


# === /runjob ===
@router.message(Command("runjob"))
async def cmd_runjob(message: Message, command: CommandObject) -> None:
    from src.scheduler.scheduler import (
        check_sla_breaches,
        check_inactivity,
        send_deadline_reminders,
        check_monday_activity,
    )
    if not message.from_user:
        return

    async with get_async_session() as session:
        if not await has_admin_access(message.from_user.id, session):
            await message.reply(ACCESS_DENIED_TEXT)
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
