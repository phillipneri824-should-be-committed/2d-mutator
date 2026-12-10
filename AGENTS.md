# Agent guidance

## Project priorities

- Keep the toolchain Python-first, local-first, and suitable for experimental
  2D asset workflows. Prefer simple, composable solutions over speculative
  frameworks or abstractions.
- Protect source assets and training images: never overwrite them. Write
  derived files under a separate work root. The existing explicit opt-in
  archive-placement workflow may create new files in the corpus but must not
  overwrite existing files.
- Preserve existing path, collision, and archive-safety checks. Do not send
  assets or other private data to external services without authorization.
- Document user-facing behavior and any model provenance, licensing, or
  hardware requirements relevant to a change.

## Python development

- Support Python 3.10 and later. Follow the existing package layout and
  conventions.
- Write well-factored, modular code with focused responsibilities and clear
  interfaces. Reuse existing helpers; separate CLI handling from processing
  logic where practical. Avoid duplication and unnecessary dependencies.
- Use clear names and type hints, validate inputs at boundaries, and report
  actionable errors rather than silently ignoring failures.
- Keep core CPU functionality usable without optional AI dependencies. Avoid
  hard-coding machine-specific asset paths.
- Add focused tests for new or changed behavior, including relevant failure
  cases. Run the smallest relevant tests during development, then run the
  existing suite when appropriate:

  ```sh
  .venv/bin/python -m unittest discover -s tests
  ```

## Git and story workflow

- Do story work on a dedicated feature branch based on an up-to-date default
  branch. Open a pull request for the story; do not commit story work directly
  to the default branch. Keep changes and commits focused on the story.
- Inspect the worktree before switching branches or committing. Preserve
  unrelated changes, and never include them in a story commit without
  permission. Do not rewrite shared history or force-push without approval.
- Describe the change and its validation in the pull request. Do not assume
  permission to merge; follow the user's instructions and repository settings.
- After a merge, update the default branch and clean up merged local and remote
  branches. Verify each branch is merged into the default branch, including
  via a merged pull request when squash or rebase merging makes ancestry
  insufficient. Never delete the default branch, protected branches, branches
  with unmerged work, or branches checked out in another worktree. Prune stale
  remote-tracking references. If a branch's status or deletion permissions are
  unclear, leave it intact and report it.