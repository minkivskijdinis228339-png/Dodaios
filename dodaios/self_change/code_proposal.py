"""Prepare a local, review-only code proposal in a detached Git worktree.

This command never merges, pushes or modifies the running application.
Worktrees isolate files, not processes. Run only trusted patches and tests.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from dodaios.core.process_utils import NO_WINDOW_CREATIONFLAGS
from dodaios.self_change.surfaces import Surface, core_reasons


class ProposalError(RuntimeError):
    """A proposal could not be safely prepared or verified."""


@dataclass(frozen=True)
class Proposal:
    worktree: Path
    files: tuple[str, ...]
    tests_passed: bool
    test_output: str


def _git(repo: Path, *args: str, timeout: int = 60) -> bytes:
    try:
        result = subprocess.run(
            ["git", "-C", str(repo), *args], capture_output=True, timeout=timeout,
            check=False, creationflags=NO_WINDOW_CREATIONFLAGS,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ProposalError(f"Git could not run: {exc}") from exc
    if result.returncode:
        raise ProposalError(result.stderr.decode("utf-8", errors="replace")[-1200:])
    return result.stdout


def _allowed_path(name: str) -> bool:
    path = PurePosixPath(name)
    if (
        path.is_absolute() or ".." in path.parts or "\\" in name or ":" in name
        or any(part.endswith((" ", ".")) for part in path.parts)
    ):
        return False
    if len(path.parts) < 3 or path.parts[0] != "dodaios" or path.suffix != ".py":
        return False
    # The proposal mechanism and the runtime's control surfaces stay owner-only.
    if path.parts[1].casefold() in {
        "self_change", "self_build", "safety", "trust", "rsi", "core",
        "credential_broker", "orchestrator",
    }:
        return False
    folded = name.casefold()
    if any("secret" in part or "credential" in part for part in folded.split("/")):
        return False
    return not core_reasons(Surface.CODE, folded, None, (folded,))


def _staged_files(worktree: Path) -> tuple[str, ...]:
    raw = _git(worktree, "diff", "--cached", "--raw", "--no-renames", "--no-ext-diff", "-z")
    parts = raw.split(b"\0")
    files = []
    for i in range(0, len(parts) - 1, 2):
        header = parts[i].decode("ascii").split()
        name = parts[i + 1].decode("utf-8", errors="strict")
        # Reject symlinks, submodules, executable files, deletions and type changes.
        if len(header) != 5 or header[0] not in {":100644", ":000000"}:
            raise ProposalError(f"Unsupported file mode: {name}")
        if header[1] != "100644" or header[4] not in {"A", "M"}:
            raise ProposalError(f"Unsupported change: {name}")
        if not _allowed_path(name):
            raise ProposalError(f"Protected or out-of-scope path: {name}")
        files.append(name)
    if not files:
        raise ProposalError("The patch contains no changes")
    return tuple(files)


def prepare(repo: Path, patch: Path, worktree: Path, tests: tuple[str, ...]) -> Proposal:
    """Stage a patch against HEAD and run explicitly selected existing tests."""
    if getattr(sys, "frozen", False):
        raise ProposalError("Run self-code with a Python installation that has pytest")
    repo, patch, worktree = repo.resolve(), patch.resolve(), worktree.resolve()
    root = Path(_git(repo, "rev-parse", "--show-toplevel").decode("utf-8").strip()).resolve()
    if repo != root:
        raise ProposalError("Repo must be the Git checkout root")
    if not patch.is_file() or worktree.exists() or not worktree.parent.is_dir():
        raise ProposalError("Patch must exist and worktree must be a new path")
    if worktree == repo or repo in worktree.parents:
        raise ProposalError("Use a worktree outside the source checkout")
    if not tests:
        raise ProposalError("Select at least one existing test")
    for test in tests:
        path = PurePosixPath(test.split("::", 1)[0])
        if (
            path.is_absolute() or ".." in path.parts or "\\" in test
            or not path.parts or path.parts[0] != "tests"
        ):
            raise ProposalError("Tests must be relative paths under tests/")
    _git(repo, "worktree", "add", "--detach", str(worktree), "HEAD")
    # On failure keep the worktree for inspection. No source files are changed.
    _git(worktree, "apply", "--check", "--index", str(patch))
    _git(worktree, "apply", "--index", str(patch))
    files = _staged_files(worktree)
    for test in tests:
        test_path = worktree / test.split("::", 1)[0]
        if not test_path.is_file() or not test_path.resolve().is_relative_to(worktree):
            raise ProposalError(f"Test does not exist in the worktree: {test}")
    try:
        result = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", *tests],
            cwd=worktree, capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=1200, check=False,
            creationflags=NO_WINDOW_CREATIONFLAGS,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ProposalError(f"Tests could not complete: {exc}") from exc
    return Proposal(
        worktree, files, result.returncode == 0, (result.stdout + result.stderr)[-4000:]
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--patch", type=Path, required=True)
    parser.add_argument("--worktree", type=Path, required=True)
    parser.add_argument("--test", action="append", required=True, dest="tests")
    args = parser.parse_args(argv)
    try:
        proposal = prepare(args.repo, args.patch, args.worktree, tuple(args.tests))
    except (ProposalError, UnicodeError) as exc:
        print(f"Proposal failed: {exc}", file=sys.stderr)
        print(f"Inspect any worktree left at {args.worktree}", file=sys.stderr)
        return 1
    print(f"Review worktree: {proposal.worktree}")
    print("Staged files:", *proposal.files, sep="\n")
    print(proposal.test_output)
    print("Tests passed" if proposal.tests_passed else "Tests failed")
    return 0 if proposal.tests_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
