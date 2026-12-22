---
name: audit
description: Audit Handoff (its user journey, a feature, a plan or release readiness) and write a report in the shared format, so audits by different AIs can be compared. Use when the user asks for an audit, a second opinion on another AI's audit, or a go/no-go. Not for reviewing one diff or PR.
---

# Audit Handoff

An audit changes nothing except its own report. Do not fix what you find.

## 1. Fix the scope

- Write down the exact commit (`git rev-parse HEAD`), the branch, and whether uncommitted changes
  are included. If another AI may be editing the tree, audit a clean copy of the commit.
- State what is in scope and what is not.
- Form your own findings before reading earlier audits in `reports/`. Then read the relevant ones and
  give a verdict on each finding you checked: confirmed, rejected (why) or not checked.

## 2. Gather evidence

- Follow the path a real user takes. The target user has never used a terminal, has a 16 GB machine
  and may lose power or the network midway.
- Run things where you can, using the isolated setup in the `verify` skill
  (`.agents/skills/verify/SKILL.md`). Reading the code alone is weaker evidence, so label it.
- Never spend AI quota, use real credentials or touch the user's own projects without asking.
- Try to disprove each finding before you report it.

Label every finding:

| Label | Meaning |
| --- | --- |
| Reproduced | You ran it and saw it. Give the steps or command and the result. |
| Confirmed in source | The code shows it. Give `path:line`. |
| Suspected | You could not settle it. Say what would. |

Severity:

| Level | Meaning |
| --- | --- |
| Critical | Loses work, breaks security, or shows "ready" when the work is not |
| High | The target user cannot finish a main step |
| Medium | They can finish, but with confusion or a workaround |
| Low | Polish |

## 3. Write the report

Save it as `reports/Handoff <topic> audit (<your name>).md`, for example `(Codex)`. Never overwrite
an existing report; add the date to the name if it is taken. Use this layout:

```markdown
# Handoff <topic> audit (<your name>)

**Date** — YYYY-MM-DD
**Audited** — branch, commit, uncommitted changes included or not
**Scope** — what was and was not covered

## Verdict
Two or three sentences. For release readiness, start with GO or NO-GO.

## Findings
| # | Severity | Evidence | Finding | Where |
| --- | --- | --- | --- | --- |

### 1. <finding as a plain statement>
What happens, who it affects, the evidence, and the smallest fix.

## Earlier findings checked
| Report and finding | Verdict | Why |
| --- | --- | --- |

## First three fixes, in order

## Not verified
What you did not run, and why.
```

Rank findings by severity. Leave out empty sections, except **Not verified**. Do not give a numeric
score: scores from different AIs cannot be compared.

## 4. Finish

Run `git status --short` and confirm the report is your only change. Give the user the verdict, the
top three fixes and the path to the report. Do not commit it unless asked.
