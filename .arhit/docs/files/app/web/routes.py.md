# app/web/routes.py

HTML web routes для сервиса. APIRouter без префикса; шаблоны через Jinja2Templates('app/web/templates'). Работает в паре с app/storage.py для persist/retrieve видео и анализа.

Константы:
- **ALLOWED_EXTENSIONS = {.mp4, .webm}** — поддерживаемые форматы загрузки (уже, чем CLI).

Роуты:
- **GET /** → index.html. Форма загрузки с drag-and-drop и опциональным time-range.
- **POST /analyze** (Form: file, start_time='', end_time='') → RedirectResponse 303 → /result/{video_id} на успехе; на ошибке перерендер index.html с сообщением. Валидирует расширение и размер (MAX_FILE_SIZE_MB), пишет во временный файл, вызывает analyze_video(tmp_path, start_time, end_time), при успехе — storage.save_video + storage.save_analysis. start_time/end_time — пустые строки из формы конвертируются в None. Временный файл всегда удаляется в finally (storage.save_video делает свою копию). Отдельно ловятся FileTooLargeError, APIError, AnalysisError + общий Exception — все возвращают перерендер с понятным сообщением.
- **GET /result/{video_id}** → result.html. Грузит AnalysisResult через storage.load_analysis. Если None — перерендер index.html с 'Analysis <id> not found.' и HTTP 404 (не JSON). Context: analysis, usage, video_id.
- **GET /videos/{video_id}** → FileResponse(path, media_type=mime, filename=...). Резолвит путь через storage.get_video_path (HTTPException 404 если None). MIME через app.analyzer._get_mime_type. FileResponse автоматически поддерживает HTTP Range requests (required for HTML5 <video> seek).
- **GET /download/{video_id}** → Response(media_type='text/html', headers={'Content-Disposition': 'attachment; filename="analysis.html"'}). Грузит анализ + видео, читает байты, base64-кодирует в data:<mime>;base64,... URI, рендерит export.html с context {analysis, usage, video_data_uri, video_id}. Результат — самодостаточный HTML-отчёт (играется оффлайн, без интернета).

ВАЖНО: используется Starlette 1.0+ API для TemplateResponse — сигнатура templates.TemplateResponse(request, name, context, status_code=...). Старый вариант TemplateResponse(name, {'request': request, ...}) ломается с TypeError: unhashable type: 'dict'.

Зависимости: fastapi (APIRouter, Form, HTTPException, Request, UploadFile), fastapi.responses (FileResponse, HTMLResponse, RedirectResponse, Response), fastapi.templating.Jinja2Templates, app.storage, app.analyzer (analyze_video + исключения + _get_mime_type), app.config.get_settings, base64, tempfile, pathlib.
