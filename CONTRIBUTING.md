# Contributing to `rbe-buildkit-doctor`

Thank you for your interest in contributing to `rbe-buildkit-doctor`! Whether you are reporting a bug, adding a new Bazel BEP or BuildKit diagnostic rule, or improving documentation, contributions are welcome.

## Development Setup

`rbe-buildkit-doctor` targets **Python 3.11+** with zero runtime dependencies and uses [`uv`](https://docs.astral.sh/uv/), [`ruff`](https://docs.astral.sh/ruff/), and [`pytest`](https://docs.pytest.org/).

```bash
git clone https://github.com/prafful13/rbe-buildkit-doctor.git
cd rbe-buildkit-doctor
uv sync --all-groups
```

## Running Checks Locally

```bash
# Lint with ruff
uv run ruff check .

# Run the offline unit test suite
uv run pytest -v

# Smoke-test the CLI against synthetic examples
uv run rbe-doctor analyze-bep examples/sample_bep.ndjson
uv run rbe-doctor analyze-buildkit examples/sample_buildkit.log \
  --layers examples/sample_oci_layers.json
```

Or use the provided `Makefile`:

```bash
make check
make demo
```

## Guidelines

- **Zero runtime dependencies:** Keep `src/rbe_buildkit_doctor/` strictly on the Python 3.11+ standard library so the CLI and GitHub Action remain fast, deterministic, and offline-capable.
- **Strict typing & formatting:** Use `from __future__ import annotations`, full type hints, and ensure `uv run ruff check .` passes cleanly.
- **Deterministic offline tests:** Add unit tests in `tests/` for every new parser case, diagnostic rule (`RBE-xxx` / `BK-xxx`), or reporter change. Avoid live network calls in tests.
- **Sanitized fixtures:** Never commit real customer logs, secrets, tokens, or private repository paths in `examples/` or `tests/`.

## Submitting a Pull Request

1. Fork the repository and create a descriptive feature branch (`git checkout -b feat/bk-006-apt-cache-check`).
2. Make your changes with unit tests and update `README.md` / `CHANGELOG.md` if adding a new rule or CLI flag.
3. Verify `uv run ruff check . && uv run pytest -v` passes with zero warnings or failures.
4. Open a Pull Request describing the motivation, behavior changes, and test coverage.
