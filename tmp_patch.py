import pathlib
p=pathlib.Path('src/bot/handlers/messages.py')
text=p.read_text(encoding='utf-8')
old = '''message.new_chat_members or message.left_chat_member:
        return

    # Обрабатываем сообщение
    try:
        await MessageProcessor.process_message(message)

        # Обработка state-machine согласования выполняется в MessageProcessor

    except Exception as e:
        logger.exception(f"Ошибка обработки сообщения: {e}")


async def _check_agreement_confirmation(message: Message) -> None:
    """
    Проверяет, является ли сообщение подтверждением согласования.

    Условие: сообщение от USER содержит "согласовано" и является
    ответом на сообщение с agreement_message_id.
    """
    if not message.text:
        return

    settings = get_settings()
'''
new = '''message.new_chat_members:
        async with get_async_session() as session:
            project_repo = ProjectRepository(session)
            project = await project_repo.get_by_chat_id(message.chat.id)
            if not project and message.chat.title:
                parsed = ProjectParser.parse(message.chat.title)
                if parsed:
                    project, _ = await project_repo.upsert(
                        project_code=parsed.project_code,
                        chat_id=message.chat.id,
                        title=message.chat.title,
                        deadline_date=parsed.deadline_date,
                    )
            if project:
                for user in message.new_chat_members:
                    try:
                        await MessageProcessor._store_client(session, project, user, message.chat.id)
                    except Exception:
                        logger.exception("Не удалось сохранить клиента при добавлении в чат")
        return

    if message.left_chat_member:
        return

    # Обрабатываем сообщение
    try:
        await MessageProcessor.process_message(message)

        # Обработка state-machine согласования выполняется в MessageProcessor

    except Exception as e:
        logger.exception(f"Ошибка обработки сообщения: {e}")


async def _check_agreement_confirmation(message: Message) -> None:
    """
    Проверяет, является ли сообщение подтверждением согласования.

    Условие: сообщение от USER содержит "согласовано" и является
    ответом на сообщение с agreement_message_id.
    """
    if not message.text:
        return

    settings = get_settings()
'''
if old not in text:
    raise SystemExit('pattern not found')
text=text.replace(old,new,1)
p.write_text(text, encoding='utf-8')
