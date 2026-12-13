# Prompt: full UX/UI overhaul of the Handoff app + landing page

Paste everything below the line into Antigravity (Claude Opus 5.5).

---

You are redesigning the **Handoff** app in this repo, layout, flow and visuals included. This is a
full overhaul, not a re-skin.

## Permission (overrides AGENTS.md and docs/design/frontend-brief.md for this task)

I own this repo. For this task you may edit **only** these three files:

- `tools/factory/app_ui/web/index.html`
- `tools/factory/app_ui/web/style.css`
- `tools/factory/app_ui/web/app.js`

Do not touch anything else: no Python, no tests, no `server.py`, no config. `docs/design/frontend-brief.md`
is out of date (it says not to change `app.js`); ignore that part. You may rewrite all three files from scratch.

## What the app is

Handoff runs several AI coding assistants ("lanes": e.g. claude, codex, gemini) as one team on a Python
repo. You write tickets; the dispatcher routes each ticket to the AI most likely to finish it cheaply
(Thompson sampling on pass rate and cost); each AI works in its own branch; automated gates
(tests, lint, types) check the work. **The star feature is the handoff**: when an AI hits its usage
limit mid-ticket, its unfinished work is saved on a branch and the next free AI continues it.
The UI must make that moment unmissable.

Read `tools/factory/app_ui/web/app.js` and `tools/factory/app_ui/server.py` first to learn the data.

## Hard technical constraints (the server enforces these; breaking them breaks the app)

- The server serves static files from `web/` and injects the auth token **only into `index.html`**:
  keep `<meta name="df-token" content="{{TOKEN}}">` there and send it as the `X-DF-Token` header on every
  `/api/` call. Because only `index.html` gets the token, the whole app, landing page included, is one page.
- Content-Security-Policy: `default-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; img-src 'self'`.
  So: **no inline `<script>`**, no `onclick=` attributes, no CDNs, no web fonts, no external images.
  JS lives in `app.js`, CSS in `style.css`; SVG must be inline in the HTML or built by JS. No frameworks, no build step.
- Plain modern JS (ES2020+), `"use strict"`, full-word names (`ticket`, not `t`), constants in SCREAMING_SNAKE_CASE.
  Escape every server string before putting it in HTML (keep the `esc()` helper).
- Keep polling `/api/state` once a second. Avoid re-rendering unchanged DOM (compare the HTML string
  before you set `innerHTML`) so hover states, focus and scroll positions survive the poll.

### API (unchanged; do not invent endpoints)

GET (header `X-DF-Token`):
- `/api/state` → `{ is_running, project, templates: [str], log: [str], lanes: [...], board: [...] }`
  - lane: `{ name, is_enabled, takes: ["easy","medium","hard"], state: working|waiting|resting|drafting|stopped|off, ticket: "DEMO-5" or "", rest_seconds }`
  - ticket: `{ key, summary, status: todo|in_progress|built|review|needs_human|done, kind: impl|tests, difficulty,
    files: [], acceptance: [], lane, claimed_lane, built_lane, branch, covers (key of the impl ticket a tests ticket covers),
    resume_branch (set when it carries another AI's unfinished work; lane name is segment 2 of "agent/<lane>/..."),
    blocked: [reasons], note }`. Fields can be missing; treat them as empty.
  - log line format: `[HH:MM:SS] [lane] text`. Meaningful texts: `claimed KEY: summary`, `routed KEY (...) here: ...`,
    `KEY attempt N: gates passed` / `gates failed: ...`, `KEY built; waiting for its tests ticket`, `KEY -> review (...)`,
    `KEY -> needs_human`, `hit its usage limit; cooling down N min`, `KEY: saved its unfinished work on BRANCH for the next lane`,
    `KEY continues the unfinished work of BRANCH_OR_LANE`, `drafted it`, `created ...`.
- `/api/history` → `{ scorecard: [{kind, difficulty, lane, runs, passes, pass_rate, mean_cost, cost_per_success}] (grouped by kind+difficulty, cheapest first in each group),
  lanes: [{lane, runs, passed, limits, cost, cost_per_pass}], runs: [{at (ISO), ticket, lane, kind, difficulty, outcome: review|built|quota|failed|..., attempts, seconds, cost_usd, resumed_from}] (newest first) }`

POST JSON (header `X-DF-Token`), response `{ok, result}` or `{error}`:
- `/api/start {}`, `/api/stop {}`
- `/api/lanes/enabled {name, is_enabled}` (only while stopped)
- `/api/tickets/add {summary, kind, difficulty, files:[], acceptance:[], with_tests: bool, test_files:[]}` → list of created keys
- `/api/tickets/retry {key}` (for needs_human, or in_progress while stopped)
- `/api/tickets/draft {template, lane, idea}` → draft id; then poll `/api/tickets/draft/status {id}` every ~800 ms
  → `{state: working|done|failed, message, ticket?: {summary, kind, difficulty, files, acceptance, with_tests, test_files}}`

## The new UX

Today's problems: three tabs split one story (you can't see tickets move while watching the AIs), the
"New ticket" form is hidden under the board, the raw console takes half the screen, Start/Stop is
disconnected from the work, and the handoff (the whole point) is just one amber pill.

### 0. Landing (first screen)

A landing view inside `index.html`, shown on first visit (remember "seen" in `localStorage`; a logo click
brings it back). It sells and explains, then gets out of the way:

- Hero: "Handoff". One line: *several AI coding assistants, one team: when one runs out, the next one
  carries on*. Primary CTA **Open control room**, secondary **Write the first ticket** (opens the composer).
- An animated, pure CSS/SVG illustration of the handoff: a ticket card moving along lane A, A's meter
  hits "limit", a baton/arrow carries the card to lane B, which finishes it with a green check. Respect
  `prefers-reduced-motion`.
- "How it works" in three steps: describe → routed to the cheapest likely AI → gates check it, and the
  next AI continues if one hits its limit.
- A live strip using real data from `/api/state` and `/api/history`: the project name, the AIs connected
  (in their lane colours), the number of tickets in the queue, runs so far, and the pass rate.
- Calm and confident, Linear/Vercel-like; not a generic SaaS template.

### 1. Control room (the main screen, replacing Live and Tickets)

Top bar, always visible: logo + "Handoff / <project>"; view switch **Control room | Insights**; on the right
the run status pill (dot, "Running 02:14" with a client-side elapsed timer, or "Stopped"), **Start** or
**Stop**, and **New ticket** (also the `N` key).

A three-column layout that fills the viewport height (each column scrolls on its own):

- **Left: AIs (lanes).** A vertical card per lane in its series colour: avatar/initial, name, state with
  coloured dot, an on/off switch (disabled while running, with a tooltip saying why). When working, show
  the ticket key and summary (look it up on the board) and an indeterminate progress bar. When resting,
  show "Back in m:ss" with an amber striped bar and "its work is saved for the next AI". Otherwise show
  which difficulties it takes. Hovering a lane highlights its tickets on the board and dims the rest.
- **Centre: Pipeline.** Kanban columns Queue → Working → Built (tests next) → Ready for review, plus
  Needs you and Done only when they are not empty. Each column has a count and an empty hint. Ticket card:
  key (mono), summary, kind and difficulty pills, an avatar chip for the owning AI in its colour,
  "built by X", a "tests for DEMO-1" link chip, blocked reasons in red, the note, and a "Put back in the
  queue" button where allowed. **Handoff tickets** get an amber edge, a "⇄ continues X's unfinished work"
  strip and a subtle glow. Above the board, a compact summary ("2 queued · 1 working · 4 ready for review").
  When the board is empty, show an onboarding empty state: three numbered steps and a big New ticket button.
- **Right: Activity.** A segmented switch **Moments | Raw log**. Moments is a vertical timeline, newest
  first: an icon per kind (claimed, gates passed, gates failed, usage limit, handoff, review), the lane name
  in its colour, the time, and ticket keys rendered as mono chips. Raw log is the full console (dark,
  monospace, coloured lines, sticks to the bottom unless the user scrolled up).

**Handoff banner:** when a *new* log line (not one present at page load; track seen lines in a Set,
because the log may be capped) says `hit its usage limit`, show an amber banner under the top bar:
"⏸ claude hit its usage limit. Its unfinished work goes to the next free AI." When `continues the
unfinished work of` arrives, switch it to a celebratory banner: "⇄ Handoff: codex picked up DEMO-5 where
claude left off." Auto-hide after about 12 s, with a dismiss button. Briefly pulse both lane cards involved.

### 2. New ticket composer (a slide-over drawer from the right, with a scrim)

- Step 1, **What should change?** A textarea, a Template select (`state.templates`), "Drafted by"
  (the lane names), **Draft with AI** (Ctrl/⌘+Enter), and a secondary **Fill it in myself**. While drafting,
  show a spinner with "<lane> is reading the project…". An empty idea gives an inline hint, not a request.
- Step 2, **Check the ticket**, which appears after a draft or "myself": Summary, Kind (Change the code /
  Write tests), Difficulty, Files (comma separated), Done when (one per line), "Also create a tests ticket"
  (only for code tickets; a different AI writes the tests) and Test files (only when that is checked).
  Drafted fields flash briefly when filled.
- A sticky footer: "Start the factory after creating" checkbox (default on when stopped, hidden when
  running), Cancel, and **Create ticket** (disabled until step 2 is shown). Esc closes the drawer.
  After creating: close it, toast "Created DEMO-7 and DEMO-8", start if ticked, and the new cards appear
  in Queue.

### 3. Insights (replacing History)

- KPI tiles: Runs, Pass rate, Spend (and per pass), Usage limits hit, and **Handoffs** (runs with
  `resumed_from`, in amber).
- "Who gets the next ticket": the scorecard table grouped by kind · difficulty. Mark the first row of each
  group "cheapest", show a mini pass-rate bar, and explain in one line: cost per finished ticket =
  average cost ÷ pass rate.
- "Each AI so far": one stat card per lane in its colour.
- "Every run": a table (time, ticket key, AI chip, outcome badge good/warn/bad where quota means "usage
  limit", tries, seconds, cost, and "continued from" as a handoff pill).

## Visual design

- Light and dark themes both first-class, through `prefers-color-scheme` and CSS custom properties. WCAG
  AA contrast. System font stack and `ui-monospace` for keys and logs.
- Lane colours `--series-1..4`, assigned in order (keep `laneColour()`); amber is reserved for
  usage-limit and handoff meaning and is not a lane colour. Green = passed, red = failed or needs you.
- Dense but breathable: 13–14 px UI text, 8 px spacing grid, 1 px borders, soft shadows, 10–12 px radii.
  No giant empty areas: the control room must look full and alive at 1440×900 and still work at 1280×720.
- Motion: small and purposeful (state-dot pulse while working, card enter, banner slide, drawer slide).
  Everything is off under `prefers-reduced-motion`.
- Responsive: under ~1200 px the Activity column moves below; under ~800 px everything stacks and the
  drawer goes full width.
- Accessibility: real buttons, `aria-selected` on view tabs, `role="dialog"` on the drawer, visible focus
  rings, `role="status"` on toasts and the banner.

## How to check your work

1. `uv run data-factory demo --app` starts simulated lanes on http://127.0.0.1:8591/ (it may already be
   running; just refresh). Click through: landing → control room → New ticket → Draft with AI → Create
   (+ start) → watch the cards move → Insights. Check the browser console has no errors and no CSP violations.
2. `uv run pytest tools/tests/test_app.py -q` must still pass.
3. `git diff --stat` must show only the three files above.

Finish with a short summary: what changed and anything you were unsure about.
