# Option 2 video script: data-factory

Status: **draft v2, waiting for the user's approval.** Reframed around the product (one team from
the subscriptions you already pay for, with learned routing) instead of a one-off experiment.
No ElevenLabs credits are spent until it is approved.

Deliverable: a 3-minute video narrated with ElevenLabs: project overview and a live walkthrough of
working features. Voice: **Julian - Warm, Articulate and Engaging** (`9IzcwKmvwJcw58h3KnlH`),
model `eleven_v4`. File name: waiting for the teacher's reply (Option 3 used
`muhaddis_mscs26002.mp4`). Repo: https://github.com/MuhaddisRehman/data-factory. Production:
`05FinalProject/video-option2/` (`node scripts/build.mjs`, then HyperFrames render).

How to use this script:

- Each **Narration** block is one ElevenLabs clip, exactly as written.
- Times are targets. Each scene lasts as long as its clip plus 0.4 s before and 0.6 s after.
- Every fact below was checked on 13 Dec 2026 (see the last section).
- All footage is free to record: the demo uses simulated lanes, the dashboard reads saved results.

| #         | Scene                     | Target    |
| --------- | ------------------------- | --------- |
| 1         | Hook                      | 0:00–0:08 |
| 2         | Problem                   | 0:08–0:22 |
| 3         | How it works              | 0:22–0:50 |
| 4         | Live demo                 | 0:50–1:34 |
| 5         | Learned routing           | 1:34–2:02 |
| 6         | Does routing matter?      | 2:02–2:38 |
| 7         | Limits and end card       | 2:38–3:00 |
| **Total** |                           | **3:00**  |

---

## 1. Hook (0:00–0:08)

**On screen:** the two simulated lanes working side by side. **Overlay:** "Two subscriptions. One team."

**Narration:**

> You pay for two AI coding subscriptions. So why does only one of them ever do your work?

## 2. Problem (0:08–0:22)

**On screen:** one blurred prompt. **Overlay:** "one agent", "limit hit: work stops", "no free checks",
"which one is worth it?"

**Narration:**

> Today you pick one agent and paste in a task. When it hits its limit, work stops. Nobody checks
> its work for free, and nobody tells you which one is worth it.

## 3. How it works (0:22–0:50)

**On screen:** the pipeline drawn as it is named; "0 tokens" on the gates; one real logged run.

**Narration:**

> data factory turns them into one team. You write small tickets. Each goes to a lane: your own
> Claude Code or Codex, logged in as you, in its own git worktree. Plain programs check the work:
> lint, format, tests and a smoke run, for no tokens. When a lane hits its limit, the others keep
> going. And every run is logged.

## 4. Live demo (0:50–1:34)

**On screen:** `uv run data-factory demo`, real output at real speed; the terminal zooms to each
line as it is named, ending on the `routed DEMO-5` line.

**Narration:**

> Here is the built-in demo: two simulated lanes, no subscription needed. Both lanes claim tickets
> at once. Watch Codex's first attempt: the lint gate catches a typo. Only that failure goes back,
> and the retry passes. Each tests ticket goes to the other lane, so no agent grades its own work.
> Then two new tickets arrive, with no lane named. The factory reads the runs it just logged, and
> routes the new ticket to the lane that finished that kind of work for less.

## 5. Learned routing (1:34–2:02)

**On screen:** each lane's Beta curve from the real experiment's ticket runs (Claude 6 of 6, Codex
2 of 2), one draw per lane, the score cost ÷ drawn pass rate, the winner.

**Narration:**

> That routing is the data science. Each lane's pass rate is a Beta distribution, built from its
> own runs. The factory draws a pass rate for each lane, divides its cost by it, and picks the
> lowest. Lanes with little history still get tried, so the more you use it, the better it routes.

## 6. Does routing matter? (2:02–2:38)

**On screen:** the real dashboard: headline metrics, cost chart, then the lanes table and its
recommendation.

**Narration:**

> Does routing matter? The same goal was built three ways, and judged by nine hidden tests. All
> three passed. One agent cost fifty-eight cents. Split into tickets on Claude alone, it cost one
> dollar eighty. Giving half to Codex cut that by forty-six percent. The dashboard tracks every
> lane, and says plainly when the data is too thin.

## 7. Limits and end card (2:38–3:00)

**On screen:** three limits, then the end card with the repo URL and a QR code.

**Narration:**

> This is early: one run per condition, and costs are list prices, not bills. Next, more runs, and
> a sandbox for every lane. data factory: one team, from the subscriptions you already pay for.

---

## Fact check (13 Dec 2026)

| Claim | Source |
|---|---|
| Lanes run your own logged-in CLIs, one git worktree per ticket | README "What it does" |
| Gates: lint, format, tests, smoke (and protect), 0 tokens | `tools/gate.py` |
| A lane at its usage limit rests; its ticket goes back to the queue for the others | `engine.py` (cooldown, `_hand_off` quota) |
| Demo: lint catches `column_nme` (F821) on sim-codex DEMO-3; retry passes | `uv run data-factory demo` |
| Tests ticket by the other lane | `demo/tickets.yaml`, `demo/tickets-learned.yaml` (`covers`) |
| Part 2: DEMO-5 has no lane; routed from part 1's runs; reason logged | demo output `routed DEMO-5 ...`, `tools/tests/test_demo.py` |
| Beta(1 + passes, 1 + failures), one draw per lane, cost ÷ draw, lowest wins | `tools/factory/routing.py`, `tools/tests/test_routing.py` |
| Untried lanes still get tried (Thompson sampling) | `test_an_untried_lane_still_gets_tried` |
| Routing curves: Claude 6/6 at $0.462, Codex 2/2 at $0.0024 per ticket run | `analytics.stats.lane_summary` on `data/bench/` |
| 9 hidden tests; 9/9 in A, B, C; A $0.577, B $1.803, C $0.976; C 46% below B | `data/bench/results.jsonl` |
| "says plainly when the data is too thin": "Based on 2 run(s): treat it as a hint, not a verdict." | dashboard recommendation |
| Codex cost estimated from list prices, Claude's reported | README Results |
| Docker sandbox not yet built ("next: a sandbox for every lane") | plan, stage E |
