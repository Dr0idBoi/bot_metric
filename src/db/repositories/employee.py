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

    async def is_admin(self, user_id: int) -> bool:
        """Р?С?Р?Р?РчС?РёС'С?, С?Р?Р>С?РчС'С?С? Р>Рё С?Р?Р? Р°РєС'РёР?Р?Р?С<Р? Р°Р´РјРёРЅРёС?С?Р°С'РѕСЂРѕРј."""
        employee = await self.get_by_id(user_id)
        return employee is not None and employee.is_active and employee.is_admin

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

    async def get_admin_ids(self) -> set[int]:
        """Получить set ID активных администраторов."""
        result = await self.session.execute(
            select(Employee.user_id).where(
                Employee.is_active.is_(True), Employee.is_admin.is_(True)
            )
        )
        return set(result.scalars().all())

    async def add_or_update(
        self,
        user_id: int,
        name: Optional[str] = None,
        is_admin: Optional[bool] = None,
    ) -> Employee:
        """Добавить или обновить сотрудника."""
        existing = await self.get_by_id(user_id)
        if existing:
            existing.is_active = True
            if name:
                existing.name = name
            if is_admin is not None:
                existing.is_admin = is_admin
            await self.session.flush()
            return existing

        employee = Employee(
            user_id=user_id,
            name=name,
            is_active=True,
            is_admin=is_admin or False,
        )
        self.session.add(employee)
        await self.session.flush()
        return employee

    async def set_admin_status(self, user_id: int, is_admin: bool) -> bool:
        """Обновить флаг администратора."""
        values = {"is_admin": is_admin}
        if is_admin:
            values["is_active"] = True

        result = await self.session.execute(
            update(Employee).where(Employee.user_id == user_id).values(**values)
        )
        return result.rowcount > 0

    async def deactivate(self, user_id: int) -> bool:
        """Деактивировать сотрудника (soft-delete)."""
        result = await self.session.execute(
            update(Employee)
            .where(Employee.user_id == user_id)
            .values(is_active=False)
        )
        return result.rowcount > 0


