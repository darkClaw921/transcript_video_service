# app/web/templates/result.html

Страница результатов анализа (extends base.html). Рендерится через GET /result/{video_id}.

Основные блоки:
- Embedded HTML5 <video id='player' controls preload='metadata' src='/videos/{{ video_id }}'> в начале .card. Стриминг через Range-aware endpoint /videos/{id}. Стили: width:100%, max-height:480px, aspect-ratio:16/9, скруглённые углы.
- Jinja2 макрос render_ts(ts) → <button type='button' class='ts-link' data-ts='{{ ts }}'>{{ ts }}</button>. Переиспользуется в Speaker Moments (td.timestamp), Key Points (инлайн перед point.text если point.timestamp задан), Action Items (.action-meta > span.ts если item.timestamp задан).
- Стиль .ts-link: transparent bg, accent color, монопространственный шрифт, underline + accent-soft bg на hover/focus, cursor:pointer, click-friendly padding.
- Title + duration_estimate header, summary text block, responsive Speaker Moments table (mobile block layout ≤640px), Action Items cards (левый accent border).
- Key Points итерируется как KeyPoint(point.text, point.timestamp).
- .actions-bar: 'Analyze Another Video' (primary, href='/') и 'Скачать HTML-отчёт' (secondary, href='/download/{{ video_id }}' download).

Scripts ({% block scripts %}):
- IIFE с parseTs(s) — HH:MM:SS, MM:SS, raw seconds.
- Клик на .ts-link: player.currentTime = parseTs(data-ts), player.play() (с catch на autoplay reject), smooth-scroll плеера в viewport.

Graceful обработка пустых/опциональных полей через Jinja {% if %}.

Context (из app/web/routes.py):
- **request**: Request (для base.html)
- **analysis**: VideoAnalysis (обязательно)
- **usage**: UsageStats (обязательно, но .usage-grid условный)
- **video_id**: str (обязательно, для /videos/{id} и /download/{id})
