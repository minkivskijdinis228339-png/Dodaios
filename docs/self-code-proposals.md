# Local self-code proposals

The owner can prepare a review-only change to ordinary application Python files.
The command creates a detached worktree from the repository's committed HEAD,
applies a patch to its index, checks the changed paths and runs the selected
existing tests. It never merges, pushes, deploys or changes the source checkout.
Uncommitted changes in the source checkout are not included.

```sh
python -m dodaios self-code --repo /path/to/checkout \
  --patch /path/to/change.patch --worktree /path/to/new-worktree \
  --test tests/unit/example/test_example.py
```

Repeat `--test` for additional tests. Review the staged diff with
`git -C /path/to/new-worktree diff --cached`. A nonzero exit means preparation
or testing failed. Inspect the worktree before removing it with Git.
The command requires a Python installation with pytest. Frozen desktop builds
cannot run it directly.

The path checks reject changes to the listed control directories, test files,
configuration, executable files, symlinks and deletions. Existing core-path checks also apply.
These checks are defense in depth and cannot establish that a source change is
safe. A worktree isolates files only. Tests execute code with the invoking
user's privileges, including access to local resources. Use a separately
isolated environment for untrusted code and review the patch before running it.

This command is owner-invoked. The background code builder remains in WATCH
mode, and its exclusion of the Dodaios repository remains in force. Applying
or merging a reviewed change is a separate owner action.
