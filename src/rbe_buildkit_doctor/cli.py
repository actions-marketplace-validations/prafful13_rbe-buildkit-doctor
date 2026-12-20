"""Command-line interface for rbe-buildkit-doctor (`rbe-doctor`)."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from rbe_buildkit_doctor import __version__
from rbe_buildkit_doctor.bep import analyze_bep_file
from rbe_buildkit_doctor.buildkit import analyze_buildkit_file
from rbe_buildkit_doctor.reporter import (
    OutputFormat,
    check_thresholds,
    render_bep_report,
    render_buildkit_report,
)


def _add_common_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--format",
        dest="output_format",
        type=OutputFormat,
        choices=list(OutputFormat),
        default=OutputFormat.TERMINAL,
        help="Report output format (default: terminal).",
    )
    parser.add_argument(
        "--top",
        type=int,
        default=5,
        help="Number of slowest actions/steps or largest layers to display (default: 5).",
    )
    parser.add_argument(
        "--min-cache-hit-rate",
        type=float,
        default=None,
        help="Optional CI gate: exit with code 2 if cache hit rate (%%) is below this threshold.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Optional file path to write the rendered report instead of stdout.",
    )


def build_parser() -> argparse.ArgumentParser:
    """Construct the CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="rbe-doctor",
        description="Diagnostics CLI for Bazel RBE/BEP logs and Docker BuildKit builds.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")

    subparsers = parser.add_subparsers(dest="command", required=True)

    bep_parser = subparsers.add_parser(
        "analyze-bep",
        help="Analyze a Bazel Build Event Protocol (BEP) NDJSON/JSON log.",
    )
    bep_parser.add_argument("file", type=Path, help="Path to the Bazel BEP .json/.ndjson file.")
    _add_common_arguments(bep_parser)

    bk_parser = subparsers.add_parser(
        "analyze-buildkit",
        help="Analyze a Docker BuildKit --progress=plain log and optional OCI layer JSON.",
    )
    bk_parser.add_argument(
        "file",
        type=Path,
        help="Path to the BuildKit --progress=plain log (or standalone OCI layer JSON).",
    )
    bk_parser.add_argument(
        "--layers",
        type=Path,
        default=None,
        help="Optional path to an OCI image manifest / layer JSON summary.",
    )
    _add_common_arguments(bk_parser)

    return parser


def _emit_output(rendered: str, output_path: Path | None) -> None:
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(rendered, encoding="utf-8")
    else:
        sys.stdout.write(rendered)


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint returning process exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "analyze-bep":
            bep_report = analyze_bep_file(args.file, top_n=args.top)
            rendered = render_bep_report(bep_report, args.output_format)
            _emit_output(rendered, args.output)
            if not check_thresholds(bep_report.cache_hit_rate_pct, args.min_cache_hit_rate):
                sys.stderr.write(
                    f"Threshold failed: RBE cache hit rate {bep_report.cache_hit_rate_pct:.1f}% "
                    f"< required {args.min_cache_hit_rate:.1f}%.\n"
                )
                return 2
            return 0

        if args.command == "analyze-buildkit":
            bk_report = analyze_buildkit_file(
                args.file,
                layers_path=args.layers,
                top_n=args.top,
            )
            rendered = render_buildkit_report(bk_report, args.output_format)
            _emit_output(rendered, args.output)
            if not check_thresholds(bk_report.cache_hit_rate_pct, args.min_cache_hit_rate):
                sys.stderr.write(
                    "Threshold failed: BuildKit cache hit rate "
                    f"{bk_report.cache_hit_rate_pct:.1f}% "
                    f"< required {args.min_cache_hit_rate:.1f}%.\n"
                )
                return 2
            return 0
    except (OSError, ValueError) as exc:
        sys.stderr.write(f"Error: {exc}\n")
        return 1

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
