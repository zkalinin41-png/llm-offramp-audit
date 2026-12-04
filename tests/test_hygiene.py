from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_SKIP = {".git", ".venv", "venv", "__pycache__", ".mypy_cache", ".ruff_cache", ".pytest_cache"}


def test_repository_has_no_em_dash() -> None:
    offenders: list[str] = []
    for path in _ROOT.rglob("*"):
        if not path.is_file():
            continue
        if any(part in _SKIP for part in path.parts):
            continue
        if path.suffix.lower() in {".png", ".gif", ".jpg", ".jpeg", ".webp", ".pyc"}:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        if "\u2014" in text:
            offenders.append(str(path.relative_to(_ROOT)))
    assert offenders == []
