"""Typer CLI for video analysis."""

import asyncio
from pathlib import Path

import typer
from rich.console import Console
from rich.panel import Panel
from rich.progress import (
    BarColumn,
    Progress,
    SpinnerColumn,
    TextColumn,
    TimeElapsedColumn,
    TimeRemainingColumn,
)
from rich.table import Table

from app.analyzer import AnalysisError, analyze_video
from app.export import render_export_html
from app.models import AnalysisResult, VideoAnalysis

app = typer.Typer(
    name="tvs",
    help="Video Transcript Summary Service — analyze videos using LLM.",
    add_completion=False,
)

console = Console()
error_console = Console(stderr=True)

SUPPORTED_EXTENSIONS = {".mp4", ".webm", ".mov", ".avi", ".mkv"}


def _render_analysis(analysis: VideoAnalysis) -> None:
    """Render analysis results with Rich formatting."""
    console.print()
    console.print(Panel(analysis.title, title="Video Analysis", style="bold blue"))
    console.print(Panel(analysis.summary, title="Summary", style="green"))

    if analysis.duration_estimate:
        console.print(f"[dim]Estimated duration:[/dim] {analysis.duration_estimate}")
        console.print()

    if analysis.key_points:
        console.print("[bold]Key Points:[/bold]")
        for i, point in enumerate(analysis.key_points, 1):
            if point.timestamp:
                console.print(
                    f"  {i}. [bold cyan]\\[{point.timestamp}][/bold cyan] {point.text}"
                )
            else:
                console.print(f"  {i}. {point.text}")
        console.print()

    if analysis.speaker_moments:
        table = Table(title="Speaker Moments")
        table.add_column("Timestamp", style="cyan", width=12)
        table.add_column("Speaker", style="magenta", width=15)
        table.add_column("Summary", style="white")
        for moment in analysis.speaker_moments:
            table.add_row(moment.timestamp, moment.speaker, moment.text)
        console.print(table)
        console.print()

    if analysis.action_items:
        table = Table(title="Action Items")
        table.add_column("#", style="bold", width=4)
        table.add_column("Timestamp", style="cyan", width=12)
        table.add_column("Description", style="white")
        table.add_column("Assignee", style="yellow", width=15)
        table.add_column("Deadline", style="red", width=15)
        for i, item in enumerate(analysis.action_items, 1):
            table.add_row(
                str(i),
                item.timestamp or "-",
                item.description,
                item.assignee or "-",
                item.deadline or "-",
            )
        console.print(table)
        console.print()


def _render_usage(result: AnalysisResult) -> None:
    """Render usage statistics with Rich formatting."""
    u = result.usage
    table = Table(title="Usage & Cost", show_header=False, box=None, padding=(0, 2))
    table.add_column("Label", style="dim")
    table.add_column("Value", style="bold")

    table.add_row("Prompt tokens", f"{u.prompt_tokens:,}")
    table.add_row("Completion tokens", f"{u.completion_tokens:,}")
    table.add_row("Total tokens", f"{u.total_tokens:,}")

    if u.cost_usd is not None:
        table.add_row("Total cost", f"${u.cost_usd:.6f}")

    if u.tokens_per_minute is not None:
        table.add_row("Tokens / min", f"{u.tokens_per_minute:,.0f}")

    if u.cost_per_minute_usd is not None:
        table.add_row("Cost / min", f"${u.cost_per_minute_usd:.6f}")

    if result.chunks_processed > 1:
        table.add_row("Chunks", f"{result.chunks_processed}")

    console.print(Panel(table, title="Usage", style="dim"))
    console.print()


@app.command()
def analyze(
    file: Path = typer.Argument(
        ...,
        exists=True,
        readable=True,
        help="Path to the video file to analyze.",
    ),
    json_output: bool = typer.Option(
        False,
        "--json",
        "-j",
        help="Output result as raw JSON.",
    ),
    start: str | None = typer.Option(
        None,
        "--start",
        "-s",
        help="Start time of segment to analyze (HH:MM:SS or seconds, e.g. 00:01:30 or 90).",
    ),
    end: str | None = typer.Option(
        None,
        "--end",
        "-e",
        help="End time of segment to analyze (HH:MM:SS or seconds, e.g. 00:05:00 or 300).",
    ),
    html_out: Path | None = typer.Option(
        None,
        "--html-out",
        "-o",
        help="Path to save self-contained HTML report. Defaults to <video>.analysis.html.",
    ),
    no_html: bool = typer.Option(
        False,
        "--no-html",
        help="Skip HTML report generation.",
    ),
) -> None:
    """Analyze a video file and produce a structured summary."""
    if file.suffix.lower() not in SUPPORTED_EXTENSIONS:
        error_console.print(
            f"[red]Unsupported format: {file.suffix}[/red]\n"
            f"Supported: {', '.join(sorted(SUPPORTED_EXTENSIONS))}"
        )
        raise typer.Exit(code=1)

    if (start and not end) or (end and not start):
        error_console.print("[red]Both --start and --end must be provided together.[/red]")
        raise typer.Exit(code=1)

    console.print()
    console.print(f"[bold]File:[/bold] {file.name}  [dim]({file.stat().st_size / 1024 / 1024:.1f} MB)[/dim]")
    if start and end:
        console.print(f"[bold]Segment:[/bold] {start} — {end}")
    console.print()

    progress = Progress(
        SpinnerColumn(),
        TextColumn("[bold blue]{task.description}"),
        BarColumn(bar_width=30),
        TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
        TextColumn("[dim]прошло:[/dim]"),
        TimeElapsedColumn(),
        TextColumn("[dim]осталось:[/dim]"),
        TimeRemainingColumn(compact=True, elapsed_when_finished=False),
        console=console,
        transient=False,
    )

    task_id = None

    def on_progress(message: str, percent: int) -> None:
        nonlocal task_id
        if task_id is not None:
            progress.update(task_id, completed=percent, description=message)

    try:
        with progress:
            task_id = progress.add_task("Подготовка...", total=100)
            result = asyncio.run(
                analyze_video(file, start_time=start, end_time=end, on_progress=on_progress)
            )
    except AnalysisError as exc:
        error_console.print(f"\n[red]Error:[/red] {exc}")
        raise typer.Exit(code=1)
    except KeyboardInterrupt:
        error_console.print("\n[yellow]Analysis cancelled.[/yellow]")
        raise typer.Exit(code=130)

    if json_output:
        console.print(result.model_dump_json(indent=2))
    else:
        _render_analysis(result.analysis)
        _render_usage(result)

    if not no_html:
        out_path = html_out or file.with_suffix(file.suffix + ".analysis.html")
        try:
            with console.status("[bold blue]Сжатие видео для HTML-отчёта..."):
                html = render_export_html(result, file)
            out_path.write_text(html, encoding="utf-8")
            size_mb = out_path.stat().st_size / 1024 / 1024
            console.print(
                f"[green]HTML report saved:[/green] {out_path}  [dim]({size_mb:.1f} MB)[/dim]"
            )
        except Exception as exc:
            error_console.print(f"[yellow]Warning:[/yellow] HTML export failed: {exc}")


if __name__ == "__main__":
    app()
