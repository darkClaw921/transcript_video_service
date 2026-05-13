# save_analysis

app/storage.py :: save_analysis(video_id: str, result: AnalysisResult) -> None

Сохраняет AnalysisResult как JSON-сайдкар в VIDEO_DIR/<video_id>.json (UTF-8).

Параметры:
- video_id: str — UUID hex (уже созданный save_video).
- result: AnalysisResult — полный результат (analysis + usage + chunks_processed + chunk_details).

Реализация: создаёт VIDEO_DIR mkdir(parents=True, exist_ok=True), вызывает result.model_dump_json() (pydantic v2) и пишет через Path.write_text(..., encoding='utf-8'). Round-trip с load_analysis гарантирован (serialization symmetry).

Используется: app/web/routes.py POST /analyze (после successful analyze_video и save_video — перед RedirectResponse на /result/{id}).

Ограничение: не атомарно, два одновременных save для одного video_id — race; на практике video_id всегда свежий, так что конфликта нет.
