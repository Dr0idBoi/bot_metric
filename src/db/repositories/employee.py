"""Репозиторий для работы с сотрудниками."""

from typing import Optional, Sequence

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models import Employee


class EmployeeRepository:
    """Репозиторий сотрудников."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_by_id(self, user_id: int) -> Optional[Employee]:
        """Получить сотрудника по user_id."""
        result = await self.session.execute(
            select(Employee).where(Employee.user_id == user_id)
        )
        return result.scalar_one_or_none()

    async def is_employee(self, user_id: int) -> bool:
        """Проверить, является ли пользователь активным сотрудником."""
        employee = await self.get_by_id(user_id)
        return employee is not None and employee.is_active

    async def get_all(self) -> Sequence[Employee]:
        """Получить всех сотрудников."""
        result = await self.session.execute(
            select(Employee).order_by(Employee.user_id)
        )
        return result.scalars().all()

    async def get_active(self) -> Sequence[Employee]:
        """Получить всех активных сотрудников."""
        result = await self.session.execute(
            select(Employee)
            .where(Employee.is_active.is_(True))
            .order_by(Employee.user_id)
        )
        return result.scalars().all()

    async def get_active_ids(self) -> set[int]:
        """Получить set ID активных сотрудников."""
        employees = await self.get_active()
        return {e.user_id for e in employees}

    async def add_or_update(
        self, user_id: int, name: Optional[str] = None
    ) -> Employee:
        """Добавить или обновить сотрудника."""
        existing = await self.get_by_id(user_id)
        if existing:
            existing.is_active = True
            if name:
                existing.name = name
            await self.session.flush()
            return existing
        else:
            employee = Employee(user_id=user_id, name=name, is_active=True)
            self.session.add(employee)
            await self.session.flush()
            return employee

    async def deactivate(self, user_id: int) -> bool:
        """Деактивировать сотрудника (soft-delete)."""
        result = await self.session.execute(
            update(Employee)
            .where(Employee.user_id == user_id)
            .values(is_active=False)
        )
        return result.rowcount > 0


