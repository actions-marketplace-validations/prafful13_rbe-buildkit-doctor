.PHONY: sync lint format test demo check

sync:
	uv sync --all-groups

lint:
	uv run ruff check .

format:
	uv run ruff format .

test:
	uv run pytest

demo:
	uv run rbe-doctor analyze-bep examples/sample_bep.ndjson
	@echo ""
	uv run rbe-doctor analyze-buildkit examples/sample_buildkit.log --layers examples/sample_oci_layers.json

check: lint test
