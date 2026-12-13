# Handoff app: frontend design brief

Paste everything below the line into Gemini (Canvas or Stitch). Attach the three files in
`tools/factory/app_ui/web/` (`index.html`, `style.css`, `app.js`) so it sees the current version.

---

## What this is

**Handoff** is a local dashboard for a "software factory": several AI coding agents ("lanes", for
example claude, codex, gemini) take turns on tickets for a small Python library. A dispatcher hands
each ticket to the AI expected to finish it most cheaply, runs quality gates on the result, and
passes unfinished work to another AI when one hits its usage limit. The app polls `/api/state`
once a second. It runs on localhost for one user, a grad student demoing it in a video, so it must
look good in a screen recording at 1280–1920 px wide.

## Screens (three tabs in the header)

Header: logo + "Handoff" + project name; tabs Live / Tickets / History; on the right a run
indicator (dot + "Running"/"Stopped") with a Start or Stop button.

1. **Live**
   - A row of **lane cards**, one per AI. Each shows its name, an on/off checkbox, a state
     (Working · Waiting for a ticket · Resting: usage limit · Drafting a ticket · Stopped · Off) and
     one line of detail (the ticket key it's on, "back in 42 s", or "takes impl, tests tickets").
     Each lane has its own colour (`--series-1`…`--series-4`).
   - Left: a dark **console** showing every log line, timestamps dimmed, lines coloured good/bad/
     warn/info.
   - Right: a **Moments** feed, newest first: time, lane name, event ("gates passed", "hit its usage
     limit", "continues the unfinished work").
2. **Tickets**
   - A kanban **board**: Waiting · Working · Built, tests next · Ready for review · Needs you · Done.
     Cards show a key (DEMO-3), a summary, pills (kind, difficulty, "on codex", "built by claude",
     an orange "unfinished work from gemini" handoff pill), red "why it's blocked" lines, a note and
     sometimes a "Put back in the queue" button.
   - A **New ticket** panel: describe an idea in one line, choose a template and an AI, press
     "Draft it" (spinner while the AI works), and the form below fills itself in with a short
     highlight. Fields: summary, kind, difficulty, files, acceptance criteria (one per line), "also
     create a tests ticket", test files.
3. **History**: three tables, numbers right-aligned:
   - "Who gets the next ticket": per kind+difficulty group, each AI's runs, passes, pass rate,
     average cost, cost per finished ticket; the best row in each group is highlighted.
   - "Each AI so far": runs, passes, usage limits hit, cost, cost per pass.
   - "Every run": time, ticket, AI, outcome badge (review/built = good, usage limit = warn, else
     bad), tries, seconds, cost, "continued from".

## What I want from you

A visual redesign that feels like a polished developer tool (think Linear or Vercel dashboard):
clear hierarchy, calm palette, lane colours that read at a glance, the handoff moment visually
special, since that's the story of the demo. Light theme is required; a dark theme via
`prefers-color-scheme` is welcome if every text/background pair stays at WCAG AA contrast.

## Hard constraints: the JavaScript must keep working unchanged

`app.js` renders most of the markup itself, so:

- **Output only a new `style.css` and, if needed, a new `index.html`.** Do not change `app.js`.
- No frameworks, no build step, no external fonts or CDNs (it runs offline). Plain CSS.
- Keep the `<meta name="df-token" content="{{TOKEN}}">` tag and `<script src="app.js">` exactly.
- Keep every `id` in `index.html`: `project-name, run-dot, run-label, start, stop, toast, lanes,
  console, feed, board, new-ticket-button, new-ticket, nt-idea, nt-template, nt-lane, nt-draft,
  nt-draft-state, ticket-form, nt-test-files, scorecard, lane-stats, runs, tab-live, tab-tickets,
  tab-history`, and the form field `name`s (`summary, kind, difficulty, files, acceptance,
  with_tests, test_files`).
- Keep `.tab[data-tab]` buttons and `.panel` sections; the JS toggles `.active` on both.
  `#new-ticket` must stay a `<details>` element.
- Style these classes, which the JS generates:
  - Run indicator: `#run-dot.on`. Toast: `.toast`, `.toast.bad`.
  - Lane card: `.lane` with `.s-working | .s-waiting | .s-resting | .s-drafting | .s-stopped | .s-off`,
    plus `.off` when disabled; inline CSS var `--c` = lane colour; children `.lane-top`,
    `.state-dot`, `.lane-name`, `.lane-state`, `.lane-meta`, a checkbox label.
  - Console `<pre class="console">` holds `<span class="good|bad|warn|info">` lines and
    `<span class="when">` timestamps. Feed `<ol class="feed">` holds `<li class="good|bad|warn|info">`
    with `<time>` and `<strong>` (lane name).
  - Board: `.board > .column > h3 + .ticket`; ticket parts `.key`, `.tags > .pill`, `.pill.handoff`,
    `.why`, `.note`, `button[data-retry]`.
  - Tables: `.table-wrap > table.table`, `th.num`/`td.num`, `tr.best`, `.swatch` (uses `--c`),
    `.status.good|warn|bad`.
  - Form: `.filled` (briefly added to fields after an AI draft; animate a highlight),
    `button.busy` (spinner), `button.primary`, `.muted`, `.small`, `small`.
- Keep the variables `--series-1` … `--series-4`; the JS assigns them to lanes in order.

Give me the full `style.css` (and `index.html` if you changed it) as complete files.
