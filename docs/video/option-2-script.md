# Option 2 video script: data-factory (Handoff)

Status: **v3, approved by the user on 13 Dec 2026.** Plain language for people who use AI
assistants but don't code. Technical names appear only as small on-screen labels for the teacher.
Footage is mostly the Handoff app. v2 is in git history (`a40b9a6` and earlier).
No ElevenLabs credits are spent until it is approved.

Deliverable: a 3-minute video narrated with ElevenLabs. Voice: **Julian - Warm, Articulate and
Engaging** (`9IzcwKmvwJcw58h3KnlH`), model `eleven_v4`. Repo:
https://github.com/MuhaddisRehman/data-factory. Production: `05FinalProject/video-option2/`.

How to use this script:

- Each **Narration** block is one ElevenLabs clip, exactly as written.
- Each scene lasts as long as its clip plus 0.4 s before and 0.6 s after.
- **Label** lines are small on-screen captions (bottom left, about 2 s), not spoken.
- Footage marked *demo* is `uv run data-factory demo --app`: simulated assistants, free to record.
  Footage marked *real* comes from today's run with real Codex, Claude and Antigravity.
- Every fact was checked on 13 Dec 2026 (see the last section).

| #         | Scene                    | Target    | Words |
| --------- | ------------------------ | --------- | ----- |
| 1         | Hook                     | 0:00–0:10 | 23    |
| 2         | The idea                 | 0:10–0:25 | 33    |
| 3         | Rough words → a ticket   | 0:25–0:55 | 62    |
| 4         | Start, and free checks   | 0:55–1:25 | 50    |
| 5         | Runs out → taken over    | 1:25–1:55 | 50    |
| 6         | It learns who's worth it | 1:55–2:20 | 40    |
| 7         | Proof                    | 2:20–2:47 | 49    |
| 8         | End                      | 2:47–3:00 | 21    |
| **Total** |                          | **3:00**  | **328** |

---

## 1. Hook (0:00–0:10)

**On screen:** a chat-style AI assistant mid-answer, cut off by "You've reached your usage limit."
Beside it, a second assistant's window, idle. **Overlay:** "One stops. The other sits idle."

**Narration:**

> Your AI assistant stops halfway through a job: usage limit reached. Meanwhile, the other AI
> you pay for is sitting there, doing nothing.

## 2. The idea (0:10–0:25)

**On screen:** the Handoff landing page; its animation of a job passing from one assistant to the
next. Then the Control room with Claude, Codex and Antigravity listed under "AIs".

**Narration:**

> Handoff turns the assistants you already pay for into one team. You give it jobs. It shares them
> out, checks the work, and when one assistant runs out, the next one carries on.

**Label:** "data-factory: a dispatcher for AI coding CLIs, logged in as you"

## 3. Rough words → a ticket (0:25–0:55)

**On screen (real):** New ticket. Type "count the missing values in each column". Drafted by:
Antigravity. Press **Draft with AI**. The form fills in: summary, files, "Done when" list. Tick
"Also create a tests ticket". Press **Create ticket**.

**Narration:**

> You start with rough words, like "count the missing values in each column". Pick any assistant,
> and it reads your project and drafts a proper job: which files to change, and a short list of
> things that must be true when it's done. You check it and press Create. A second job comes with
> it: a different assistant will write the tests.

**Label:** "ticket = files + acceptance criteria; tests ticket goes to another vendor"

## 4. Start, and free checks (0:55–1:25)

**On screen (demo):** press **Start**. Two assistants pick up jobs at the same moment. Zoom on
the Moments feed: "DEMO-3 attempt 1: gates failed: lint", then "attempt 2: gates passed". The
cards move across the Pipeline to "Ready for review".

**Narration:**

> Press Start, and the assistants work side by side, each on its own copy of the project. When one
> finishes, ordinary programs check its work. These checks cost nothing. Here one finds a typo.
> Only that error goes back, and the second try passes. No assistant marks its own homework.

**Label:** "each job in its own git worktree · gates: lint, format, tests, smoke, protect · 0 tokens"

## 5. Runs out → taken over (1:25–1:55)

**On screen (demo):** DEMO-5 goes to Codex. Its card shows "usage limit" and the amber resting bar.
The banner: "Handoff: sim-claude picked up DEMO-5 where sim-codex left off." Claude's card shows
the half-written file; the checks pass. Codex comes back and writes the tests.

**Narration:**

> Now the moment it was built for. Codex runs out of usage halfway through a job. Its unfinished
> work is saved, and a second later Claude picks it up and continues the half-written file, rather
> than starting over. It passes the checks. When Codex is back, it writes the tests.

**Label:** "simulated assistants · unfinished work saved to a branch, next lane resumes it"

## 6. It learns who's worth it (1:55–2:20)

**On screen:** Insights: the "Who gets the next ticket" table with the "cheapest" badge; then the
demo line "routed DEMO-5 here: sim-codex $0.004/success, sim-claude $0.009/success".

**Narration:**

> Every job is recorded: who finished it, and what it cost. So the next job goes to the assistant
> that is likely to finish it for the least money. And a newcomer still gets a fair chance to
> prove itself.

**Label:** "pass rate ~ Beta(1 + passes, 1 + failures) · Thompson sampling · cost ÷ draw"

## 7. Proof (2:20–2:47)

**On screen:** three bars: one assistant alone $0.58, Claude alone in four jobs $1.80, Claude and
Codex sharing them $0.98, each marked "9 of 9 hidden checks". Then today's real run: Codex built a
job in 27 seconds, Antigravity wrote its tests in 38, both passed on the first try.

**Narration:**

> We built the same small project three ways, and all three passed nine hidden checks. Splitting
> it into jobs on Claude alone cost a dollar eighty. Sharing them with Codex cut that by almost
> half. It's one run each, so treat it as a first result, not a verdict.

**Label:** "bench A/B/C, 12 Dec · Codex cost from list prices · one run per condition"

## 8. End (2:47–3:00)

**On screen:** end card: "Handoff · data-factory", the repo URL and a QR code.

**Narration:**

> Handoff is for anyone who gets work done with AI assistants. Use the ones you already pay for,
> as one team.

---

## Choices to approve

- **Scene 7 leaves the single-agent run out of the narration** (it shows on screen). One
  assistant on the whole goal ($0.58) was the cheapest of all; splitting into jobs is what added
  cost, and sharing with Codex won that back in part. The bars show this honestly; the narration
  keeps one comparison so it stays simple. Say if you want it spoken.
- **Scene 3 uses the real Antigravity draft** (DF-1, today). The demo's drafting is simulated, so
  the real one is the better footage; it costs nothing more because it is already recorded in
  `tickets.yaml`. Re-recording it live would spend a little Antigravity quota.
- **Scenes 4–5 are simulated** and the label says so. No real assistant has hit its limit on
  camera; the handoff code is the same, only the assistants are fake.

## Fact check (13 Dec 2026)

| Claim | Source |
|---|---|
| Uses the CLIs you're logged into (Claude Code, Codex, Antigravity) | `factory.yaml` lanes; `claude auth status`, `codex login status`, `agy` |
| Any assistant drafts a ticket: files + "Done when" list | app composer; real draft of DF-1 ("count_missing") and DF-2 by Antigravity, 13 Dec |
| Tests ticket by a different assistant | "Also create a tests ticket"; DF-2 written by Antigravity, DF-1 built by Codex |
| Side by side, each on its own copy | demo: DEMO-1 and DEMO-3 claimed at 15:09:53; one git worktree per ticket |
| Checks cost nothing; typo caught; only the error goes back; retry passes | demo: DEMO-3 attempt 1 lint F821 `column_nme`, attempt 2 passed; `tools/gate.py` |
| Runs out, work saved, "a second later" another continues the half-written file | demo: limit 15:10:00, saved on `agent/sim-codex/DEMO-5-impl`, sim-claude claims 15:10:01, "continues the unfinished work", passes 15:10:02 |
| Codex back, writes the tests | demo: sim-codex claims DEMO-6 15:10:03, passes 15:10:05 |
| Next job to the likely cheapest; newcomers still tried | `routing.py`; demo "routed DEMO-5 ... $0.004/success vs $0.009/success"; `test_an_untried_lane_still_gets_tried` |
| Three ways, 9/9 hidden checks each | `data/bench/results.jsonl`: A $0.577, B $1.803, C $0.976 |
| "cut that by almost half" | (1.803 − 0.976) / 1.803 = 45.9% |
| Real run: Codex 27 s, Antigravity 38 s, first try | `.factory/runs.jsonl`, 13 Dec: DF-1 codex 1 attempt 27 s $0.0035; DF-2 antigravity 1 attempt 38 s |
| One run per condition; Codex cost from list prices | README Results; `cost_source: estimated` |
