# app/web/templates/export.html

Самодостаточный HTML-отчёт, рендерится через GET /download/{video_id}. НЕ extends base.html — полный документ <!DOCTYPE html><html lang='ru'> с инлайновыми header/main/footer и русскими UI-лейблами (Краткое содержание / Ключевые моменты / Моменты спикеров / Действия / Использование и стоимость).

Самодостаточность:
- Inline <style> дублирует полный CSS из base.html + result.html (CSS custom properties, dark theme, .result-header, .section, .key-points, .moments-table, .action-item, .usage-grid, .ts-link, #player, @media max-width:640px) — ноль внешних ресурсов.
- <video id='player' controls preload='metadata' src='{{ video_data_uri }}'> — всё видео встроено как data:<mime>;base64,... URI, воспроизведение работает оффлайн.
- Inline <script> — реализует parseTs (поддерживает HH:MM:SS, MM:SS, raw seconds) и навешивает обработчики клика на каждый .ts-link: player.currentTime = seconds, player.play() (с catch на autoplay-block), smooth-scroll плеера в viewport. Поведение идентично result.html.

Контент:
- analysis.title + duration_estimate в .result-header
- analysis.summary в .section
- analysis.key_points → итерируется как KeyPoint(text, timestamp); при point.timestamp — рендерится <button class='ts-link' data-ts='{{ts}}'>{{ts}}</button> инлайном перед текстом.
- analysis.speaker_moments → table с колонками Timestamp/Speaker/Summary; timestamp всегда кликабельный ts-link.
- analysis.action_items → карточки; при item.timestamp — кликабельный ts-link; assignee/deadline в .action-meta.
- usage — .usage-grid (только если usage передан): prompt/completion/total tokens, cost_usd, cost_per_minute_usd, tokens_per_minute.

Context (передаётся из app/web/routes.py):
- **analysis**: VideoAnalysis (обязательно)
- **usage**: UsageStats | None (опционально)
- **video_data_uri**: str — 'data:<mime>;base64,...' с полным видео (обязательно)
- **video_id**: str — сейчас не используется внутри шаблона, передаётся на всякий случай

Ограничения:
- data: URI включает всё видео в base64 → размер файла ≈ 1.33× размер исходного видео. Для 30MB webm отчёт будет ~40-45MB. Для большого видео этот endpoint становится медленным (base64 + отдача).
- Не использует Jinja-макросы (в отличие от result.html) — все .ts-link инлайновые, чтобы шаблон оставался self-contained без зависимости от base.html.
