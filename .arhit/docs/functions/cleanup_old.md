# cleanup_old

app/storage.py :: cleanup_old(max_age_hours: int = 24) -> None

Удаляет файлы в VIDEO_DIR (и видео, и JSON-сайдкары) со st_mtime старше max_age_hours.

Параметры:
- max_age_hours: int = 24 — cutoff в часах.

Алгоритм: time.time() - max_age_hours*3600 = cutoff; итерирует VIDEO_DIR.iterdir(), для каждого entry делает is_file() + entry.stat().st_mtime < cutoff → entry.unlink().

Обработка ошибок:
- Missing VIDEO_DIR — no-op (VIDEO_DIR.exists() check вначале).
- OSError при iterdir() — return.
- OSError при stat()/unlink() на отдельном файле — continue (один битый файл не останавливает sweep).

Вызывается:
- Оппортунистически из save_video() на каждом новом сохранении — естественный housekeeping, не нужен отдельный cron.

Ограничения: работает по mtime, а не по access time; если файл был touch-нут (например, через запрос к /videos/{id}), он не удаляется. Это ок — использованные артефакты остаются подольше.
