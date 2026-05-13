# app/storage.py

UUID-based хранилище для загруженных видео и JSON-результатов анализа. Позволяет последующим запросам (страница результата /result/{id}, скачивание /download/{id}, стриминг /videos/{id}) переиспользовать артефакты без повторного запуска анализа.

Модуль-уровневые константы:
- **VIDEO_DIR: Path** — Path(tempfile.gettempdir()) / 'tvs_videos'. Директория хранения (видео + JSON-сайдкар). Создаётся лениво при первом сохранении.

Публичные функции:
- **save_video(src: Path, suffix: str) -> str** — копирует src в VIDEO_DIR под именем <uuid4.hex><suffix> через shutil.copyfile. Сначала вызывает cleanup_old() (оппортунистическая очистка), создаёт VIDEO_DIR если отсутствует, возвращает uuid hex (без дефисов) — используется как video_id. Исходный файл не трогается; вызывающий отвечает за его удаление.
- **get_video_path(video_id: str) -> Path | None** — ищет VIDEO_DIR/<video_id>.* через glob, возвращает первый файл с расширением из {.mp4, .webm, .mov, .avi, .mkv}. JSON-сайдкары явно игнорируются. None если VIDEO_DIR не существует или файл не найден.
- **save_analysis(video_id: str, result: AnalysisResult) -> None** — сериализует result через AnalysisResult.model_dump_json() и пишет в VIDEO_DIR/<video_id>.json (UTF-8). Round-trip совместимо с load_analysis.
- **load_analysis(video_id: str) -> AnalysisResult | None** — читает VIDEO_DIR/<video_id>.json и валидирует через AnalysisResult.model_validate_json. None если JSON отсутствует; ValidationError пробрасывается (повреждённый файл не игнорируется молча).
- **cleanup_old(max_age_hours: int = 24) -> None** — удаляет файлы (видео + JSON), у которых st_mtime старше max_age_hours. Per-entry OSError проглатывается (одна битая запись не останавливает весь sweep). Missing VIDEO_DIR — no-op. Вызывается из save_video() на каждом новом сохранении.

Приватные helpers:
- **_analysis_path(video_id: str) -> Path** — возвращает VIDEO_DIR/<video_id>.json (используется save_analysis/load_analysis).

Зависимости: shutil, tempfile, time, uuid, pathlib.Path, app.models.AnalysisResult.
Используется: app/web/routes.py (POST /analyze, GET /result/{id}, /videos/{id}, /download/{id}).

Ограничения: нет транзакционности; два одновременных save_analysis для одного video_id перезапишут друг друга. Очистка работает по mtime — если файл был touch-нут, он не будет удалён даже если анализ давно протух.
