"""Exercise the JSON wrapper with a local stand-in for codex exec."""

import json
import subprocess
import sys

from tests.support import ROOT


def run_wrapper(tmp_path, response):
    # Keep the last message as text so duplicate names and JSON escapes reach the wrapper.
    codex = tmp_path / "codex"
    codex.write_text(f'''#!{sys.executable}
from pathlib import Path
import sys

output = Path(sys.argv[sys.argv.index("--output-last-message") + 1])
output.write_text({response!r}, encoding="utf-8")
''')
    codex.chmod(0o700)
    # Only the local stand-in can be found, even on a machine with Codex installed.
    environment = {"PATH": str(tmp_path), "PYTHONDONTWRITEBYTECODE": "1"}
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "codex-json-command.py")],
        input=json.dumps({"task": "revise-language", "feedback": "Adjust the colors."}),
        cwd=tmp_path, env=environment, capture_output=True, text=True, timeout=10,
    )


def assert_rejected(tmp_path, response, name):
    result = run_wrapper(tmp_path, response)
    assert result.returncode == 1, result
    assert result.stdout == ""
    assert "Traceback" not in result.stderr
    diagnostic = result.stderr.lower()
    assert any(term in diagnostic for term in (name, "duplicate", "repeat", "more than once")), result.stderr


def test_repeated_questions_cannot_erase_a_clarification(tmp_path):
    assert_rejected(tmp_path,
        '{"changes": {"/style/color/ink/$value": "#345678"}, '
        '"questions": ["Which heading?"], "questions": [], "summary": "Change the ink."}',
        "questions")


def test_escaped_questions_cannot_erase_a_clarification(tmp_path):
    assert_rejected(tmp_path,
        '{"changes": {"/style/color/paper/$value": "#f2eeda"}, '
        r'"questions": ["Which panel?"], "questi\u006fns": [], "summary": "Change the paper."}',
        "questions")


def test_repeated_changes_objects_are_rejected(tmp_path):
    assert_rejected(tmp_path,
        '{"changes": {"/style/color/ink/$value": "#173249"}, '
        '"changes": {"/style/color/ink/$value": "#295248"}, '
        '"questions": [], "summary": "Change the ink."}',
        "changes")


def test_repeated_change_pointer_is_rejected(tmp_path):
    assert_rejected(tmp_path,
        '{"changes": {"/style/color/ink/$value": "#334455", "/style/color/ink/$value": "#556677"}, '
        '"questions": [], "summary": "Change the ink."}',
        "/style/color/ink/$value")


def test_repeated_value_in_a_new_color_token_is_rejected(tmp_path):
    assert_rejected(tmp_path,
        '{"changes": {"/style/color/mist": {"$type": "color", "$value": "#ddeeff", "$value": "#ccddee"}}, '
        '"questions": [], "summary": "Add mist."}',
        "$value")


def test_repeated_color_in_a_gradient_stop_is_rejected_even_if_identical(tmp_path):
    assert_rejected(tmp_path,
        '{"changes": {"/style/background": {"fade": {"$type": "gradient", "$value": ['
        '{"color": "#334455", "color": "#334455", "position": 0}, {"color": "#556677", "position": 1}]}}}, '
        '"questions": [], "summary": "Add a gradient."}',
        "color")


def test_separate_gradient_stops_can_use_the_same_names(tmp_path):
    response = (
        '{"changes": {"/style/background": {"fade": {"$type": "gradient", "$value": ['
        '{"color": "#334455", "position": 0}, {"color": "#556677", "position": 1}]}}}, '
        r'"questi\u006fns": [], "summary": "Add a gradient."}'
    )
    result = run_wrapper(tmp_path, response)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == json.loads(response)
