"""Парсер названий проектных чатов."""

import re
from dataclasses import dataclass
from datetime import date
from typing import Optional

import pytz

from src.config import get_settings


@dataclass
class ParsedProject:
    """Результат парсинга названия проекта."""

    project_code: str
    deadline_date: date


class ProjectParser:
    """Парсер названий проектных чатов формата 'c-XXXX до DD.MM'."""

    # Ищем обязательную часть в любом месте названия, допускаем лишний текст после неё
    PATTERN = re.compile(r"([c\u0441]-\d+)\s+до\s+(\d{2})[./](\d{2})", re.IGNORECASE)

    @classmethod
    def parse(cls, title: str) -> Optional[ParsedProject]:
        """
        Парсит название чата и возвращает код проекта и дедлайн.
        Дополнительные слова/строки после шаблона игнорируются.
        """
        match = cls.PATTERN.search(title.strip())
        if not match:
            return None

        project_code = match.group(1).lower().replace("\u0441", "c")
        day = int(match.group(2))
        month = int(match.group(3))

        deadline = cls._calculate_deadline_year(day, month)
        return ParsedProject(project_code=project_code, deadline_date=deadline)

    @staticmethod
    def _calculate_deadline_year(day: int, month: int) -> date:
        """
        Вычисляет год дедлайна по правилу:
        - Если (месяц, день) >= сегодня => текущий год
        - Иначе => следующий год
        """
        settings = get_settings()
        tz = pytz.timezone(settings.timezone)
        today = date.today()

        # Сравниваем (месяц, день)
        if (month, day) >= (today.month, today.day):
            year = today.year
        else:
            year = today.year + 1

        return date(year, month, day)


