# save_video

app/storage.py :: save_video(src: Path, suffix: str) -> str

Копирует видеофайл src в VIDEO_DIR под именем <uuid4.hex><suffix> через shutil.copyfile. Возвращает uuid hex (без дефисов) как video_id, который используется в URL /result/{id}, /videos/{id}, /download/{id}.

Параметры:
- src: Path — исходный файл (обычно tempfile.NamedTemporaryFile, созданный из UploadFile в POST /analyze).
- suffix: str — расширение с точкой ('.mp4', '.webm'). Сохраняется на копии, чтобы MIME detection через _get_mime_type работал и после сохранения.

Side effects:
- Вызывает cleanup_old() до копирования (оппортунистическая очистка старых артефактов).
- Создаёт VIDEO_DIR mkdir(parents=True, exist_ok=True).
- Создаёт новый UUID через uuid.uuid4().hex.
- shutil.copyfile(src, VIDEO_DIR/<id><suffix>).

Ownership: исходный src не удаляется и не меняется; вызывающий владеет оригиналом (обычно удаляет в finally).

Используется: app/web/routes.py POST /analyze (после успешного анализа).
