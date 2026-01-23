# -*- coding: utf-8 -*-
from pathlib import Path

p = Path('src/services/message_processor.py')
text = p.read_text(encoding='utf-8')
marker = '        # 2)'
start = text.index(marker)
new_block = """        # 2) Клиент ответил/написал после шаблона — обрабатываем подтверждение
        if role == MessageRole.USER:
            if project.state == ProjectState.CLOSED:
                logger.debug(\"Проект закрыт, ответы клиента игнорируются\")
                return

            if project.agreement_message_id:
                if replied_to_message_id:
                    logger.debug(
                        f\"Клиент ответил на сообщение {replied_to_message_id}, шаблон: {project.agreement_message_id}\"
                    )
                    if replied_to_message_id != project.agreement_message_id:
                        logger.debug(\"Ответ не на шаблон, пропускаем\")
                        return
                else:
                    if project.agreement_sent_at and message_date < project.agreement_sent_at:
                        logger.debug(\"Сообщение пришло до отправки шаблона, пропускаем\")
                        return
            else:
                logger.debug(
                    f\"Для проекта {project.project_code} нет зафиксированного шаблона, но пришло сообщение от клиента; проверяем по тексту.\"
                )

            if settings.agreement_confirm_pattern.search(text):
                logger.debug(f\"Обнаружено подтверждение согласования в сообщении {message_id}\")

                if project.state == ProjectState.AGREED:
                    logger.info(f\"Проект {project.project_code} уже в состоянии AGREED, пропускаем\")
                    return

                await project_repo.set_agreed(project.id, message_id, message_date)
                logger.info(
                    f\"Проект {project.project_code}: клиент подтвердил согласование (message_id={message_id})\"
                )
                from src.services.notifications import NotificationService
                from src.bot.bot import create_bot

                bot = create_bot()
                notif = NotificationService(bot)
                await notif.notify_admin_action(
                    project,
                    \"✓ Клиент подтвердил согласование. Пожалуйста, отправьте ему ссылку на цифровую подпись/подписание документов.\",
                )
                project.state = ProjectState.AGREED
                await notif.notify_state_changed(project)
                await bot.session.close()
                return

            if settings.close_confirm_pattern.search(text):
                logger.debug(f\"Обнаружено подтверждение закрытия в сообщении {message_id}\")

                if project.state == ProjectState.CLOSED:
                    logger.info(f\"Проект {project.project_code} уже в состоянии CLOSED, проверяем мониторинг\")
                    if not project.excluded_from_monitorинг:
                        logger.info(f\"Исключаем проект {project.project_code} из мониторинга\")
                        await project_repo.exclude_from_monitoring(project.id)
                        project.excluded_from_monitorинг = True

                        from src.services.notifications import NotificationService
                        from src.bot.bot import create_bot
                        bot = create_bot()
                        notif = NotificationService(bot)
                        await notif.notify_state_changed(project)
                        await bot.session.close()
                    return

                await project_repo.update_state(project.id, ProjectState.CLOSED)
                await project_repo.exclude_from_monitorинг(project.id)
                logger.info(
                    f\"Проект {project.project_code}: клиент подтвердил закрытие и исключен из мониторинга (message_id={message_id})\"
                )
                from src.services.notifications import NotificationService
                from src.bot.bot import create_bot

                bot = create_bot()
                notif = NotificationService(bot)
                project.state = ProjectState.CLOSED
                project.excluded_from_monitorинг = True
                await notif.notify_state_changed(project)
                await bot.session.close()
                return
"""
p.write_text(text[:start] + new_block, encoding='utf-8')
