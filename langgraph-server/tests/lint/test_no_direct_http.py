"""禁止 apps/bot8p/skills/**/*.py 出现 httpx. / requests."""
import re
from pathlib import Path
import pytest

SKILL_DIR = Path(__file__).parent.parent.parent / "apps" / "bot8p" / "skills"
PATTERN = re.compile(r"\bhttpx\.|\brequests\.")

@pytest.mark.parametrize("path", list(SKILL_DIR.rglob("*.py")))
def test_no_direct_http_in_skill(path: Path):
    src = path.read_text(encoding="utf-8")
    matches = [m.group(0) for m in PATTERN.finditer(src) if "# noqa: direct-http" not in src]
    assert not matches, f"{path}: direct HTTP call found: {matches}"
