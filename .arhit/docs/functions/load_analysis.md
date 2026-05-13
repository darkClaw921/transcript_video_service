# load_analysis

app/storage.py :: load_analysis(video_id: str) -> AnalysisResult | None

Загружает и валидирует AnalysisResult из JSON-сайдкара VIDEO_DIR/<video_id>.json.

Параметры:
- video_id: str — UUID hex.

Возврат:
- AnalysisResult при успехе.
- None если файл отсутствует (нормальный случай — анализ ещё не завершён / уже удалён cleanup_old).
- Pydantic ValidationError пробрасывается при повреждённом JSON (не проглатывается — повреждённый файл должен быть видимым багом).

Использует AnalysisResult.model_validate_json(path.read_text('utf-8')) — pydantic v2 API.

Используется: app/web/routes.py GET /result/{video_id} (если None → перерендер index.html с 404), GET /download/{video_id} (если None → HTTPException 404).
