"""Terminal, JSON, and GitHub Actions Markdown reporters for diagnostic reports."""

from __future__ import annotations

import json
from enum import StrEnum

from rbe_buildkit_doctor.models import BepReport, BuildKitReport, Recommendation, Severity


class OutputFormat(StrEnum):
    """Supported report output formats."""

    TERMINAL = "terminal"
    JSON = "json"
    MARKDOWN = "markdown"


def check_thresholds(cache_hit_rate_pct: float, min_cache_hit_rate: float | None) -> bool:
    """Return True if cache hit rate satisfies the optional minimum threshold."""
    if min_cache_hit_rate is None:
        return True
    return cache_hit_rate_pct >= min_cache_hit_rate


def _format_duration_ms(ms: float) -> str:
    if ms >= 60_000.0:
        return f"{ms / 60_000.0:.2f}m"
    if ms >= 1_000.0:
        return f"{ms / 1_000.0:.2f}s"
    return f"{ms:.0f}ms"


def _format_bytes(num_bytes: int) -> str:
    if num_bytes >= 1024 * 1024 * 1024:
        return f"{num_bytes / (1024 * 1024 * 1024):.2f} GiB"
    if num_bytes >= 1024 * 1024:
        return f"{num_bytes / (1024 * 1024):.1f} MiB"
    if num_bytes >= 1024:
        return f"{num_bytes / 1024:.1f} KiB"
    return f"{num_bytes} B"


def _severity_badge_terminal(severity: Severity) -> str:
    return f"[{severity.value.upper()}]"


def _severity_badge_markdown(severity: Severity) -> str:
    if severity == Severity.CRITICAL:
        return "🔴 **CRITICAL**"
    if severity == Severity.WARNING:
        return "🟡 **WARNING**"
    return "🟢 **INFO**"


def _status_emoji(cache_hit_rate_pct: float, failed_count: int) -> str:
    if failed_count > 0 or cache_hit_rate_pct < 40.0:
        return "❌"
    if cache_hit_rate_pct < 70.0:
        return "⚠️"
    return "✅"


def _render_recommendations_terminal(recs: list[Recommendation]) -> list[str]:
    lines = ["Recommendations:"]
    for rec in recs:
        lines.append(f"  {_severity_badge_terminal(rec.severity)} {rec.code}: {rec.title}")
        lines.append(f"    Detail: {rec.detail}")
        lines.append(f"    Action: {rec.suggestion}")
    return lines


def _render_recommendations_markdown(recs: list[Recommendation]) -> list[str]:
    lines = ["### Actionable Recommendations", ""]
    for rec in recs:
        lines.append(f"- {_severity_badge_markdown(rec.severity)} `{rec.code}` — **{rec.title}**")
        lines.append(f"  - *Why:* {rec.detail}")
        lines.append(f"  - *Fix:* {rec.suggestion}")
    return lines


def render_bep_report(report: BepReport, fmt: OutputFormat) -> str:
    """Render a Bazel RBE/BEP report in terminal, JSON, or Markdown format."""
    if fmt == OutputFormat.JSON:
        return json.dumps(report.to_dict(), indent=2)

    if fmt == OutputFormat.MARKDOWN:
        emoji = _status_emoji(report.cache_hit_rate_pct, report.failed_actions)
        lines = [
            f"## {emoji} RBE / Bazel BEP Diagnostics Report",
            "",
            f"- **Source:** `{report.source_file}`",
        ]
        if report.build_id:
            lines.append(f"- **Build ID:** `{report.build_id}`")
        if report.command:
            lines.append(f"- **Command:** `bazel {report.command}`")
        lines.extend(
            [
                "",
                "| Metric | Value |",
                "| --- | ---: |",
                f"| Total Actions | {report.total_actions} |",
                (
                    f"| Remote Cache Hit Rate | **{report.cache_hit_rate_pct:.1f}%** "
                    f"({report.cached_actions}/{report.total_actions}) |"
                ),
                f"| Remote Executed | {report.remote_executed_actions} |",
                f"| Local Executed | {report.local_executed_actions} |",
                f"| Failed Actions | {report.failed_actions} |",
                f"| Total Build Duration | {_format_duration_ms(report.total_build_duration_ms)} |",
                (
                    f"| Queue Wait Time | {_format_duration_ms(report.total_queue_time_ms)} "
                    f"({report.queue_time_share_pct:.1f}%) |"
                ),
                f"| Execution Time | {_format_duration_ms(report.total_execution_time_ms)} |",
                "",
            ]
        )

        if report.slowest_actions:
            lines.extend(
                [
                    "### Slowest / Critical-Path Actions",
                    "",
                    "| Mnemonic | Target | Runner | Duration | Queue | Exec |",
                    "| --- | --- | --- | ---: | ---: | ---: |",
                ]
            )
            for action in report.slowest_actions:
                lines.append(
                    f"| `{action.mnemonic}` | `{action.target_label}` | `{action.runner}` "
                    f"| {_format_duration_ms(action.duration_ms)} "
                    f"| {_format_duration_ms(action.queue_ms)} "
                    f"| {_format_duration_ms(action.execution_ms)} |"
                )
            lines.append("")

        lines.extend(_render_recommendations_markdown(report.recommendations))
        return "\n".join(lines) + "\n"

    # Terminal format
    lines = [
        "=== RBE / Bazel BEP Diagnostics ===",
        f"Source:           {report.source_file}",
    ]
    if report.build_id:
        lines.append(f"Build ID:         {report.build_id}")
    if report.command:
        lines.append(f"Command:          bazel {report.command}")
    lines.extend(
        [
            f"Total Actions:    {report.total_actions} "
            f"(cached: {report.cached_actions}, remote: {report.remote_executed_actions}, "
            f"local: {report.local_executed_actions}, failed: {report.failed_actions})",
            f"Cache Hit Rate:   {report.cache_hit_rate_pct:.1f}%",
            f"Build Duration:   {_format_duration_ms(report.total_build_duration_ms)}",
            f"Queue vs Exec:    {_format_duration_ms(report.total_queue_time_ms)} queue "
            f"({report.queue_time_share_pct:.1f}%) / "
            f"{_format_duration_ms(report.total_execution_time_ms)} exec",
            "",
        ]
    )

    if report.slowest_actions:
        lines.append("Slowest Actions:")
        for action in report.slowest_actions:
            lines.append(
                f"  - {action.mnemonic:18s} {_format_duration_ms(action.duration_ms):>8s} "
                f"[{action.runner:12s}] {action.target_label}"
            )
        lines.append("")

    lines.extend(_render_recommendations_terminal(report.recommendations))
    return "\n".join(lines) + "\n"


def render_buildkit_report(report: BuildKitReport, fmt: OutputFormat) -> str:
    """Render a Docker BuildKit report in terminal, JSON, or Markdown format."""
    if fmt == OutputFormat.JSON:
        return json.dumps(report.to_dict(), indent=2)

    if fmt == OutputFormat.MARKDOWN:
        emoji = _status_emoji(report.cache_hit_rate_pct, report.failed_steps)
        lines = [
            f"## {emoji} Docker BuildKit Diagnostics Report",
            "",
            f"- **Log Source:** `{report.source_file}`",
        ]
        if report.layers_file:
            lines.append(f"- **Layers Source:** `{report.layers_file}`")
        lines.extend(
            [
                "",
                "| Metric | Value |",
                "| --- | ---: |",
                f"| Total Build Steps | {report.total_steps} |",
                (
                    f"| Cache Hit Rate | **{report.cache_hit_rate_pct:.1f}%** "
                    f"({report.cached_steps}/{report.total_steps}) |"
                ),
                f"| Rebuilt Steps | {report.rebuilt_steps} |",
                f"| Failed Steps | {report.failed_steps} |",
                f"| Cumulative Step Duration | {report.total_duration_s:.2f}s |",
            ]
        )
        if report.total_image_size_bytes > 0:
            lines.append(
                f"| Total OCI Image Size | {_format_bytes(report.total_image_size_bytes)} |"
            )
        lines.append("")

        if report.stage_summaries:
            lines.extend(
                [
                    "### Per-Stage Cache Breakdown",
                    "",
                    "| Stage | Cached | Rebuilt | Hit Rate | Duration |",
                    "| --- | ---: | ---: | ---: | ---: |",
                ]
            )
            for stage in report.stage_summaries:
                lines.append(
                    f"| `{stage.stage}` | {stage.cached_steps} | {stage.rebuilt_steps} "
                    f"| {stage.cache_hit_rate_pct:.1f}% | {stage.duration_s:.2f}s |"
                )
            lines.append("")

        if report.slowest_steps:
            lines.extend(
                [
                    "### Slowest Build Steps",
                    "",
                    "| Step | Stage | Status | Duration | Command |",
                    "| ---: | --- | --- | ---: | --- |",
                ]
            )
            for step in report.slowest_steps:
                cmd = step.command.replace("|", "\\|")
                lines.append(
                    f"| #{step.step_id} | `{step.stage}` | `{step.status}` "
                    f"| {step.duration_s:.2f}s | `{cmd}` |"
                )
            lines.append("")

        if report.largest_layers:
            lines.extend(
                [
                    "### Largest OCI Image Layers",
                    "",
                    "| Digest | Size | Created By |",
                    "| --- | ---: | --- |",
                ]
            )
            for layer in report.largest_layers:
                created = layer.created_by.replace("|", "\\|") or "-"
                lines.append(
                    f"| `{layer.digest[:19]}` | {_format_bytes(layer.size_bytes)} | `{created}` |"
                )
            lines.append("")

        lines.extend(_render_recommendations_markdown(report.recommendations))
        return "\n".join(lines) + "\n"

    # Terminal format
    lines = [
        "=== Docker BuildKit Diagnostics ===",
        f"Log Source:       {report.source_file}",
    ]
    if report.layers_file:
        lines.append(f"Layers Source:    {report.layers_file}")
    lines.extend(
        [
            f"Build Steps:      {report.total_steps} "
            f"(cached: {report.cached_steps}, rebuilt: {report.rebuilt_steps}, "
            f"failed: {report.failed_steps})",
            f"Cache Hit Rate:   {report.cache_hit_rate_pct:.1f}%",
            f"Step Duration:    {report.total_duration_s:.2f}s",
        ]
    )
    if report.total_image_size_bytes > 0:
        lines.append(f"Total Image Size: {_format_bytes(report.total_image_size_bytes)}")
    lines.append("")

    if report.stage_summaries:
        lines.append("Per-Stage Cache Breakdown:")
        for stage in report.stage_summaries:
            lines.append(
                f"  - {stage.stage:14s} {stage.cache_hit_rate_pct:5.1f}% hit "
                f"({stage.cached_steps}/{stage.total_steps} cached, {stage.duration_s:.2f}s)"
            )
        lines.append("")

    if report.slowest_steps:
        lines.append("Slowest Build Steps:")
        for step in report.slowest_steps:
            lines.append(
                f"  - #{step.step_id:<3d} [{step.stage:10s}] {step.duration_s:6.2f}s "
                f"({step.status:6s}) {step.command}"
            )
        lines.append("")

    if report.largest_layers:
        lines.append("Largest OCI Image Layers:")
        for layer in report.largest_layers:
            created = f" — {layer.created_by}" if layer.created_by else ""
            lines.append(
                f"  - {layer.digest[:19]}  {_format_bytes(layer.size_bytes):>9s}{created}"
            )
        lines.append("")

    lines.extend(_render_recommendations_terminal(report.recommendations))
    return "\n".join(lines) + "\n"
