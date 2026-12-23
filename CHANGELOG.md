# Changelog

All notable changes to `rbe-buildkit-doctor` are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.2.0] - 2026-12-23

### Changed
- Lowered minimum supported Python version from `>=3.13` to `>=3.11` for broader CI and developer compatibility.
- Added `rbe-buildkit-doctor` console script alias alongside `rbe-doctor` for 1-command `uvx rbe-buildkit-doctor` execution.
- Shortened `action.yml` description to `<125` characters for GitHub Marketplace publishing compliance.
- Added `[project.urls]` metadata (`Homepage`, `Repository`, `Issues`, `Marketplace`, `Changelog`) in `pyproject.toml`.

### Added
- Automated PyPI Trusted Publisher (OIDC) release workflow (`.github/workflows/release.yml`) triggered on `v*` tags.
- `CONTRIBUTING.md`, `CHANGELOG.md`, and structured GitHub Issue Templates (bug report & feature request).
- Real `$GITHUB_STEP_SUMMARY` preview screenshot (`docs/step-summary-preview.png`) embedded in `README.md`.
- GitHub Marketplace badge, `uvx` quickstart, sticky PR comment workflow example, and competitive comparison table in `README.md`.

## [0.1.0] - 2026-04-01

### Added
- **Bazel RBE / BEP Analyzer (`analyze-bep`):** Parses Bazel Build Event Protocol NDJSON and JSON arrays to compute remote cache hit rate, queue vs. execution time split, slowest critical-path actions, mnemonic breakdown, and `RBE-001`–`RBE-005` recommendations.
- **Docker BuildKit & OCI Layer Analyzer (`analyze-buildkit`):** Parses BuildKit `--progress=plain` logs and optional OCI image layer manifests to compute per-stage cache hit rates, slowest steps, largest layers, and `BK-001`–`BK-005` recommendations (including cache-busting `COPY . .` detection).
- **Reporters & CI Gate:** Terminal, JSON, and GitHub Actions Markdown output formats with `--min-cache-hit-rate` threshold enforcement (exit code `2`).
- **Reusable Composite GitHub Action (`action.yml`):** Publishes diagnostics directly to `$GITHUB_STEP_SUMMARY` and exposes `cache-hit-rate`, `report-json-path`, and `report-markdown-path` outputs.
- **Zero-Dependency Architecture:** Pure Python stdlib implementation with offline `pytest` suite and `ruff` CI workflow.

[Unreleased]: https://github.com/prafful13/rbe-buildkit-doctor/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/prafful13/rbe-buildkit-doctor/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/prafful13/rbe-buildkit-doctor/releases/tag/v0.1.0
