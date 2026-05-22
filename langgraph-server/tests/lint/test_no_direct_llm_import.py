"""B14：禁止 apps/bot8p/skills/**/*.py 直接 import LLM client。
skill 层只能走 engine 注入的 LLM；直连 ChatOpenAI / ChatOllama / langchain_*
绕过 router / 限流 / 审计，属边界违规（PRD §A.2 + import-linter 契约 pytest 镜像）。
"""
import re
from pathlib import Path
import pytest

SKILL_DIR = Path(__file__).parent.parent.parent / "apps" / "bot8p" / "skills"
# 直连 LLM 的典型 import / 构造
PATTERN = re.compile(
    r"\b(ChatOpenAI|ChatOllama)\b"
    r"|from\s+langchain_openai"
    r"|from\s+langchain_community\.chat_models"
    r"|import\s+openai\b"
)

@pytest.mark.parametrize("path", list(SKILL_DIR.rglob("*.py")))
def test_no_direct_llm_import_in_skill(path: Path):
    src = path.read_text(encoding="utf-8")
    if "# noqa: direct-llm" in src:
        pytest.skip(f"{path}: explicit direct-llm exemption")
    matches = PATTERN.findall(src)
    assert not matches, f"{path}: direct LLM import found: {matches}"
