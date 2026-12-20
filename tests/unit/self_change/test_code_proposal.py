"""Local proposal preparation must leave the source checkout untouched."""
from __future__ import annotations

import difflib
import subprocess
import sys
from pathlib import Path

import pytest

from dodaios.core.process_utils import NO_WINDOW_CREATIONFLAGS
from dodaios.self_change import code_proposal
from dodaios.self_change.code_proposal import ProposalError, _allowed_path, prepare


def test_application_exposes_self_code_command():
    result = subprocess.run(
        [sys.executable, "-m", "dodaios", "self-code", "--help"],
        capture_output=True, text=True, encoding="utf-8",
        creationflags=NO_WINDOW_CREATIONFLAGS, check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "--worktree" in result.stdout and "--test" in result.stdout


def test_frozen_app_rejects_execution_before_creating_a_worktree(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    with pytest.raises(ProposalError, match="Python installation"):
        prepare(tmp_path, tmp_path / "patch", tmp_path / "worktree", ("tests/test.py",))
    assert not (tmp_path / "worktree").exists()


@pytest.mark.parametrize("path", [
    "dodaios/self_change/gate.py",
    "dodaios/SELF_CHANGE/gate.py",
    "dodaios/safety/tool_executor.py",
    "dodaios/core/config.py",
    "dodaios/brain/persona_loader.py",
    "tests/unit/test_example.py",
    "../dodaios/example/file.py",
    "dodaios/example/file.py:stream",
    "dodaios/example/file.py.",
])
def test_protected_paths_are_rejected(path):
    assert not _allowed_path(path)


@pytest.mark.parametrize("raw", [
    b":100644 120000 aaa bbb M\0dodaios/example/calc.py\0",
    b":100644 000000 aaa bbb D\0dodaios/example/calc.py\0",
    b":100644 100644 aaa bbb M\0dodaios/self_change/gate.py\0",
])
def test_staged_unsafe_changes_are_rejected(tmp_path, monkeypatch, raw):
    monkeypatch.setattr(code_proposal, "_git", lambda *args: raw)
    with pytest.raises(ProposalError):
        code_proposal._staged_files(tmp_path)


@pytest.mark.parametrize("expected", [2, 3])
def test_local_proposal_runs_tests_without_changing_source(tmp_path, monkeypatch, expected):
    repo = tmp_path / "repo"
    repo.mkdir()

    def git(*args):
        return subprocess.run(
            ["git", "-C", str(repo), *args], check=True, capture_output=True,
            creationflags=NO_WINDOW_CREATIONFLAGS,
        )

    git("init", "--initial-branch=main")
    git("config", "user.name", "Test User")
    git("config", "user.email", "test@example.com")
    git("config", "core.autocrlf", "false")
    source = repo / "dodaios/example/calc.py"
    source.parent.mkdir(parents=True)
    source.write_text("value = 1\n", encoding="utf-8", newline="\n")
    test = repo / "tests/test_calc.py"
    test.parent.mkdir()
    test.write_text(
        "from dodaios.example.calc import value\n\n"
        f"def test_value():\n    assert value == {expected}\n",
        encoding="utf-8",
    )
    git("add", ".")
    git("commit", "-m", "initial")
    patch = tmp_path / "change.patch"
    patch.write_text("".join(difflib.unified_diff(
        ["value = 1\n"], ["value = 2\n"],
        fromfile="a/dodaios/example/calc.py", tofile="b/dodaios/example/calc.py",
    )), encoding="utf-8", newline="\n")
    # The child interpreter needs pytest even when it is installed in a target directory.
    monkeypatch.setenv("PYTHONPATH", str(Path(pytest.__file__).resolve().parent.parent))
    result = prepare(repo, patch, tmp_path / "proposal", ("tests/test_calc.py",))
    assert result.tests_passed is (expected == 2), result.test_output
    assert result.files == ("dodaios/example/calc.py",)
    assert source.read_text(encoding="utf-8") == "value = 1\n"
    candidate = result.worktree / "dodaios/example/calc.py"
    assert candidate.read_text(encoding="utf-8") == "value = 2\n"
