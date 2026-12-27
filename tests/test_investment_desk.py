"""Summary, quarterly plan and research index: contracts of the deployed files."""
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run(*command):
    return subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=120, check=False)


def test_node_contracts():
    assert shutil.which("node"), "Node is required to validate the deployed JavaScript"
    result = run("node", "--test", "tests/investment_desk.test.cjs", "tests/ai_review.test.cjs")
    assert result.returncode == 0, result.stdout + result.stderr


def test_research_index_is_what_its_inputs_produce():
    result = run(sys.executable, "scripts/build_research_index.py", "build", "--check")
    assert result.returncode == 0, result.stdout + result.stderr


def test_the_page_needs_no_file_the_sealed_deployment_does_not_copy():
    """pages.yml stages three page files; anything else must come from the repository."""
    html = (ROOT / "index.html").read_text()
    assert html.count("<script") == 1 and html.count('rel="stylesheet"') == 1
    assert 'location.hostname.endsWith("github.io")' in (ROOT / "app.js").read_text()
    assert "docs/research-index" not in (ROOT / ".github/workflows/pages.yml").read_text()
