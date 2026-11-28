#!/usr/bin/env bash
# SessionStart hook: pull notes added from the claude.ai mobile chat.
# Never blocks the session: no credential prompts, short timeout, always exits 0.
# Whatever it prints is shown to Claude as session context.

cd "${CLAUDE_PROJECT_DIR:-$(dirname "$0")/../..}" || exit 0

export GIT_TERMINAL_PROMPT=0   # never ask for a username/password on the terminal
export GCM_INTERACTIVE=never   # never pop up the Git Credential Manager window

before=$(git rev-parse HEAD 2>/dev/null)

if ! out=$(timeout 15 git pull --ff-only --quiet 2>&1); then
  echo "Session-start git pull FAILED, so CLAUDE.md may be out of date. Tell the user. Reason: ${out:-timed out}"
  exit 0
fi

after=$(git rev-parse HEAD 2>/dev/null)
if [ "$before" != "$after" ]; then
  echo "Session-start git pull brought in new commits:"
  git log --oneline "$before..$after"
  echo "Re-read CLAUDE.md before relying on it."
else
  echo "Session-start git pull: already up to date."
fi
exit 0
