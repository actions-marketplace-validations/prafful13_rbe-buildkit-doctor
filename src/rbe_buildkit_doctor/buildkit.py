"""Docker BuildKit --progress=plain log and OCI image layer diagnostics analyzer."""

from __future__ import annotations

import json
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from rbe_buildkit_doctor.models import (
    BuildKitReport,
    BuildKitStep,
    LayerMetric,
    Recommendation,
    Severity,
    StageSummary,
)

# Matches: #12 [builder 3/6] COPY . .
_STEP_HEADER_RE = re.compile(
    r"^#(?P<id>\d+)\s+\[(?P<stage_spec>[^\]]+)\]\s+(?P<command>.+?)\s*$"
)
# Matches: #12 CACHED
_STEP_CACHED_RE = re.compile(r"^#(?P<id>\d+)\s+CACHED\s*$")
# Matches: #12 DONE 4.2s
_STEP_DONE_RE = re.compile(r"^#(?P<id>\d+)\s+DONE\s+(?P<duration>\d+(?:\.\d+)?)s\s*$")
# Matches: #12 ERROR: ...
_STEP_ERROR_RE = re.compile(r"^#(?P<id>\d+)\s+ERROR(?::|\s).*$")

# Matches broad context copies like "COPY . .", "COPY . /app", "ADD . /src"
_BROAD_COPY_RE = re.compile(
    r"^(?:COPY|ADD)\s+(?:--[^\s]+\s+)*(?:\.|\/?\./)\s+\S+",
    re.IGNORECASE,
)
# Matches common dependency installation commands
_DEP_INSTALL_RE = re.compile(
    r"\b(?:pip\s+install|uv\s+sync|uv\s+pip\s+install|poetry\s+install|"
    r"npm\s+(?:ci|install)|yarn\s+install|pnpm\s+install|"
    r"apt-get\s+install|apk\s+add|go\s+mod\s+download|"
    r"cargo\s+(?:build|fetch)|mvn\s+|gradle\s+|bundle\s+install)\b",
    re.IGNORECASE,
)

_IGNORED_STAGES = {"internal", "auth", "exporting"}
_SLOW_STEP_THRESHOLD_S = 30.0
_BLOATED_LAYER_THRESHOLD_BYTES = 100 * 1024 * 1024  # 100 MiB
_BLOATED_IMAGE_THRESHOLD_BYTES = 500 * 1024 * 1024  # 500 MiB


@dataclass
class _MutableStep:
    step_id: int
    stage: str
    command: str
    cached: bool = False
    duration_s: float = 0.0
    status: str = "DONE"


def _extract_stage_name(stage_spec: str) -> str:
    tokens = stage_spec.strip().split()
    if not tokens:
        return "default"
    # Formats: "builder 2/5", "linux/amd64 builder 2/5", "internal", "stage-0 1/4"
    if len(tokens) >= 2 and "/" in tokens[-1] and tokens[-1].replace("/", "").isdigit():
        return tokens[-2]
    return tokens[0]


def _parse_oci_layers(layers_text: str) -> list[LayerMetric]:
    data = json.loads(layers_text)
    raw_layers: list[dict[str, Any]] = []

    if isinstance(data, dict) and isinstance(data.get("layers"), list):
        raw_layers = [item for item in data["layers"] if isinstance(item, dict)]
    elif isinstance(data, list):
        raw_layers = [item for item in data if isinstance(item, dict)]
    else:
        raise ValueError("Unsupported OCI layer JSON format. Expected a list or {layers: [...]}.")

    layers: list[LayerMetric] = []
    for idx, entry in enumerate(raw_layers):
        digest = str(entry.get("digest") or entry.get("Id") or f"layer-{idx + 1}")
        size_val = entry.get("size_bytes", entry.get("size", entry.get("Size", 0)))
        try:
            size_bytes = int(size_val)
        except (TypeError, ValueError):
            size_bytes = 0
        media_type = str(
            entry.get("media_type")
            or entry.get("mediaType")
            or "application/vnd.oci.image.layer.v1.tar+gzip"
        )
        annotations = entry.get("annotations") if isinstance(entry.get("annotations"), dict) else {}
        created_by = str(
            entry.get("created_by")
            or entry.get("CreatedBy")
            or annotations.get("org.opencontainers.image.title")
            or annotations.get("created_by")
            or ""
        )
        layers.append(
            LayerMetric(
                digest=digest,
                size_bytes=max(size_bytes, 0),
                media_type=media_type,
                created_by=created_by,
            )
        )
    return layers


def _detect_copy_before_install(
    steps: list[BuildKitStep],
) -> list[tuple[str, BuildKitStep, BuildKitStep]]:
    """Detect stages where a broad COPY/ADD . precedes a dependency install step."""
    by_stage: dict[str, list[BuildKitStep]] = defaultdict(list)
    for step in steps:
        by_stage[step.stage].append(step)

    findings: list[tuple[str, BuildKitStep, BuildKitStep]] = []
    for stage, stage_steps in by_stage.items():
        broad_copy_step: BuildKitStep | None = None
        for step in stage_steps:
            if broad_copy_step is None and _BROAD_COPY_RE.search(step.command):
                broad_copy_step = step
            elif broad_copy_step is not None and _DEP_INSTALL_RE.search(step.command):
                findings.append((stage, broad_copy_step, step))
                break
    return findings


def _generate_buildkit_recommendations(
    *,
    steps: list[BuildKitStep],
    total_steps: int,
    cached_steps: int,
    failed_steps: int,
    cache_hit_rate_pct: float,
    slowest_steps: list[BuildKitStep],
    largest_layers: list[LayerMetric],
    total_image_size_bytes: int,
) -> list[Recommendation]:
    recommendations: list[Recommendation] = []

    if failed_steps > 0:
        recommendations.append(
            Recommendation(
                code="BK-005",
                severity=Severity.CRITICAL,
                title=f"{failed_steps} BuildKit step(s) failed",
                detail="One or more Dockerfile instructions exited with an error.",
                suggestion=(
                    "Resolve failing build steps before evaluating downstream cache performance."
                ),
            )
        )

    for stage, copy_step, install_step in _detect_copy_before_install(steps):
        recommendations.append(
            Recommendation(
                code="BK-001",
                severity=Severity.CRITICAL,
                title=f"Cache-busting COPY before dependency install in stage '{stage}'",
                detail=(
                    f"Step #{copy_step.step_id} (`{copy_step.command}`) runs before "
                    f"step #{install_step.step_id} (`{install_step.command}`). Any source file "
                    "change invalidates the dependency installation layer."
                ),
                suggestion=(
                    "Copy only lockfiles/manifests first (e.g., `COPY pyproject.toml uv.lock ./` "
                    "or `COPY package*.json ./`), install dependencies, and move `COPY . .` "
                    "after dependency installation."
                ),
            )
        )

    if total_steps > 0:
        if cache_hit_rate_pct < 40.0:
            recommendations.append(
                Recommendation(
                    code="BK-002",
                    severity=Severity.CRITICAL,
                    title=f"Low BuildKit layer cache hit rate ({cache_hit_rate_pct:.1f}%)",
                    detail=(
                        f"Only {cached_steps}/{total_steps} build steps were served from cache."
                    ),
                    suggestion=(
                        "Enable external BuildKit cache (`cache-from: type=gha`, "
                        "`cache-to: type=gha,mode=max`) and order volatile layers last."
                    ),
                )
            )
        elif cache_hit_rate_pct < 70.0:
            recommendations.append(
                Recommendation(
                    code="BK-002",
                    severity=Severity.WARNING,
                    title=f"Moderate BuildKit layer cache hit rate ({cache_hit_rate_pct:.1f}%)",
                    detail=f"{cached_steps}/{total_steps} build steps were served from cache.",
                    suggestion=(
                        "Audit rebuilt stages for unnecessary build-arg invalidation or broad "
                        "COPY instructions, and use `.dockerignore` to exclude untracked files."
                    ),
                )
            )

    slow_rebuilt = [
        step
        for step in slowest_steps
        if not step.cached and step.duration_s >= _SLOW_STEP_THRESHOLD_S
    ]
    if slow_rebuilt:
        top = slow_rebuilt[0]
        recommendations.append(
            Recommendation(
                code="BK-003",
                severity=Severity.WARNING,
                title=f"Slow uncached step in stage '{top.stage}' ({top.duration_s:.1f}s)",
                detail=(
                    f"Step #{top.step_id} (`{top.command}`) took {top.duration_s:.1f}s to rebuild."
                ),
                suggestion=(
                    "Use BuildKit cache mounts "
                    "(e.g., `RUN --mount=type=cache,target=/root/.cache/uv ...`) "
                    "so package downloads and compiler artifacts persist across rebuilds."
                ),
            )
        )

    bloated_layers = [
        layer for layer in largest_layers if layer.size_bytes >= _BLOATED_LAYER_THRESHOLD_BYTES
    ]
    if bloated_layers or total_image_size_bytes >= _BLOATED_IMAGE_THRESHOLD_BYTES:
        top_layer = largest_layers[0] if largest_layers else None
        detail = (
            f"Total image size is {total_image_size_bytes / (1024 * 1024):.1f} MiB"
            + (
                f"; largest layer `{top_layer.digest[:19]}` is "
                f"{top_layer.size_bytes / (1024 * 1024):.1f} MiB."
                if top_layer
                else "."
            )
        )
        recommendations.append(
            Recommendation(
                code="BK-004",
                severity=Severity.WARNING,
                title="Bloated container image layer(s) detected",
                detail=detail,
                suggestion=(
                    "Use multi-stage builds with a slim/distroless runtime base, remove package "
                    "manager caches in the same `RUN` layer, and exclude build toolchains from "
                    "the final stage."
                ),
            )
        )

    if not recommendations:
        recommendations.append(
            Recommendation(
                code="BK-000",
                severity=Severity.INFO,
                title="Healthy BuildKit build profile",
                detail=(
                    f"Layer cache hit rate is {cache_hit_rate_pct:.1f}% with no cache-busting "
                    "anti-patterns or oversized layers detected."
                ),
                suggestion="No immediate Dockerfile optimizations required.",
            )
        )

    return recommendations


def analyze_buildkit_text(
    text: str,
    *,
    layers_text: str | None = None,
    source_file: str = "<stdin>",
    layers_file: str | None = None,
    top_n: int = 5,
) -> BuildKitReport:
    """Parse and analyze a BuildKit --progress=plain log and optional OCI layer JSON."""
    stripped = text.strip()
    if not stripped:
        raise ValueError("BuildKit input is empty.")

    # Allow passing an OCI layer JSON directly as the primary input if no plain log is present.
    if stripped.startswith("{") or stripped.startswith("["):
        layers = _parse_oci_layers(stripped)
        largest_layers = sorted(layers, key=lambda layer: layer.size_bytes, reverse=True)[
            : max(top_n, 1)
        ]
        total_image_size_bytes = sum(layer.size_bytes for layer in layers)
        recommendations = _generate_buildkit_recommendations(
            steps=[],
            total_steps=0,
            cached_steps=0,
            failed_steps=0,
            cache_hit_rate_pct=0.0,
            slowest_steps=[],
            largest_layers=largest_layers,
            total_image_size_bytes=total_image_size_bytes,
        )
        return BuildKitReport(
            source_file=source_file,
            layers_file=source_file,
            total_steps=0,
            cached_steps=0,
            rebuilt_steps=0,
            failed_steps=0,
            cache_hit_rate_pct=0.0,
            total_duration_s=0.0,
            stage_summaries=[],
            slowest_steps=[],
            largest_layers=largest_layers,
            total_image_size_bytes=total_image_size_bytes,
            recommendations=recommendations,
        )

    step_map: dict[int, _MutableStep] = {}
    step_order: list[int] = []

    for raw_line in stripped.splitlines():
        line = raw_line.strip()
        if not line.startswith("#"):
            continue

        header_match = _STEP_HEADER_RE.match(line)
        if header_match:
            step_id = int(header_match.group("id"))
            stage = _extract_stage_name(header_match.group("stage_spec"))
            command = header_match.group("command").strip()
            if step_id not in step_map:
                step_map[step_id] = _MutableStep(step_id=step_id, stage=stage, command=command)
                step_order.append(step_id)
            continue

        cached_match = _STEP_CACHED_RE.match(line)
        if cached_match:
            step_id = int(cached_match.group("id"))
            if step_id in step_map:
                step_map[step_id].cached = True
                step_map[step_id].status = "CACHED"
            continue

        done_match = _STEP_DONE_RE.match(line)
        if done_match:
            step_id = int(done_match.group("id"))
            if step_id in step_map:
                step_map[step_id].duration_s = float(done_match.group("duration"))
                if not step_map[step_id].cached:
                    step_map[step_id].status = "DONE"
            continue

        error_match = _STEP_ERROR_RE.match(line)
        if error_match:
            step_id = int(error_match.group("id"))
            if step_id in step_map:
                step_map[step_id].status = "ERROR"

    all_steps = [
        BuildKitStep(
            step_id=step_map[sid].step_id,
            stage=step_map[sid].stage,
            command=step_map[sid].command,
            cached=step_map[sid].cached,
            duration_s=step_map[sid].duration_s,
            status=step_map[sid].status,
        )
        for sid in step_order
    ]

    if not all_steps:
        raise ValueError(
            "No BuildKit steps found. Ensure logs were captured with `--progress=plain`."
        )

    user_steps = [s for s in all_steps if s.stage.lower() not in _IGNORED_STAGES]
    analyzed_steps = user_steps if user_steps else all_steps

    total_steps = len(analyzed_steps)
    cached_steps = sum(1 for s in analyzed_steps if s.cached)
    failed_steps = sum(1 for s in analyzed_steps if s.status == "ERROR")
    rebuilt_steps = total_steps - cached_steps
    cache_hit_rate_pct = (cached_steps / total_steps * 100.0) if total_steps > 0 else 0.0
    total_duration_s = sum(s.duration_s for s in analyzed_steps)

    by_stage: dict[str, list[BuildKitStep]] = defaultdict(list)
    for step in analyzed_steps:
        by_stage[step.stage].append(step)

    stage_summaries: list[StageSummary] = []
    for stage, stage_steps in by_stage.items():
        s_total = len(stage_steps)
        s_cached = sum(1 for s in stage_steps if s.cached)
        s_rebuilt = s_total - s_cached
        s_hit_rate = (s_cached / s_total * 100.0) if s_total > 0 else 0.0
        s_duration = sum(s.duration_s for s in stage_steps)
        stage_summaries.append(
            StageSummary(
                stage=stage,
                total_steps=s_total,
                cached_steps=s_cached,
                rebuilt_steps=s_rebuilt,
                cache_hit_rate_pct=s_hit_rate,
                duration_s=s_duration,
            )
        )

    slowest_steps = sorted(analyzed_steps, key=lambda s: s.duration_s, reverse=True)[
        : max(top_n, 1)
    ]

    largest_layers: list[LayerMetric] = []
    total_image_size_bytes = 0
    if layers_text is not None:
        layers = _parse_oci_layers(layers_text)
        total_image_size_bytes = sum(layer.size_bytes for layer in layers)
        largest_layers = sorted(layers, key=lambda layer: layer.size_bytes, reverse=True)[
            : max(top_n, 1)
        ]

    recommendations = _generate_buildkit_recommendations(
        steps=analyzed_steps,
        total_steps=total_steps,
        cached_steps=cached_steps,
        failed_steps=failed_steps,
        cache_hit_rate_pct=cache_hit_rate_pct,
        slowest_steps=slowest_steps,
        largest_layers=largest_layers,
        total_image_size_bytes=total_image_size_bytes,
    )

    return BuildKitReport(
        source_file=source_file,
        layers_file=layers_file,
        total_steps=total_steps,
        cached_steps=cached_steps,
        rebuilt_steps=rebuilt_steps,
        failed_steps=failed_steps,
        cache_hit_rate_pct=cache_hit_rate_pct,
        total_duration_s=total_duration_s,
        stage_summaries=stage_summaries,
        slowest_steps=slowest_steps,
        largest_layers=largest_layers,
        total_image_size_bytes=total_image_size_bytes,
        recommendations=recommendations,
    )


def analyze_buildkit_file(
    path: str | Path,
    *,
    layers_path: str | Path | None = None,
    top_n: int = 5,
) -> BuildKitReport:
    """Read and analyze a BuildKit log file and optional OCI layer JSON file."""
    log_path = Path(path)
    log_text = log_path.read_text(encoding="utf-8")

    layers_text: str | None = None
    layers_file: str | None = None
    if layers_path is not None:
        lp = Path(layers_path)
        layers_text = lp.read_text(encoding="utf-8")
        layers_file = str(lp)

    return analyze_buildkit_text(
        log_text,
        layers_text=layers_text,
        source_file=str(log_path),
        layers_file=layers_file,
        top_n=top_n,
    )
