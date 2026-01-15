"""Тесты state-machine согласования ТЗ."""

from datetime import datetime, timezone

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.enums import ProjectState
from src.db.models import Project
from src.db.repositories import ProjectRepository


class TestAgreementStateMachine:
    """Тесты переходов состояний согласования."""

    @pytest_asyncio.fixture
    async def project_repo(self, async_session: AsyncSession) -> ProjectRepository:
        """Создаёт репозиторий проектов."""
        return ProjectRepository(async_session)

    @pytest.mark.asyncio
    async def test_initial_state_not_agreed(self, sample_project: Project):
        """Тест: начальное состояние = NOT_AGREED."""
        assert sample_project.state == ProjectState.NOT_AGREED

    @pytest.mark.asyncio
    async def test_transition_to_in_approval(
        self, project_repo: ProjectRepository, sample_project: Project
    ):
        """Тест перехода NOT_AGREED -> IN_APPROVAL."""
        now = datetime.now(timezone.utc)

        await project_repo.set_agreement_link(
            project_id=sample_project.id,
            link="https://docs.google.com/document/d/123",
            message_id=999,
            sent_at=now,
        )

        # Получаем обновлённый проект
        updated = await project_repo.get_by_id(sample_project.id)

        assert updated is not None
        assert updated.state == ProjectState.IN_APPROVAL
        assert updated.agreement_link == "https://docs.google.com/document/d/123"
        assert updated.agreement_message_id == 999

    @pytest.mark.asyncio
    async def test_transition_to_agreed(
        self, project_repo: ProjectRepository, sample_project: Project
    ):
        """Тест перехода IN_APPROVAL -> AGREED."""
        now = datetime.now(timezone.utc)

        # Сначала переходим в IN_APPROVAL
        await project_repo.set_agreement_link(
            project_id=sample_project.id,
            link="https://figma.com/file/123",
            message_id=888,
            sent_at=now,
        )

        # Затем подтверждаем согласование
        await project_repo.set_agreed(
            project_id=sample_project.id,
            message_id=1000,
            agreed_at=now,
        )

        updated = await project_repo.get_by_id(sample_project.id)

        assert updated is not None
        assert updated.state == ProjectState.AGREED
        assert updated.agreed_message_id == 1000
        assert updated.agreed_at is not None

    @pytest.mark.asyncio
    async def test_new_link_resets_agreed(
        self, project_repo: ProjectRepository, sample_project: Project
    ):
        """Тест: новая ссылка сбрасывает agreed поля."""
        now = datetime.now(timezone.utc)

        # Полный цикл: NOT_AGREED -> IN_APPROVAL -> AGREED
        await project_repo.set_agreement_link(
            sample_project.id, "https://link1.com", 100, now
        )
        await project_repo.set_agreed(sample_project.id, 101, now)

        # Новая ссылка (например, новая версия ТЗ)
        await project_repo.set_agreement_link(
            sample_project.id, "https://link2.com", 200, now
        )

        updated = await project_repo.get_by_id(sample_project.id)

        assert updated is not None
        assert updated.state == ProjectState.IN_APPROVAL
        assert updated.agreement_link == "https://link2.com"
        assert updated.agreed_message_id is None
        assert updated.agreed_at is None


