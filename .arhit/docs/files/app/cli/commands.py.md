# app/cli/commands.py

Typer CLI: команда 'analyze' для анализа видеофайла через OpenRouter API.

Константы:
- **SUPPORTED_EXTENSIONS = {.mp4, .webm, .mov, .avi, .mkv}** — CLI принимает более широкий набор форматов, чем Web/API (.mp4/.webm).

Публичные функции:
- **analyze(file, json_output=False, start=None, end=None)** — главная Typer-команда. Валидирует file.suffix, требует чтобы --start и --end шли вместе (exit 1 если только одно из них). Рендерит Rich Progress с SpinnerColumn/BarColumn/percentage/elapsed/remaining; обновления приходят через on_progress(message, percent) → forward в analyze_video. Выход: либо _render_analysis + _render_usage (human-friendly Rich panels/tables), либо AnalysisResult.model_dump_json(indent=2) при --json. Exit codes: 1 на AnalysisError, 130 на KeyboardInterrupt.

Private rendering helpers:
- **_render_analysis(analysis: VideoAnalysis)** — title Panel, summary Panel, duration_estimate, Key Points (list с '[timestamp] text' bold-cyan при наличии timestamp), Speaker Moments (Table: Timestamp/Speaker/Summary), Action Items (Table: #/Timestamp/Description/Assignee/Deadline, с '-' для None полей).
- **_render_usage(result: AnalysisResult)** — borderless Table в Panel: prompt/completion/total tokens, cost_usd, tokens_per_minute, cost_per_minute_usd, chunks (только если chunks_processed>1). Опциональные метрики скрываются при None.

Console:
- **console** = Console() (stdout).
- **error_console** = Console(stderr=True).

Entry point: app = typer.Typer(name='tvs', ...). Экспортируется как 'tvs' CLI через pyproject.toml.

Опции analyze:
- file: Path (required, exists/readable via Typer).
- --json / -j: bool (False) — raw JSON output.
- --start / -s: str | None — начало сегмента HH:MM:SS или секунды.
- --end / -e: str | None — конец сегмента HH:MM:SS или секунды.
