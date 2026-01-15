"""Enums для моделей БД."""

from enum import Enum


class ProjectState(str, Enum):
    """Состояние проекта по согласованию ТЗ."""

    NOT_AGREED = "NOT_AGREED"  # Не согласовано
    IN_APPROVAL = "IN_APPROVAL"  # На согласовании
    AGREED = "AGREED"  # Согласовано


class MessageRole(str, Enum):
    """Роль отправителя сообщения."""

    USER = "USER"  # Пользователь (клиент)
    EMPLOYEE = "EMPLOYEE"  # Сотрудник
    OWNER = "OWNER"  # Владелец
    UNKNOWN = "UNKNOWN"  # Неизвестно


class ResponderRole(str, Enum):
    """Роль ответившего (для метрик)."""

    EMPLOYEE = "EMPLOYEE"
    OWNER = "OWNER"


class RequestStatus(str, Enum):
    """Статус запроса пользователя."""

    OPEN = "OPEN"  # Ожидает ответа
    CLOSED = "CLOSED"  # Закрыт (получен ответ)


class MessageType(str, Enum):
    """Тип сообщения в Telegram."""

    TEXT = "text"
    VOICE = "voice"
    VIDEO_MESSAGE = "video_message"
    AUDIO = "audio"
    PHOTO = "photo"
    VIDEO = "video"
    DOCUMENT = "document"
    OTHER = "other"


