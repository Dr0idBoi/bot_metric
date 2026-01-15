"""Pytest fixtures для тестов."""

import asyncio
import os
from datetime import date, datetime, timezone
from typing import AsyncGenerator

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from src.db.base import Base
from src.db.models import Employee, Message, Project, Request, ResponseEvent

# Устанавливаем тестовые переменные окружения ДО импорта config
os.environ.setdefault("BOT_TOKEN", "test_token")
os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///:memory:")
os.environ.setdefault("OWNER_TG_ID", "123456789")
os.environ.setdefault("TIMEZONE", "Europe/Moscow")


@pytest.fixture(scope="session")
def event_loop():
    """Создаёт event loop для тестов."""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


@pytest_asyncio.fixture
async def async_session() -> AsyncGenerator[AsyncSession, None]:
    """Создаёт тестовую сессию БД."""
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        echo=False,
    )

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async_session_factory = async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )

    async with async_session_factory() as session:
        yield session

    await engine.dispose()


@pytest_asyncio.fixture
async def sample_project(async_session: AsyncSession) -> Project:
    """Создаёт тестовый проект."""
    project = Project(
        project_code="c-1234",
        chat_id=-1001234567890,
        title="c-1234 до 25.06",
        deadline_date=date(2025, 6, 25),
    )
    async_session.add(project)
    await async_session.commit()
    await async_session.refresh(project)
    return project


@pytest_asyncio.fixture
async def sample_employee(async_session: AsyncSession) -> Employee:
    """Создаёт тестового сотрудника."""
    employee = Employee(
        user_id=111111111,
        name="Иван Тестов",
        is_active=True,
    )
    async_session.add(employee)
    await async_session.commit()
    await async_session.refresh(employee)
    return employee


