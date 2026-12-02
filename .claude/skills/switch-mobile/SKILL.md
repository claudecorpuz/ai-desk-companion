---
name: switch-mobile
description: Hand the work over from Claude Code on the PC to the claude.ai mobile chat. Writes a handover entry (where we are, what was decided, the exact next steps) into the CLAUDE.md log, commits and pushes it, and tells the user what to say in the chat. Use only when the user runs /switch-mobile or asks to switch to mobile / claude.ai.
argument-hint: [optional note about what you'll do on mobile]
allowed-tools: Bash(git *), Bash(date *), Read, Edit
---

# /switch-mobile: hand over from the PC to the claude.ai chat

Extra note from the user (may be empty): **$ARGUMENTS**

The mobile chat only knows what is in `CLAUDE.md` on GitHub, so the handover must stand on its own: someone reading only that file must be able to carry on.

## Steps

1. **Pull first.** Run `git pull --ff-only`. If it fails, stop and tell the user why. Do not edit anything.

2. **Check for unsaved work.** Run `git status --short`. If there are uncommitted changes other than `CLAUDE.md`, list them and ask whether to commit them first (they won't be visible on mobile otherwise). Never commit `.env` or anything that looks like a secret.

3. **Write the handover entry.** From this session, collect:
   - where we are (phase and step)
   - decisions made this session that are not already in the log
   - the exact next steps, in order, with any settings or values needed
   - open questions or problems still unsolved
   - the user's note above, if any

   Add it as **one** line in the `## Decisions and insights log`, directly below the `Newest first. Format: ...` line:

   ```
   - YYYY-MM-DD (pc): Handover to claude.ai chat. <where we are>. <decisions>. Next: <steps>. Open: <questions>.
   ```

   - Date in **Sydney time**: `TZ='AEST-10AEDT,M10.1.0,M4.1.0/3' date +%F` (not `TZ=Australia/Sydney`, which falls back to UTC in Git Bash on Windows).
   - Keep it factual and as short as it can be while still complete. Skip any part that has nothing in it.
   - If a decision changes a section above (parts, architecture, phases, the "← we are here" marker, open checks), update that section too, and say what you changed.

4. **Commit only CLAUDE.md** and push:

   ```
   git commit -m "Log: handover to claude.ai chat" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>" -- CLAUDE.md
   git push
   ```

   If the push fails, tell the user plainly that it is **committed but not pushed** (so mobile can't see it yet), show the error, and suggest `! git push`.

5. **Tell the user**, briefly:
   - the entry you added and whether it reached GitHub
   - what to type first in the claude.ai chat: *"Read CLAUDE.md from claudecorpuz/ai-desk-companion and continue from the latest handover."*
   - a reminder to have the chat log decisions there, so `/switch-pc` can pick them up.
