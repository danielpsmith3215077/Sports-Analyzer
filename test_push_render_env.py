"""
The Render env push script must not carry live license tokens.

Sports-Analyzer is a public repository. Access tokens belong in
.env.local (OWNER_ACCESS_TOKEN / DEMO_ACCESS_TOKEN), which the script
already loads and which git ignores.
"""

import re
from pathlib import Path


SCRIPT = Path(__file__).resolve().parent / "scripts" / "push_render_env.sh"


def test_no_hardcoded_license_tokens():
    text = SCRIPT.read_text()
    hardcoded = re.findall(
        r'^(?:OWNER|DEMO)="[A-Za-z0-9_-]{20,}"',
        text,
        flags=re.MULTILINE,
    )
    assert hardcoded == []
    assert "OWNER_ACCESS_TOKEN" in text
    assert "DEMO_ACCESS_TOKEN" in text
    assert "Not polling /validate" in text


if __name__ == "__main__":
    test_no_hardcoded_license_tokens()
    print("ok")
