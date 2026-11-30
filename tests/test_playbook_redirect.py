"""#128: an archived playbook leaves a redirect stub behind; the parser must
follow it instead of reading the stub and finding no sideboard plans.

Run: python tests/test_playbook_redirect.py
"""
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from apl.playbook_parser import _read_html  # noqa: E402

STUB = ('<html><head><title>Moved</title>'
        '<meta http-equiv="refresh" content="0; url=../archive/2026/modern/x-playbook.html">'
        '</head><body>moved</body></html>')


def test_stub_is_followed():
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        (root / "modern").mkdir()
        (root / "archive/2026/modern").mkdir(parents=True)
        (root / "archive/2026/modern/x-playbook.html").write_text("<html>REAL</html>", encoding="utf-8")
        (root / "modern/x-playbook.html").write_text(STUB, encoding="utf-8")
        assert "REAL" in _read_html(str(root / "modern/x-playbook.html"))


def test_missing_target_and_normal_page_are_read_as_is():
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        (root / "a.html").write_text(STUB, encoding="utf-8")          # target does not exist
        assert "moved" in _read_html(str(root / "a.html"))
        (root / "b.html").write_text("<html>plain</html>", encoding="utf-8")
        assert "plain" in _read_html(str(root / "b.html"))


if __name__ == "__main__":
    test_stub_is_followed()
    test_missing_target_and_normal_page_are_read_as_is()
    print("test_playbook_redirect: OK")
