# KeyPoint

Pydantic-модель ключевого момента видео (app/models.py).

Схема:
- text: str (required) — описание ключевого момента (русский текст от LLM, например 'Обсудили рост выручки на 15% в первом квартале').
- timestamp: str | None = None — абсолютный таймкод в полном видео, формат 'HH:MM:SS' или 'MM:SS' (например '02:15' или '01:02:15'). None когда LLM не смог однозначно привязать момент к времени (валидно и ожидаемо для абстрактных тем).

Используется как элемент list[KeyPoint] в VideoAnalysis.key_points. Заменил старое поле list[str] — backward-compat обеспечен VideoAnalysis._coerce_key_points (пре-валидатор, оборачивает каждую строку в {text: <s>, timestamp: None}).

Пример JSON: {"text": "Обсудили рост выручки на 15%", "timestamp": "02:15"}.

Используется:
- app/prompts.py: SYSTEM_PROMPT / CHUNK_USER_PROMPT / MERGE_SYSTEM_PROMPT — требуют от LLM отдавать key_points именно в таком формате (объект с text + опциональным timestamp).
- app/web/templates/result.html и export.html: итерируются как point.text, point.timestamp; при timestamp != None рендерится кликабельный <button class='ts-link'>.
- app/cli/commands.py _render_analysis: '[timestamp] text' с bold-cyan таймкодом или просто 'text'.
