.PHONY: cases test guards
cases:  ; uv run python -m data.generator.build
test:   ; uv run pytest -q -n auto
guards: ; uv run pytest -q tests/guards
