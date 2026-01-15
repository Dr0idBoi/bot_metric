"""Тесты логики SLA-таймера."""

from datetime import datetime, timezone

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.enums import RequestStatus
from src.db.models import Project, Request
from src.db.repositories import RequestRepository


class TestSLATimer:
    """Тесты SLA-таймера (merge сообщений пользователя)."""

    @pytest_asyncio.fixture
    async def request_repo(self, async_session: AsyncSession) -> RequestRepository:
        """Создаёт репозиторий запросов."""
        return RequestRepository(async_session)

    @pytest.mark.asyncio
    async def test_create_open_request(
        self, request_repo: RequestRepository, sample_project: Project
    ):
        """Тест создания нового открытого запроса."""
        now = datetime.now(timezone.utc)

        request = await request_repo.create_open(
            project_id=sample_project.id,
            opened_at=now,
            last_user_message_id=100,
        )

        assert request.status == RequestStatus.OPEN
        assert request.merged_user_messages_count == 1
        assert request.last_user_message_id == 100

    @pytest.mark.asyncio
    async def test_update_open_request_merges_messages(
        self, request_repo: RequestRepository, sample_project: Project
    ):
        """Тест: повторное сообщение пользователя обновляет opened_at."""
        now = datetime.now(timezone.utc)

        # Создаём первый запрос
        request = await request_repo.create_open(
            project_id=sample_project.id,
            opened_at=now,
            last_user_message_id=100,
        )
        original_id = request.id

        # Пользователь пишет ещё раз
        later = datetime(2024, 1, 1, 12, 30, 0, tzinfo=timezone.utc)
        await request_repo.update_open_request(
            request_id=request.id,
            opened_at=later,
            last_user_message_id=101,
        )

        # Проверяем
        updated = await request_repo.get_open_request(sample_project.id)

        assert updated is not None
        assert updated.id == original_id
        assert updated.last_user_message_id == 101
        assert updated.merged_user_messages_count == 2

    @pytest.mark.asyncio
    async def test_close_request(
        self, request_repo: RequestRepository, sample_project: Project
    ):
        """Тест закрытия запроса."""
        now = datetime.now(timezone.utc)

        request = await request_repo.create_open(
            project_id=sample_project.id,
            opened_at=now,
            last_user_message_id=100,
        )

        # Сотрудник отвечает
        response_time = datetime(2024, 1, 1, 12, 30, 0, tzinfo=timezone.utc)
        await request_repo.close_request(request.id, response_time)

        # Проверяем, что открытого запроса больше нет
        open_request = await request_repo.get_open_request(sample_project.id)
        assert open_request is None

    @pytest.mark.asyncio
    async def test_multiple_user_messages_single_request(
        self, request_repo: RequestRepository, sample_project: Project, async_session
    ):
        """Тест: много сообщений пользователя = один запрос с merged_count."""
        now = datetime.now(timezone.utc)

        # Первое сообщение
        request = await request_repo.create_open(
            project_id=sample_project.id,
            opened_at=now,
            last_user_message_id=100,
        )

        # Ещё 4 сообщения
        for i in range(4):
            later = datetime(2024, 1, 1, 12, i + 1, 0, tzinfo=timezone.utc)
            await request_repo.update_open_request(
                request_id=request.id,
                opened_at=later,
                last_user_message_id=101 + i,
            )

        await async_session.commit()

        # Проверяем
        open_req = await request_repo.get_open_request(sample_project.id)
        assert open_req is not None
        assert open_req.merged_user_messages_count == 5
        assert open_req.last_user_message_id == 104


