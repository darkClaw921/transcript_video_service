# UX Flow: загрузка → анализ → просмотр → скачивание

Описывает полный user journey после Phase 1-6, когда сервис хранит видео между запросами и позволяет воспроизводить его с кликабельными таймкодами.

## Последовательность

1. **GET /** — пользователь видит index.html (форма загрузки с drag-and-drop и опциональным time-range).
2. **POST /analyze** (multipart: file + start_time? + end_time?):
   - Валидация расширения (.mp4/.webm) и размера (MAX_FILE_SIZE_MB).
   - Запись в tempfile.NamedTemporaryFile.
   - await analyze_video(tmp_path, start_time, end_time) → AnalysisResult (VideoAnalysis + UsageStats + chunks_processed + chunk_details).
   - storage.save_video(tmp_path, suffix) → video_id (uuid hex).
   - storage.save_analysis(video_id, result) → пишет <id>.json рядом с видео.
   - RedirectResponse 303 → /result/{video_id} (stable URL, refresh-safe).
3. **GET /result/{video_id}** — result.html:
   - storage.load_analysis(video_id) → AnalysisResult.
   - Рендер title, summary, speaker moments (table), key points (с кликабельными таймкодами), action items (cards).
   - <video id='player' src='/videos/{id}' controls preload='metadata'> встроен сверху.
   - Кнопка 'Скачать HTML-отчёт' → /download/{id}.
4. **GET /videos/{video_id}** — FileResponse через storage.get_video_path, поддерживает HTTP Range (HTML5 video seeking работает автоматически через starlette.responses.FileResponse).
5. **Клик по .ts-link в result.html** — JS (parseTs + player.currentTime + player.play() + scrollIntoView) прыгает к нужному моменту и начинает воспроизведение.
6. **GET /download/{video_id}** — Response(media_type='text/html', headers={Content-Disposition: attachment; filename='analysis.html'}):
   - storage.load_analysis + path.read_bytes → base64 → data:<mime>;base64,... URI.
   - Рендер export.html с video_data_uri — полностью самодостаточный HTML (inline CSS, inline script, видео в data URI).
   - Браузер сохраняет файл; открытие оффлайн → воспроизведение + кликабельные таймкоды работают без интернета.

## Ключевые инварианты

- **video_id стабилен** всё время жизни артефактов (до cleanup_old sweep). Поэтому /result/{id} refresh-safe и можно шарить URL.
- **Таймкоды абсолютные** (относительно полного видео). Гарантируется в analyzer._split_video → _analyze_single (офсет прибавляется на CHUNK_USER_PROMPT) → _merge_analyses (абсолютные таймкоды в финальном VideoAnalysis).
- **Backward-compat с legacy JSON**: VideoAnalysis._coerce_key_points превращает list[str] в list[KeyPoint] при загрузке старых сохранённых анализов (storage.load_analysis → model_validate_json → pre-validator).

## Ограничения

- **cleanup_old(24h)** работает по mtime на каждом save_video — если сервер долго простаивает без загрузок, артефакты не очищаются.
- **/download/{id}** читает весь видеофайл в память и base64-кодирует его — для 100MB видео это ~135MB в памяти; экспорт становится медленным.
- **storage использует tempfile.gettempdir()** — при перезагрузке OS папка может очиститься системой; это допустимо (результат анализа не считается персистентным).
- **Starlette 1.0+**: шаблонизатор требует templates.TemplateResponse(request, name, context) — старый сигнатура TemplateResponse(name, {'request': ..., ...}) ломается.