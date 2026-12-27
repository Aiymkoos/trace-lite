"""README обещает конкретные числа и файлы. Проверяем, что это правда."""
import re

from conftest import ROOT

from tracelite import config

README = (ROOT / "README.md").read_text(encoding="utf-8")


def test_scores_in_the_table_match_config():
    for kind, base in config.SCHEME_BASE.items():
        assert re.search(rf"\| {kind} \|.*\| {base} \|", README), kind


def test_all_libraries_are_listed():
    lines = (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
    for line in lines:
        if line and not line.startswith("#"):
            name, version = line.split("==")
            assert name in README and version


def test_ai_tools_and_settings_are_listed():
    for word in ("Claude", "Ollama", "TRACE_AI_URL", config.AI_URL, config.AI_MODEL):
        assert word in README


def test_columns_and_model_are_described():
    for name in config.REQUIRED_COLUMNS:
        assert f"`{name}`" in README
    assert f"ollama pull {config.AI_MODEL}" in README and f"{config.AI_MAX_LETTERS} знаков" in README


def test_streamlit_does_not_ask_for_an_email():
    settings = (ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8")
    assert "showEmailPrompt = false" in settings and "gatherUsageStats = false" in settings


def test_every_file_in_the_scheme_exists():
    """Список файлов в «Как устроено». app.py пишет второй участник, про него в README сказано отдельно."""
    scheme = README.split("## Как устроено")[1].split("```")[1]
    for name in re.findall(r"[\w/-]+\.(?:py|md)\b", scheme):
        found = (ROOT / name).exists() or (ROOT / "tracelite" / name).exists()
        assert found or (name == "app.py" and "пока не добавлен" in scheme), name


def test_no_forbidden_words_in_texts_for_the_screen():
    """Смотрим исходный код: слова могли прятаться в редких фразах, которых нет в наших данных."""
    for path in (ROOT / "tracelite").rglob("*.py"):
        code = path.read_text(encoding="utf-8")
        assert not re.search(r"виновен|мошенник|заблокировать", code, re.IGNORECASE), path.name
