---
name: log
description: Add a dated line to the "Decisions and insights log" in CLAUDE.md, then commit and push it so the claude.ai mobile chat sees it. Use when the user runs /log <note>, or when a project decision is made or the user shares an insight (per the Sync rules in CLAUDE.md).
argument-hint: <decision or insight>
allowed-tools: Bash(git *), Read, Edit
---

# /log: record a decision in the shared project notes

The note to log: **$ARGUMENTS**

If that is empty, ask the user what to log and stop.

## Steps

1. **Pull first.** Run `git pull --ff-only`. If it fails (conflict, offline, not signed in), stop and tell the user why. Do not edit anything.

2. **Check the note.**
   - Must fit on one line. Collapse line breaks into spaces.
   - Keep it short and factual, in the user's own words. Light tidying only, and never change the meaning.
   - Refuse anything that looks like a secret (API keys such as `sk-ant-...`, passwords, tokens). Explain why and stop.

3. **Add the line.** In `CLAUDE.md`, find the `## Decisions and insights log` section. Insert the new entry directly below the `Newest first. Format: ...` line, so it becomes the newest entry:

   ```
   - YYYY-MM-DD (pc): <note>
   ```

   - Use today's date in **Sydney time**, not UTC: `TZ='AEST-10AEDT,M10.1.0,M4.1.0/3' date +%F`. (Don't use `TZ=Australia/Sydney`: Git Bash on Windows has no zoneinfo and silently falls back to UTC, giving yesterday's date before 11am Sydney time.)
   - The source is always `pc` here. `chat` is reserved for entries made from the mobile chat.
   - Change nothing else in the log.

4. **Update the rest of the file if needed.** If the decision changes a section above (parts, architecture, phases, open checks), update that section too, per the Sync rules. Say what you changed.

5. **Commit only CLAUDE.md**, so unrelated work in progress is never swept in:

   ```
   git commit -m "Log: <short version of note>" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>" -- CLAUDE.md
   ```

6. **Push** with `git push`.
   - If the push fails, the commit is still saved locally. Tell the user plainly that it is **committed but not pushed**, show the error, and suggest `! git push`. Never leave this unreported.

7. **Confirm** in one or two lines: the exact entry added and whether it reached GitHub.
