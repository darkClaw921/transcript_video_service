# app/web/templates/index.html

Страница загрузки видео (extends base.html). Рендерится через GET /.

Основные блоки:
- Drag-and-drop upload zone с input[type=file][name=file][accept='.mp4,.webm']. Click/drag/drop → handleFile(file).
- File info card (name, size в человеко-читаемом формате, кнопка remove) — показывается после выбора файла, скрывается по remove.
- Кнопка 'Analyze Video' (type=submit) — disabled до выбора валидного файла.
- Секция 'Analyze specific segment' — toggle switch (кастомная кнопка .time-range-toggle) + два inputa: input[name=start_time][placeholder='00:00:00'], input[name=end_time][placeholder='00:05:00']. Когда toggle выкл — fields hidden и values очищаются (пустые строки отправляются на backend). Эти поля маппятся на analyze_video(start_time, end_time).
- Валидация на клиенте: разрешены только .mp4/.webm по extension или MIME. Ошибка показывается в .validation-error.
- При submit — btn-submit становится disabled и showing spinner (защита от double-submit).
- Баннер ошибок — через блок {% if error %} из base.html (error передаётся при неудаче POST /analyze).

Формат формы: POST /analyze (multipart/form-data):
- file: UploadFile (.mp4/.webm)
- start_time: str = '' (пустая = не обрезать)
- end_time: str = '' (пустая = не обрезать)

Context: только {request} (для base.html) + опционально {error} при перерендере из POST /analyze.
