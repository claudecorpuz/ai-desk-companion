---
name: switch-pc
description: Pick the work back up in Claude Code on the PC after working in the claude.ai mobile chat. Pulls the repo, finds what the chat added to CLAUDE.md since the last PC entry, summarises it, records the switch, and proposes the next step. Use only when the user runs /switch-pc or says they're back from mobile / claude.ai.
argument-hint: [optional summary of what happened on mobile]
allowed-tools: Bash(git *), Bash(date *), Read, Edit
---

# /switch-pc: pick up on the PC after the claude.ai chat

Extra note from the user (may be empty): **$ARGUMENTS**

## Steps

1. **Pull first.** Run `git pull --ff-only`. If it fails, stop and tell the user why. Do not edit anything.

2. **Find what changed on mobile.**
   - Read `CLAUDE.md`. In the `## Decisions and insights log`, collect every entry above the newest `(pc)` entry. Those are the chat's updates.
   - Also run `git log --oneline -15` and `git diff <last commit you made from the PC>..HEAD --stat` to catch edits to other files or sections.
   - If nothing changed and the user gave no note, say so and ask what happened on mobile. Things discussed in the chat but never written to the repo are invisible here.

3. **Fold in the user's note.** If the user described progress that isn't in the log (e.g. "Pi booted, SSH works"), treat it like the chat's entries. If it contains a decision, it gets logged in step 4.

4. **Record the switch.** Add one line directly below the `Newest first. Format: ...` line:

   ```
   - YYYY-MM-DD (pc): Back on PC from claude.ai chat. <progress or decisions from the user's note, if any not already logged>. Next: <next step>.
   ```

   - Date in **Sydney time**: `TZ='AEST-10AEDT,M10.1.0,M4.1.0/3' date +%F`.
   - If the chat's entries changed something that a section above doesn't reflect yet (parts, architecture, phases, the "← we are here" marker, open checks), update that section too, and say what you changed.
   - Commit only `CLAUDE.md` and push:

     ```
     git commit -m "Log: back on PC from claude.ai chat" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>" -- CLAUDE.md
     git push
     ```

     If the push fails, say it is **committed but not pushed**, show the error, and suggest `! git push`.

5. **Brief the user**, in a few lines:
   - what the chat added (decisions, progress, open questions)
   - where we are now
   - the proposed next step, as a plan first (per CLAUDE.md: plan before code, explain the why, let him type and run things)
   - ask whether to start on it.
