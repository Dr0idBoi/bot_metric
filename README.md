# Telegram Bot — Мониторинг проектных групп

Бот для автоматического мониторинга проектных чатов Telegram. Считает скорость ответа сотрудников, напоминает о дедлайнах, отслеживает согласование ТЗ и генерирует отчёты с AI-резюме.

## 🚀 Возможности

- **Автоматическое создание проектов** по названию чата (`c-XXXX до DD.MM`)
- **SLA-мониторинг** — отслеживание времени ответа на сообщения пользователей
- **Алерты владельцу** — уведомления о превышении SLA (>1 час без ответа)
- **Проверка неактивности** — предупреждение о чатах без сообщений 5+ дней
- **Понедельник-чек** — проверка активности сотрудников по понедельникам
- **Напоминания о дедлайнах** — во вторник и субботу
- **State-machine согласования ТЗ** — отслеживание статуса согласования
- **Отчёты /stats и /report** — с CSV-экспортом и AI-резюме от OpenAI

## 📋 Требования

- Python 3.11+
- PostgreSQL (или SQLite для разработки)
- Telegram Bot Token (получить у [@BotFather](https://t.me/BotFather))
- OpenAI API Key (опционально, для AI-резюме)

### Важно для работы бота в группах

Бот должен видеть сообщения в группах. Для этого:
1. **Отключите Privacy Mode** в настройках бота у @BotFather (`/setprivacy` → Disable)
2. Или **сделайте бота администратором** группы

## 🔧 Установка

### 1. Клонирование и зависимости

```bash
git clone <repo_url>
cd Metrics_bot_boylers

# Создание виртуального окружения
python -m venv venv

# Активация (Windows)
venv\Scripts\activate

# Активация (Linux/Mac)
source venv/bin/activate

# Установка зависимостей
pip install -r requirements.txt
```

### 2. Конфигурация

Скопируйте `env.example` в `.env` и заполните:

```bash
cp env.example .env
```

Обязательные переменные:
```env
BOT_TOKEN=your_telegram_bot_token
DATABASE_URL=postgresql+asyncpg://user:password@localhost:5432/metrics_bot
OWNER_TG_ID=123456789
TIMEZONE=Europe/Moscow
AGREEMENT_LINK_REGEX=https?://(?:docs\.google\.com|figma\.com|miro\.com|notion\.so)[^\s]+
```

Опциональные:
```env
OPENAI_API_KEY=sk-...
OPENAI_MODEL=gpt-4o-mini
SLA_REPLY_THRESHOLD_SECONDS=3600
INACTIVITY_DAYS_THRESHOLD=5
```

### 3. База данных

**Для PostgreSQL:**
```bash
# Создать базу данных
createdb metrics_bot

# Применить миграции
alembic upgrade head
```

**Для SQLite (разработка):**
```env
DATABASE_URL=sqlite+aiosqlite:///./dev.db
```
Миграции применятся автоматически при первом запуске.

### 4. Запуск

```bash
python main.py
```

## 📝 Команды бота

| Команда | Доступ | Описание |
|---------|--------|----------|
| `/whoami` | Все | Показать ваш user_id |
| `/projects` | Владелец | Список активных проектов |
| `/employees` | Владелец | Список сотрудников |
| `/addemployee <user_id> [name]` | Владелец | Добавить сотрудника |
| `/removeemployee <user_id>` | Владелец | Удалить сотрудника |
| `/deadlines` | Владелец | Ближайшие дедлайны (до 7 дней) |
| `/stats [week\|month\|quarter]` | Владелец | Общая статистика + CSV |
| `/report <project_code> [period]` | Владелец | Отчёт по проекту + CSV |

## 📊 Формат названия чата

Бот автоматически распознаёт проекты по формату названия:

```
c-8561 до 25.06
```

- `c-XXXX` — код проекта
- `до DD.MM` — дедлайн (год определяется автоматически)

## 🔄 State-machine согласования ТЗ

```
NOT_AGREED → IN_APPROVAL → AGREED
```

1. **NOT_AGREED** — исходное состояние
2. **IN_APPROVAL** — сотрудник отправил ссылку (docs.google.com, figma.com и т.д.)
3. **AGREED** — пользователь ответил "согласовано" на сообщение со ссылкой

## ⏰ Периодические задачи

| Задача | Расписание | Описание |
|--------|-----------|----------|
| SLA-проверка | Каждые 5 мин | Алерт если нет ответа >1 часа |
| Неактивность | 10:05 ежедневно | Алерт если чат молчит 5+ дней |
| Дедлайны | Вт и Сб 10:00 | Напоминание о ближайших дедлайнах |
| Понедельник-чек | Пн 23:55 | Проверка активности сотрудников |

## 🧪 Тестирование

```bash
# Запуск тестов
pytest

# С покрытием
pytest --cov=src --cov-report=html
```

## 📁 Структура проекта

```
├── main.py                 # Точка входа
├── requirements.txt        # Зависимости
├── alembic.ini            # Конфиг Alembic
├── migrations/            # Миграции БД
│   ├── env.py
│   └── versions/
│       └── 001_initial.py
├── src/
│   ├── config.py          # Настройки из .env
│   ├── bot/
│   │   ├── bot.py         # Инициализация бота
│   │   └── handlers/
│   │       ├── commands.py # Обработчики команд
│   │       └── messages.py # Обработчики сообщений
│   ├── db/
│   │   ├── base.py        # Подключение к БД
│   │   ├── enums.py       # Enum-ы
│   │   ├── models.py      # SQLAlchemy модели
│   │   └── repositories/  # Репозитории
│   ├── scheduler/
│   │   └── scheduler.py   # APScheduler задачи
│   └── services/
│       ├── message_processor.py  # Обработка сообщений
│       ├── metrics.py            # Расчёт метрик
│       ├── notifications.py      # Уведомления
│       ├── csv_generator.py      # Генерация CSV
│       ├── openai_service.py     # OpenAI интеграция
│       └── project_parser.py     # Парсинг названий
└── tests/                 # Тесты
```

## 🛠️ Разработка

```bash
# Форматирование
black src tests
isort src tests

# Проверка типов
mypy src

# Создание новой миграции
alembic revision --autogenerate -m "description"
```

## 📄 Лицензия

MIT


