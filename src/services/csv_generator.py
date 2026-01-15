"""Генератор CSV-файлов для отчётов."""

import csv
import io
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from src.services.metrics import GlobalMetrics, ProjectMetrics


class CSVGenerator:
    """Генератор CSV-файлов."""

    @classmethod
    def generate_project_report_csv(
        cls, metrics: list["ProjectMetrics"]
    ) -> str:
        """Генерирует CSV-отчёт по проекту."""
        output = io.StringIO()
        writer = csv.writer(output, delimiter=";")

        # === Заголовок ===
        if metrics:
            m = metrics[0]
            writer.writerow(["Отчёт по проекту", m.project_code])
            writer.writerow(["Дедлайн", m.deadline_date.strftime("%d.%m.%Y")])
            writer.writerow(["Статус", m.project_state])
            writer.writerow([])

        # === Метрики по периодам ===
        writer.writerow(
            [
                "Период",
                "Всего сообщений",
                "От пользователей",
                "От сотрудников",
                "Среднее время ответа (сек)",
                "Мин время (сек)",
                "Мин время (user_id)",
                "Макс время (сек)",
                "Макс время (user_id)",
            ]
        )

        for m in metrics:
            writer.writerow(
                [
                    m.period,
                    m.total_messages,
                    m.user_messages,
                    m.employee_messages,
                    m.avg_response_time_sec or "",
                    m.min_response_time_sec or "",
                    m.min_response_user_id or "",
                    m.max_response_time_sec or "",
                    m.max_response_user_id or "",
                ]
            )

        writer.writerow([])

        # === Таймсерия активности (берём из первого периода) ===
        if metrics and metrics[0].activity_timeseries:
            writer.writerow(["Активность по дням"])
            writer.writerow(["Дата", "Всего", "От пользователей", "От сотрудников"])

            for day in metrics[0].activity_timeseries:
                writer.writerow(
                    [
                        day["date"],
                        day["total"],
                        day["user_count"],
                        day["employee_count"],
                    ]
                )

        return output.getvalue()

    @classmethod
    def generate_global_stats_csv(
        cls, metrics: list["GlobalMetrics"]
    ) -> str:
        """Генерирует CSV общей статистики."""
        output = io.StringIO()
        writer = csv.writer(output, delimiter=";")

        # === Общая статистика по периодам ===
        writer.writerow(["Общая статистика"])
        writer.writerow([])
        writer.writerow(
            ["Период", "Всего сообщений", "Среднее время ответа (сек)"]
        )

        for m in metrics:
            writer.writerow(
                [m.period, m.total_messages, m.avg_response_time_sec or ""]
            )

        writer.writerow([])

        # === Статистика по проектам ===
        writer.writerow(["Статистика по проектам"])
        writer.writerow(
            ["Период", "Проект", "Кол-во ответов", "Среднее время ответа (сек)"]
        )

        for m in metrics:
            for ps in m.projects_stats:
                writer.writerow(
                    [
                        m.period,
                        ps["project_code"],
                        ps["responses_count"],
                        ps["avg_response_time_sec"] or "",
                    ]
                )

        writer.writerow([])

        # === Таймсерия активности ===
        if metrics and metrics[0].activity_timeseries:
            writer.writerow(["Активность по дням и проектам"])
            writer.writerow(
                ["Проект", "Дата", "Всего", "От пользователей", "От сотрудников"]
            )

            for day in metrics[0].activity_timeseries:
                writer.writerow(
                    [
                        day["project_code"],
                        day["date"],
                        day["total"],
                        day["user_count"],
                        day["employee_count"],
                    ]
                )

        return output.getvalue()


