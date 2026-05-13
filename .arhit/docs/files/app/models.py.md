# app/models.py

Pydantic v2 модели для структурированных ответов LLM.

Классы:
- **KeyPoint(text: str, timestamp: str | None = None)** — ключевой момент видео. Поле text — обязательное (описание пункта), timestamp — опциональный абсолютный таймкод в формате HH:MM:SS или MM:SS относительно начала полного видео (None когда LLM не смог привязать к моменту). Включает json_schema_extra с двумя примерами (с таймкодом и без).
- **SpeakerMoment(speaker, timestamp, text)** — момент конкретного спикера. Все три поля обязательные; timestamp всегда присутствует (строка).
- **ActionItem(description, assignee?, deadline?, timestamp?)** — действие/поручение из видео. description обязательно; assignee, deadline, timestamp — Optional[str] (default None). timestamp — абсолютный таймкод в момент упоминания.
- **VideoAnalysis(title, summary, key_points: list[KeyPoint], speaker_moments: list[SpeakerMoment], action_items: list[ActionItem], duration_estimate?)** — корневой результат анализа. Содержит @model_validator(mode='before') _coerce_key_points для обратной совместимости: если LLM/старый сохранённый JSON вернул key_points как list[str], каждая строка оборачивается в {text: ..., timestamp: None}. Dict- и KeyPoint-элементы проходят без изменений.
- **ChunkInfo(chunk_index, total_chunks, time_range)** — метаданные одного чанка при батчинге.
- **UsageStats(prompt_tokens, completion_tokens, total_tokens, cost_usd?, cost_per_minute_usd?, tokens_per_minute?)** — статистика токенов и стоимости.
- **AnalysisResult(analysis: VideoAnalysis, usage: UsageStats, chunks_processed: int = 1, chunk_details: list[ChunkInfo] = [])** — полный результат: анализ + usage + информация о чанках. Сохраняется в JSON-sidecar через storage.save_analysis и возвращается REST /api/analyze.

Зависимости: pydantic (BaseModel, Field, model_validator).
Используется: app/analyzer.py (создание/валидация), app/storage.py (persist/load), app/web/routes.py и app/api/routes.py (response model), app/cli/commands.py (_render_analysis/_render_usage).
