"""Интеграция с OpenAI для генерации резюме через ProxyAPI."""

import logging
import json
from typing import TYPE_CHECKING, Optional, Dict, Any

from src.config import get_settings

if TYPE_CHECKING:
    from src.services.metrics import GlobalMetrics, ProjectMetrics

logger = logging.getLogger(__name__)


class OpenAIService:
    """Сервис интеграции с OpenAI."""

    def __init__(self):
        self.settings = get_settings()
        self._client = None

    @property
    def is_enabled(self) -> bool:
        """Проверяет, включена ли интеграция."""
        return self.settings.is_openai_enabled

    @property
    def client(self):
        """Lazy-загрузка клиента OpenAI с поддержкой ProxyAPI."""
        if self._client is None and self.is_enabled:
            from openai import AsyncOpenAI
            import httpx

            http_client = httpx.AsyncClient(
                timeout=60.0,
                follow_redirects=True,
                trust_env=True,
            )

            self._client = AsyncOpenAI(
                api_key=self.settings.openai_api_key,
                base_url=self.settings.openai_base_url,
                http_client=http_client,
            )
            logger.info(
                f"OpenAI клиент инициализирован с моделью {self.settings.openai_model} "
                f"и base_url {self.settings.openai_base_url}"
            )
        return self._client

    async def generate_project_summary(
        self, metrics: list["ProjectMetrics"]
    ) -> Optional[str]:
        """Генерирует резюме по проекту через ProxyAPI."""
        if not self.is_enabled or not metrics:
            logger.warning("OpenAI не включен или нет метрик для анализа")
            return None

        try:
            # Формируем данные для промпта
            data_parts = []
            for m in metrics:
                avg_min = int(m.avg_response_time_sec // 60) if m.avg_response_time_sec else None
                data_parts.append(
                    f"Период {m.period}: "
                    f"сообщений {m.total_messages} (пользователи: {m.user_messages}, "
                    f"сотрудники: {m.employee_messages}), "
                    f"среднее время ответа: {avg_min or 'нет данных'} мин"
                )

            m = metrics[0]
            prompt = f"""Ты аналитик проектного менеджмента. 
Проанализируй метрики проекта {m.project_code} и дай краткое резюме на русском языке.

Данные:
- Дедлайн: {m.deadline_date}
- Статус согласования: {m.project_state}
- {chr(10).join(data_parts)}

Дай 3-7 конкретных рекомендаций в формате буллетов.
Фокус: динамика активности, кто тормозит, риски по дедлайну и согласованию.
НЕ выдумывай данные, опирайся только на предоставленные метрики.
Будь кратким и конкретным."""

            logger.debug(f"Отправка запроса в OpenAI для проекта {m.project_code}")
            
            # Создаем запрос с подробным логированием
            try:
                response = await self.client.chat.completions.create(
                    model=self.settings.openai_model,
                    messages=[{"role": "user", "content": prompt}],
                    max_tokens=500,
                    temperature=0.3,
                )
                
                logger.debug(f"Получен ответ от OpenAI: {response.model_dump_json()[:100]}...")
                return response.choices[0].message.content
                
            except Exception as api_error:
                logger.error(f"Ошибка API OpenAI: {api_error}")
                # Попробуем получить детали ошибки
                error_details = str(api_error)
                if hasattr(api_error, 'response'):
                    try:
                        error_details = json.dumps(api_error.response)
                    except:
                        pass
                logger.error(f"Детали ошибки: {error_details}")
                return None

        except Exception as e:
            logger.error(f"Общая ошибка OpenAI: {e}", exc_info=True)
            return None

    async def generate_global_summary(
        self, metrics: list["GlobalMetrics"]
    ) -> Optional[str]:
        """Генерирует общее резюме по всем проектам через ProxyAPI."""
        if not self.is_enabled or not metrics:
            logger.warning("OpenAI не включен или нет метрик для анализа")
            return None

        try:
            # Формируем данные
            data_parts = []
            for m in metrics:
                avg_min = int(m.avg_response_time_sec // 60) if m.avg_response_time_sec else None
                projects_count = len(m.projects_stats)
                data_parts.append(
                    f"Период {m.period}: "
                    f"всего сообщений {m.total_messages}, "
                    f"проектов {projects_count}, "
                    f"среднее время ответа: {avg_min or 'нет данных'} мин"
                )

            # Топ проблемных проектов (по времени ответа)
            if metrics[0].projects_stats:
                sorted_stats = sorted(
                    metrics[0].projects_stats,
                    key=lambda x: x.get("avg_response_time_sec") or 0,
                    reverse=True,
                )[:5]
                problem_projects = ", ".join(
                    f"{p['project_code']} ({int((p.get('avg_response_time_sec') or 0) // 60)} мин)"
                    for p in sorted_stats
                    if p.get("avg_response_time_sec")
                )
            else:
                problem_projects = "нет данных"

            prompt = f"""Ты аналитик проектного менеджмента.
Проанализируй общие метрики по всем проектам и дай краткое резюме на русском языке.

Данные:
{chr(10).join(data_parts)}

Проекты с наибольшим временем ответа: {problem_projects}

Дай анализ:
- Что ухудшилось/улучшилось по сравнению с предыдущими периодами
- Где риски
- Какие проекты проседают
- Что делать

Формат: короткие буллеты (3-5 пунктов).
НЕ выдумывай данные, опирайся только на предоставленные метрики."""

            logger.debug("Отправка запроса в OpenAI для глобального анализа")
            
            # Создаем запрос с подробным логированием
            try:
                response = await self.client.chat.completions.create(
                    model=self.settings.openai_model,
                    messages=[{"role": "user", "content": prompt}],
                    max_tokens=400,
                    temperature=0.3,
                )
                
                logger.debug(f"Получен ответ от OpenAI: {response.model_dump_json()[:100]}...")
                return response.choices[0].message.content
                
            except Exception as api_error:
                logger.error(f"Ошибка API OpenAI: {api_error}")
                # Попробуем получить детали ошибки
                error_details = str(api_error)
                if hasattr(api_error, 'response'):
                    try:
                        error_details = json.dumps(api_error.response)
                    except:
                        pass
                logger.error(f"Детали ошибки: {error_details}")
                return None

        except Exception as e:
            logger.error(f"Общая ошибка OpenAI: {e}", exc_info=True)
            return None
