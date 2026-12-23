# Handoff onboarding: what PR #19 added to this branch

PR #19 (`claude/HO-1-onboarding-continued`) and this branch both finished HO-1 from Codex's checkpoint.
On 2026-12-23 MR chose this branch and asked for #19's missing parts to move here; #19 was then closed.

## Moved from #19

- **Approval:** PR #17's trusted approval (`feat/trusted-approval`) is merged in. Approving moves main to
  exactly the checked commit and refuses when the branch, main or the checks changed since. Codex's
  `Dispatcher.apply_locally` and `tests/test_local_approval.py` are removed; `test_approval.py` covers it.
  The button says "Approve: add to my project". Merge #17 first; this diff then shrinks.
- **Opening page:** it now scrolls on a short window and narrows on a small one (the app shell stops
  the page itself from scrolling, and this page has no panels).
- **Set-up form:** picking another folder clears the previous folder's answers.

#19's own Try it, drafting wording, first-change guide and shared AI test results were not moved,
because this branch has its own versions.

## Installer commands (checked 2026-12-21)

- Claude Code and Codex: the POSIX and PowerShell commands match the vendors' install pages.
- Antigravity: the POSIX command matches. Its Windows page downloads the script and runs it with
  `-File` and `--skip-path`; Handoff pipes it to `iex` with no flags. Not tried on Windows.

## Not verified

- No desktop build, Windows VM or Linux desktop session: the walkthrough without a terminal, spaces in
  paths, no Git identity and the Roblox scenario are untested.
- No real installer, sign-in or AI ran; sign-in status commands come from the catalog and docs only.
- Pages were checked in jsdom, not in a real browser or the Tauri web view.
- Approval keeps unsaved edits in the folder and refuses only when Git would overwrite one. Plan §9
  asked for a refusal on any unsaved change to a tracked file; that difference is deliberate.
