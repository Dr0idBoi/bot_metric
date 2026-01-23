"""SQLAlchemy модели для Telegram-бота мониторинга проектов."""

from datetime import date, datetime
from typing import Optional

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.db.base import Base
from src.db.enums import (
    MessageRole,
    MessageType,
    ProjectState,
    RequestStatus,
    ResponderRole,
)


class Project(Base):
    """
    Проект = проектный чат в Telegram.

    Создаётся автоматически при добавлении бота в чат или при первом сообщении,
    если название чата соответствует формату "c-XXXX до DD.MM".
    """

    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_code: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    chat_id: Mapped[int] = mapped_column(BigInteger, unique=True, nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    deadline_date: Mapped[date] = mapped_column(Date, nullable=False)
    state: Mapped[ProjectState] = mapped_column(
        Enum(ProjectState), default=ProjectState.NOT_AGREED, nullable=False
    )
    last_message_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # Поля для согласования
    agreement_link: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    agreement_message_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    agreement_sent_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    agreed_message_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    agreed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    
    # Список клиентов (JSON array с user_id и username)
    clients: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    
    # Флаг исключения из мониторинга
    excluded_from_monitoring: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # Timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    # Relationships
    messages: Mapped[list["Message"]] = relationship(
        "Message", back_populates="project", cascade="all, delete-orphan"
    )
    requests: Mapped[list["Request"]] = relationship(
        "Request", back_populates="project", cascade="all, delete-orphan"
    )
    response_events: Mapped[list["ResponseEvent"]] = relationship(
        "ResponseEvent", back_populates="project", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<Project {self.project_code} chat_id={self.chat_id}>"


class Employee(Base):
    """
    Сотрудник.

    Управляется командами /addemployee, /removeemployee.
    """

    __tablename__ = "employees"

    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    def __repr__(self) -> str:
        return f"<Employee {self.user_id} name={self.name}>"


class Message(Base):
    """
    Сообщение в проектном чате.

    Хранит метаданные для аналитики и state-machine согласования.
    """

    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    chat_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    message_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    from_user_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    from_role: Mapped[MessageRole] = mapped_column(
        Enum(MessageRole), default=MessageRole.UNKNOWN, nullable=False
    )
    date_ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    type: Mapped[MessageType] = mapped_column(
        Enum(MessageType), default=MessageType.OTHER, nullable=False
    )
    reply_to_message_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    has_text: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    text_excerpt: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)

    # Relationships
    project: Mapped["Project"] = relationship("Project", back_populates="messages")

    def __repr__(self) -> str:
        return f"<Message {self.id} chat={self.chat_id} msg_id={self.message_id}>"


class Request(Base):
    """
    Запрос пользователя (ожидание ответа).

    В каждом проекте может быть максимум 1 OPEN request.
    При повторных сообщениях пользователя до ответа — обновляется opened_at.
    """

    __tablename__ = "requests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[RequestStatus] = mapped_column(
        Enum(RequestStatus), default=RequestStatus.OPEN, nullable=False
    )
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_user_message_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    merged_user_messages_count: Mapped[int] = mapped_column(
        Integer, default=1, nullable=False
    )
    closed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # Relationships
    project: Mapped["Project"] = relationship("Project", back_populates="requests")
    response_events: Mapped[list["ResponseEvent"]] = relationship(
        "ResponseEvent", back_populates="request", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<Request {self.id} project={self.project_id} status={self.status}>"


class ResponseEvent(Base):
    """
    Событие ответа на запрос пользователя.

    Фиксирует время ответа и роль ответившего (для метрик).
    """

    __tablename__ = "response_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    request_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("requests.id", ondelete="CASCADE"), nullable=False
    )
    responder_user_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    responder_role: Mapped[ResponderRole] = mapped_column(
        Enum(ResponderRole), nullable=False
    )
    response_message_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    response_time_sec: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    # Relationships
    project: Mapped["Project"] = relationship("Project", back_populates="response_events")
    request: Mapped["Request"] = relationship("Request", back_populates="response_events")

    def __repr__(self) -> str:
        return f"<ResponseEvent {self.id} request={self.request_id} time={self.response_time_sec}s>"
