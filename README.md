# Transcript Video Service

Сервис анализа видеозаписей с помощью LLM. Загружаете видео встречи или звонка — получаете структурированную сводку: кто что говорил, ключевые моменты и список задач.

Работает через **Google Gemini 2.5 Flash** (via [OpenRouter](https://openrouter.ai)).

---

## Возможности

- Распознавание спикеров и их высказываний с таймкодами
- Выделение ключевых моментов обсуждения
- Автоматическое формирование списка задач (action items) с ответственными
- Общая сводка содержания видео

## Интерфейсы

| Интерфейс | Описание                                                                    |
| ------------------ | ----------------------------------------------------------------------------------- |
| **CLI**      | Команда `tvs analyze` — анализ прямо из терминала   |
| **Web UI**   | Форма с drag & drop на `http://localhost:8000`                            |
| **REST API** | `POST /api/analyze` — для интеграции в другие сервисы |

## Быстрый старт

### 1. Установка

```bash
git clone <repo-url>
cd transcript_video_service
```

```bash
# uv (рекомендуется)
uv sync
uv tool install -e . 
# или pip
pip install -e .
```

### 2. Настройка

```bash
cp .env.example .env
```

Откройте `.env` и укажите ваш API-ключ OpenRouter:

```env
OPENROUTER_API_KEY=sk-or-v1-...
```

Получить ключ: [openrouter.ai/keys](https://openrouter.ai/keys)

### 3. Использование

#### CLI

```bash
# Текстовый вывод с форматированием
tvs meeting.mp4

# JSON вывод
tvs meeting.mp4 --json
```

#### Web UI

```bash
python -m app.main
```

Откройте [http://localhost:8000](http://localhost:8000) — загрузите видео через форму.

#### REST API

```bash
# Анализ видео
curl -X POST -F "file=@meeting.mp4" http://localhost:8000/api/analyze

# Health check
curl http://localhost:8000/api/health
```

## Формат ответа

```json
{
  "title": "Weekly Team Sync",
  "summary": "Обсуждение прогресса по Q2 целям...",
  "duration_estimate": "~15 min",
  "key_points": [
    "Решено перенести дедлайн на 2 недели",
    "Бюджет на маркетинг утверждён"
  ],
  "speaker_moments": [
    {
      "speaker": "Алексей",
      "timestamp": "00:02:15",
      "text": "Нам нужно пересмотреть сроки по проекту Alpha"
    }
  ],
  "action_items": [
    {
      "description": "Подготовить обновлённый план проекта",
      "assignee": "Алексей",
      "deadline": "до пятницы"
    }
  ]
}
```

## Конфигурация

| Переменная   | По умолчанию             | Описание                                        |
| ---------------------- | ----------------------------------- | ------------------------------------------------------- |
| `OPENROUTER_API_KEY` | —                                  | API-ключ OpenRouter (обязательный)      |
| `MODEL_NAME`         | `google/gemini-2.5-flash-preview` | Модель LLM                                        |
| `MAX_FILE_SIZE_MB`   | `20`                              | Максимальный размер файла (МБ) |

## Поддерживаемые форматы

| Формат | CLI | Web UI / API |
| ------------ | --- | ------------ |
| `.mp4`     | +   | +            |
| `.webm`    | +   | +            |
| `.mov`     | +   | —           |
| `.avi`     | +   | —           |
| `.mkv`     | +   | —           |

## Структура проекта

```
app/
├── config.py        # Настройки из .env
├── models.py        # Pydantic-модели ответа
├── prompts.py       # Промпты для LLM
├── analyzer.py      # Ядро: кодирование видео + вызов OpenRouter
├── main.py          # FastAPI-приложение
├── api/
│   └── routes.py    # REST API endpoints
├── cli/
│   └── commands.py  # CLI-интерфейс (Typer)
└── web/
    ├── routes.py    # HTML-маршруты
    └── templates/   # Jinja2-шаблоны (upload, results)
```

## Tech Stack

**Python 3.11+** | FastAPI | Typer | httpx | Pydantic | Rich | Jinja2

## Лицензия

MIT
