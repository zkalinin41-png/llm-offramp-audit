.PHONY: check demo format

check:
	ruff check .
	ruff format --check .
	mypy --strict src/llm_offramp_audit
	pytest

format:
	ruff check --fix .
	ruff format .

demo:
	llm-offramp-audit --demo -o offramp-report
