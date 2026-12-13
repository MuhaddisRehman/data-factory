# Prompt for Antigravity: build video draft 3 (silent) from script v3

Paste everything below the line into Antigravity, with the workspace open at
`~/Documents/university/MSCS/CS591/Assignments/05FinalProject/`.

---

You are building **draft 3 of a 3-minute product video** for data-factory, whose app is called
**Handoff**. The script is approved and final: `data-factory/docs/video/option-2-script.md` (v3).
Read it in full first. Every scene's **On screen**, **Narration** and **Label** lines are the spec.
Don't change any narration text.

## What you produce

1. **New footage of the real app**, captured with puppeteer, in `video-option2/assets/footage/`.
2. **`video-option2/scripts/build.mjs`, rebuilt for the 8 scenes of v3.** Today it builds the 7
   scenes of v2.
3. **A silent draft render, `video-option2/renders/draft-03.mp4`.** It has no narration yet: the
   build already estimates each scene's timing from its word count when no clip exists, and it
   adds the music bed.
4. **Stills:** one frame per scene in `video-option2/renders/stills/` and a contact sheet.

**No narration, no ElevenLabs, no audio generation of any kind.** That costs credits and is done
later by someone else, after the user agrees.

## How the production folder works (read these files before you edit)

- `video-option2/scripts/build.mjs` writes `index.html`, a HyperFrames composition with GSAP
  timelines, and `renders/option2.srt`.
  - It reads the narration from the script by splitting on `\n## <digit>. ` and taking the `> `
    lines after `**Narration:**`. Keep that parser; it already works with v3.
  - Scene timing: `TARGETS`, `MINIMUMS`, `PAUSES`, then `sceneTimings()`. Lead-in 0.4 s,
    lead-out 0.6 s.
  - Update `TARGETS` and `MINIMUMS` to the v3 table: 10, 15, 30, 30, 30, 25, 27 and 13 s; the hook
    and end card have a minimum of 9 and 13 s. Clear `PAUSES`; it is retuned once the voice exists.
  - Replace the scene destructure (`const [hook, problem, ...] = SCENES`) with the 8 v3 scenes.
- `assets/film.css` is the visual style. Reuse it, extend it if you need to, and keep the look.
- `scripts/mix.mjs` and `scripts/finish.mjs` handle audio and subtitles later. Don't touch them.
- Render: `npx --yes hyperframes@0.10.37 check`, then
  `npx --yes hyperframes@0.10.37 render` (see `package.json`). The output is 1920×1080 at 30 fps.
- A backup of the v2 build is in `video-option2/backup-v2/`. Don't edit or delete it.

## Footage to capture (puppeteer-core, Chrome at `/usr/bin/google-chrome-stable`)

Write a new script, `video-option2/scripts/capture-app.mjs`, in the style of
`capture-dashboard.mjs`.

- **Viewport:** 1600×900 at deviceScaleFactor 2.
- **Form:** PNG frame sequences or timed screenshots, plus a JSON file. The JSON gives, for each
  shot, the time (from a real clock) and the boxes of the elements the camera should zoom to.
- **Every on-screen event must be real:** capture it as it happens, with its real timestamp. Don't
  mock up or retype any UI.

**A. Simulated run, free** (scenes 2, 4, 5 and 6). From `data-factory/`:

```
uv run data-factory demo --app --no-browser --port 8592
```

It prints the address. The session token is already inside the served `index.html`, so just open
the page.

- **Landing page** (scene 2): its handoff animation, then "Open control room".
- **Control room** (scenes 4–5), after you press **Start**:
  - two lanes claim tickets at once;
  - the Moments feed shows `DEMO-3 attempt 1: gates failed: lint`, then `attempt 2: gates passed`;
  - cards move through Pipeline to "Ready for review";
  - sim-codex shows its usage limit and the amber resting bar;
  - the **Handoff banner**: "sim-claude picked up DEMO-5 where sim-codex left off";
  - sim-codex comes back and claims DEMO-6.
- **Insights** (scene 6): the "Who gets the next ticket" table with its "cheapest" badge, and the
  log line `routed DEMO-5 ... $0.004/success ... $0.009/success`. Switch to Raw log if needed.

Find out whether the demo tickets are queued at start or wait for Start: read
`data-factory/tools/factory/app_ui/` and `demo/`. Don't edit anything in `data-factory/`.

**B. Real draft by Antigravity** (scene 3). This uses a little of the user's Antigravity quota;
the user has agreed to that for one draft only. From `data-factory/`:

1. Back up `tickets.yaml` to `/tmp/tickets.yaml.bak`.
2. Run `uv run data-factory app --no-browser --port 8593`.
3. Open **New ticket** and type `count the missing values in each column`.
4. Set **Drafted by** to `antigravity` and press **Draft with AI**. Record the wait, sped up, with
   a "sped up" label, then the form filling in.
5. Tick **Also create a tests ticket** and press **Create ticket**. **Don't press Start.**
6. Stop the app and restore `tickets.yaml` from the backup.

If the draft fails, or more than one draft would be needed, stop. Report it instead of retrying.

**C. Proof** (scene 7) needs no capture. Build it in HTML from these real files:

- `data-factory/data/bench/results.jsonl`: three bars, A $0.58, B $1.80 and C $0.98, each
  "9 of 9 hidden checks".
- `data-factory/.factory/runs.jsonl`, the rows from 13 Dec: Codex built DF-1 in 27 s on the first
  try; Antigravity wrote DF-2's tests in 38 s on the first try.

## Scene 1 (the hook)

There's no real footage of an assistant hitting its limit. Build it in HTML, in the film's style:

- a generic chat panel whose answer stops with "You've reached your usage limit.";
- beside it, a second panel, idle.

Use no real product logos or trademark UI. Label the panels "Assistant A" and "Assistant B".

## Labels

Each **Label** line in the script is a small caption, bottom left, about 2 s, in a monospace
style, near the start of its scene.

Scenes 4 and 5 also carry a permanent small "simulated assistants" tag while demo footage is on
screen.

## Rules

- **Edit only these files:** `video-option2/scripts/build.mjs`, the new
  `scripts/capture-app.mjs`, `assets/film.css` and `assets/footage/`, and the
  `index.html`, `renders/` and `renders/stills/` outputs.
- **Don't edit anything under `data-factory/`.** Restoring `tickets.yaml` is the one exception.
- No new npm packages. `gsap`, `puppeteer-core` and `qrcode` are already there. No CDN.
- No network calls besides `npx hyperframes` and the one Antigravity draft.
- Every number on screen must come from a file named above or from the captured footage. Don't
  type numbers in by hand.

## When you finish, report

- what you captured and its real timestamps;
- each scene's start and end from the build's report;
- any spec line you couldn't meet, and why;
- the paths of the render and the contact sheet.
