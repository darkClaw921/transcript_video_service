# get_video_path

app/storage.py :: get_video_path(video_id: str) -> Path | None

Резолвит путь к сохранённому видео по video_id. Ищет VIDEO_DIR/<video_id>.* через glob и возвращает первый файл с расширением из {.mp4, .webm, .mov, .avi, .mkv}. JSON-сайдкары (<id>.json) явно игнорируются.

Параметры:
- video_id: str — UUID hex из save_video.

Возврат:
- Path к видеофайлу если найден, иначе None (VIDEO_DIR не существует или нет подходящего файла).

Используется:
- app/web/routes.py GET /videos/{video_id} — чтобы отдать FileResponse (HTTPException 404 если None).
- app/web/routes.py GET /download/{video_id} — чтобы прочитать байты и встроить как data URI в export.html.
