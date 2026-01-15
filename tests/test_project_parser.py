"""Тесты парсера названий проектов."""

from datetime import date
from unittest.mock import patch

import pytest

from src.services.project_parser import ProjectParser


class TestProjectParser:
    """Тесты класса ProjectParser."""

    def test_parse_valid_format(self):
        """Тест парсинга корректного формата."""
        result = ProjectParser.parse("c-8561 до 25.06")

        assert result is not None
        assert result.project_code == "c-8561"
        assert result.deadline_date.month == 6
        assert result.deadline_date.day == 25

    def test_parse_case_insensitive(self):
        """Тест регистронезависимости."""
        result = ProjectParser.parse("C-1234 До 15.12")

        assert result is not None
        assert result.project_code == "c-1234"

    def test_parse_invalid_format(self):
        """Тест невалидного формата."""
        assert ProjectParser.parse("Обычный чат") is None
        assert ProjectParser.parse("c-1234") is None
        assert ProjectParser.parse("до 25.06") is None
        assert ProjectParser.parse("c1234 до 25.06") is None

    def test_parse_with_spaces(self):
        """Тест с пробелами по краям."""
        result = ProjectParser.parse("  c-9999 до 01.01  ")

        assert result is not None
        assert result.project_code == "c-9999"

    @patch("src.services.project_parser.date")
    def test_deadline_year_current(self, mock_date):
        """Тест вычисления года: дедлайн в будущем текущего года."""
        mock_date.today.return_value = date(2024, 3, 15)

        # Дедлайн 25.06 — в будущем относительно 15.03
        deadline = ProjectParser._calculate_deadline_year(25, 6)

        assert deadline.year == 2024
        assert deadline.month == 6
        assert deadline.day == 25

    @patch("src.services.project_parser.date")
    def test_deadline_year_next(self, mock_date):
        """Тест вычисления года: дедлайн уже прошёл — следующий год."""
        mock_date.today.return_value = date(2024, 10, 1)

        # Дедлайн 25.06 — уже прошёл относительно 01.10
        deadline = ProjectParser._calculate_deadline_year(25, 6)

        assert deadline.year == 2025
        assert deadline.month == 6
        assert deadline.day == 25

    @patch("src.services.project_parser.date")
    def test_deadline_year_same_day(self, mock_date):
        """Тест вычисления года: дедлайн сегодня."""
        mock_date.today.return_value = date(2024, 6, 25)

        deadline = ProjectParser._calculate_deadline_year(25, 6)

        assert deadline.year == 2024  # Сегодня — ещё текущий год


