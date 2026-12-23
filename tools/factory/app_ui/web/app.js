// Handoff app. One page: landing, control room, insights and the ticket composer.
// Polls /api/state once a second and only touches DOM nodes whose HTML actually changed.
"use strict";

const TOKEN = document.querySelector('meta[name="df-token"]').content;
const POLL_MS = 1000;
const DRAFT_POLL_MS = 800;
const LANDING_HISTORY_EVERY_MS = 5000;
const TOAST_MS = 4000;
const BANNER_MS = 12000;
const PULSE_MS = 2600;
const ENTER_CLASS_MS = 700;
const SERIES_COUNT = 6;
const MOMENTS_SHOWN = 60;
const STICK_TO_BOTTOM_PX = 40;
const SECONDS_PER_MINUTE = 60;
const SECONDS_PER_HOUR = 3600;
const PERCENT = 100;
const STORAGE_SEEN_LANDING = "handoff.seenLanding";
const STORAGE_RELOADED_FOR_TOKEN = "handoff.reloadedForToken";
const KEY_PATTERN = /(?<![/\w-])\b[A-Z][A-Z0-9]*-\d+\b(?![/\w-])/g;
const VIEWS = ["landing", "control", "insights", "setup"];

const COLUMNS = [
    { status: "todo", title: "Queue", isOptional: false },
    { status: "in_progress", title: "Working", isOptional: false },
    { status: "built", title: "Built", subtitle: "tests next", isOptional: false },
    { status: "review", title: "Ready for review", isOptional: false },
    { status: "needs_human", title: "Needs you", isOptional: true },
    { status: "done", title: "Done", isOptional: true },
];
const STATE_LABELS = {
    working: "Working",
    waiting: "Waiting for a ticket",
    resting: "Usage limit · resting",
    drafting: "Drafting a ticket",
    stopped: "On",
    off: "Off",
};
const DIFFICULTIES = ["easy", "medium", "hard"];
const KIND_LABELS = { impl: "code", tests: "tests" };

// Log lines worth a moment, first match wins. `tone` colours it, `icon` picks the glyph.
const MOMENT_KINDS = [
    { name: "error", pattern: /^error: |^factory stopped: |worktree failed|is not (installed|signed in); /, tone: "bad", icon: "alert" },
    { name: "handoff", pattern: /continues the unfinished work/, tone: "handoff", icon: "handoff" },
    { name: "limit", pattern: /hit its usage limit/, tone: "warn", icon: "pause" },
    { name: "saved", pattern: /saved its unfinished work/, tone: "warn", icon: "save" },
    { name: "failed", pattern: /gates failed/, tone: "bad", icon: "cross" },
    { name: "nothing", pattern: /attempt \d+: no changes$/, tone: "bad", icon: "cross" },  // said done, changed nothing
    { name: "passed", pattern: /gates passed/, tone: "good", icon: "check" },
    { name: "review", pattern: /-> review/, tone: "good", icon: "flag" },
    { name: "approved", pattern: /approved and (sent|added) /, tone: "good", icon: "check" },
    { name: "requeued", pattern: /put back in the queue/, tone: "neutral", icon: "route" },
    { name: "built", pattern: /built; waiting/, tone: "good", icon: "box" },
    { name: "needs", pattern: /-> needs_human/, tone: "bad", icon: "alert" },
    { name: "claimed", pattern: /claimed /, tone: "info", icon: "arrow" },
    { name: "routed", pattern: /routed /, tone: "neutral", icon: "route" },
    { name: "drafted", pattern: /drafted it|created /, tone: "neutral", icon: "pencil" },
];
const ICON_PATHS = {
    handoff: '<path d="M3 5.5h8.5L9 3M13 10.5H4.5L7 13"/>',
    pause: '<path d="M6 4v8M10 4v8"/>',
    save: '<path d="M4 3h8v10l-4-2.5L4 13z"/>',
    cross: '<path d="M4.5 4.5l7 7M11.5 4.5l-7 7"/>',
    check: '<path d="M3.5 8.5l3 3 6-7"/>',
    flag: '<path d="M4 14V3M4 3.5h7.5l-1.5 2.5 1.5 2.5H4"/>',
    box: '<path d="M2.5 5.5L8 3l5.5 2.5v5L8 13l-5.5-2.5zM2.5 5.5L8 8l5.5-2.5M8 8v5"/>',
    alert: '<path d="M8 3.5v5.5M8 11.8v.2"/>',
    arrow: '<path d="M3 8h9M8.5 4.5L12 8l-3.5 3.5"/>',
    route: '<path d="M4 13V9a3 3 0 0 1 3-3h5M9.5 3.5L12 6l-2.5 2.5"/>',
    pencil: '<path d="M3 13l1-3.5L10.5 3l2.5 2.5L6.5 12z"/>',
};

const $ = selector => document.querySelector(selector);
const renderedHtml = new WeakMap();
const app = {
    data: null,
    history: null,
    historyFetchedAt: 0,
    laneColours: {},
    view: "landing",
    activity: "moments",
    focusLane: null,
    seenLines: null,
    placements: null,
    pulseUntil: {},
    restTotals: {},
    runStartedAt: null,
    lastLogSignature: "",
    composerOpener: null,
    isDrafting: false,
    isReachable: true,
    problem: "", // the app answers, but with an error (e.g. a ticket file it cannot read)
};

// ------------------------------------------------------------------ helpers
function esc(text) {
    return String(text ?? "").replace(/[&<>"']/g, character =>
        ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[character]);
}

async function api(path, body) {
    const options = body === undefined
        ? { headers: { "X-DF-Token": TOKEN } }
        : {
            method: "POST",
            headers: { "X-DF-Token": TOKEN, "Content-Type": "application/json" },
            body: JSON.stringify(body),
        };
    const response = await fetch(path, options);
    if (response.status === 403 && !sessionStorage.getItem(STORAGE_RELOADED_FOR_TOKEN)) {
        // The app restarted and handed out a new token: load the page again, once, to get it.
        sessionStorage.setItem(STORAGE_RELOADED_FOR_TOKEN, "1");
        location.reload();
        return new Promise(() => {});
    }
    if (response.ok) sessionStorage.removeItem(STORAGE_RELOADED_FOR_TOKEN);
    const data = await response.json();
    if (data.error) throw new Error(data.error);
    return data.result !== undefined ? data.result : data;
}

// The desktop app can open another project in this window; a browser tab shows the command instead.
let isProjectSwitcherMounted = false;
async function showProjectSwitcher() {
    if (isProjectSwitcherMounted) return;
    isProjectSwitcherMounted = true;
    try {
        const view = await mountProjectSwitcher($("#project-switch"));
        $("#project-switch").hidden = !view.can_switch;
        $("#project-switch-terminal").hidden = Boolean(view.can_switch);
    } catch {
        isProjectSwitcherMounted = false;
    }
}

function setHtml(element, html) {
    if (renderedHtml.get(element) === html) return false;
    element.innerHTML = html;
    renderedHtml.set(element, html);
    return true;
}

function elementFromHtml(html) {
    const template = document.createElement("template");
    template.innerHTML = html.trim();
    return template.content.firstElementChild;
}

// Keeps `container`'s children in step with `items` ([{key, html}]), replacing only changed ones.
// Returns the keys whose node was created fresh.
function patchKeyed(container, items) {
    const existing = new Map();
    [...container.children].forEach(node => existing.set(node.dataset.key, node));
    const freshKeys = new Set();
    let previous = null;
    items.forEach(({ key, html }) => {
        let node = existing.get(key);
        if (!node || renderedHtml.get(node) !== html) {
            const fresh = elementFromHtml(html);
            fresh.dataset.key = key;
            renderedHtml.set(fresh, html);
            if (node) node.replaceWith(fresh);
            node = fresh;
            freshKeys.add(key);
        }
        existing.delete(key);
        const expected = previous ? previous.nextSibling : container.firstChild;
        if (node !== expected) container.insertBefore(node, expected);
        previous = node;
    });
    existing.forEach(node => node.remove());
    return freshKeys;
}

function toast(message, isBad = false) {
    const box = $("#toast");
    box.textContent = message;
    box.className = "toast" + (isBad ? " bad" : "");
    box.hidden = false;
    clearTimeout(toast.timer);
    toast.timer = setTimeout(() => { box.hidden = true; }, TOAST_MS);
}

function showError(error) {
    toast(error.message || String(error), true);
}

function laneColour(name) {
    if (!(name in app.laneColours)) {
        app.laneColours[name] = `var(--series-${Object.keys(app.laneColours).length % SERIES_COUNT + 1})`;
    }
    return app.laneColours[name];
}

function isKnownLane(name) {
    return Boolean(name) && name in app.laneColours;
}

function laneInitial(name) {
    const lastWord = String(name || "?").split(/[-_/ ]/).filter(Boolean).pop() || "?";
    return lastWord[0].toUpperCase();
}

function avatar(name, sizeClass = "") {
    return `<span class="avatar ${sizeClass}" style="--lane:${laneColour(name)}">${esc(laneInitial(name))}</span>`;
}

function laneChip(name) {
    if (!name) return "";
    return `<span class="lane-chip" style="--lane:${laneColour(name)}">${avatar(name, "xs")}<span class="lane-chip-name">${esc(name)}</span></span>`;
}

function keyChips(escapedText) {
    return escapedText.replace(KEY_PATTERN, key => `<span class="key-chip">${key}</span>`);
}

function laneFromBranch(branch) {
    const text = String(branch || "");
    if (!text.includes("/")) return text;
    return text.split("/")[1] || "";
}

function clock(totalSeconds) {
    const seconds = Math.max(0, Math.round(totalSeconds));
    const hours = Math.floor(seconds / SECONDS_PER_HOUR);
    const minutes = Math.floor((seconds % SECONDS_PER_HOUR) / SECONDS_PER_MINUTE);
    const rest = String(seconds % SECONDS_PER_MINUTE).padStart(2, "0");
    return hours ? `${hours}:${String(minutes).padStart(2, "0")}:${rest}` : `${String(minutes).padStart(2, "0")}:${rest}`;
}

function shortClock(totalSeconds) {
    const seconds = Math.max(0, Math.round(totalSeconds));
    return `${Math.floor(seconds / SECONDS_PER_MINUTE)}:${String(seconds % SECONDS_PER_MINUTE).padStart(2, "0")}`;
}

function money(value, digits = 3) {
    return value === null || value === undefined ? "–" : `$${Number(value).toFixed(digits)}`;
}

function percent(fraction) {
    return `${Math.round(fraction * PERCENT)}%`;
}

function localTime(isoText) {
    const when = new Date(isoText);
    if (Number.isNaN(when.getTime())) return "";
    const time = when.toLocaleTimeString([], { hour12: false });
    const isToday = when.toDateString() === new Date().toDateString();
    return isToday ? time : `${when.toLocaleDateString([], { day: "numeric", month: "short" })} ${time}`;
}

function plural(count, word, pluralWord = `${word}s`) {
    return `${count} ${count === 1 ? word : pluralWord}`;
}

function icon(name) {
    return `<svg viewBox="0 0 16 16" width="12" height="12" fill="none" stroke="currentColor" stroke-width="1.9"
        stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICON_PATHS[name] || ""}</svg>`;
}

function parseLogLine(line) {
    const match = String(line).match(/^\[(\d\d:\d\d:\d\d)\] \[([^\]]+)\] (.*)$/);
    return match ? { time: match[1], lane: match[2], text: match[3] } : { time: "", lane: "", text: String(line) };
}

function ticketByKey(key) {
    return (app.data?.board || []).find(ticket => ticket.key === key);
}

// ------------------------------------------------------------------ views
function showView(name) {
    app.view = name;
    document.body.dataset.view = name;
    document.querySelectorAll(".view-tab").forEach(tab =>
        tab.setAttribute("aria-selected", String(tab.dataset.view === name)));
    if (name !== "landing") localStorage.setItem(STORAGE_SEEN_LANDING, "1");
    if (location.hash !== `#${name}`) history.replaceState(null, "", `#${name}`);
    if (name === "insights" || name === "landing") refreshHistory(true);
    if (name === "setup") refreshSetup();
    $(".main").scrollTo(0, 0);
}

function initialView() {
    const fromHash = location.hash.slice(1);
    if (VIEWS.includes(fromHash)) return fromHash;
    return localStorage.getItem(STORAGE_SEEN_LANDING) ? "control" : "landing";
}

// ------------------------------------------------------------------ run status
function updateRunStatus(isRunning, isStopping, startedAtSeconds) {
    app.runStartedAt = isRunning ? startedAtSeconds * 1000 : null;
    $("#start").hidden = isRunning;
    $("#stop").hidden = !isRunning || isStopping;
    $("#stop-now").hidden = !isStopping;
    $("#nt-autostart-row").hidden = isRunning;
    tickTimer();
}

function tickTimer() {
    const pill = $("#run-pill");
    const label = $("#run-label");
    if (!app.isReachable) {
        pill.dataset.status = "error";
        label.textContent = "App not reachable";
        pill.title = "";
        return;
    }
    if (app.problem) {
        pill.dataset.status = "error";
        label.textContent = "Something is wrong";
        pill.title = app.problem;
        return;
    }
    pill.title = "";
    if (app.data?.is_stopping) {
        pill.dataset.status = "stopped";
        label.textContent = "Finishing current work…";
        return;
    }
    const isRunning = Boolean(app.data?.is_running);
    pill.dataset.status = isRunning ? "running" : "stopped";
    label.textContent = isRunning
        ? `Running ${clock((Date.now() - (app.runStartedAt || Date.now())) / 1000)}`
        : "Stopped";
}

// ------------------------------------------------------------------ lanes
// An AI that is on and has nothing known to be wrong with it.
function isUsable(lane) {
    return lane.is_enabled && !lane.problem;
}

function laneLabel(lane) {
    if (["working", "drafting", "resting"].includes(lane.state)) return STATE_LABELS[lane.state];
    if (lane.problem) return lane.is_enabled ? lane.problem : `Off · ${lane.problem.toLowerCase()}`;
    if (lane.is_waiting_for_review) return "Waiting for your review";
    if (lane.state !== "stopped") return STATE_LABELS[lane.state] || lane.state;
    if (!lane.is_checked) return "Checking…";
    return lane.is_tested ? "Ready" : "On · not tested yet"; // "Ready" only once it passed its test
}

function hasAnotherAi(name) {
    return (app.data?.lanes || []).some(lane => lane.name !== name && isUsable(lane));
}

function laneBody(lane) {
    if (lane.state === "working") {
        const [key, ...rest] = String(lane.ticket || "").split(": ");
        const summary = rest.join(": ") || ticketByKey(key)?.summary || "";
        const handoff = ticketByKey(key)?.resume_branch
            ? `<span class="lane-handoff-tag">⇄ continuing ${esc(laneFromBranch(ticketByKey(key).resume_branch))}'s work</span>` : "";
        return `<div class="lane-ticket"><span class="key">${esc(key)}</span><span class="lane-ticket-summary">${esc(summary)}</span></div>
            ${handoff}<div class="progress indeterminate" role="progressbar" aria-label="Working on ${esc(key)}"></div>`;
    }
    if (lane.state === "resting") {
        const total = Math.max(app.restTotals[lane.name] || 0, lane.rest_seconds, 1);
        const remaining = Math.min(PERCENT, (lane.rest_seconds / total) * PERCENT);
        return `<div class="lane-rest"><span>Back in</span><strong class="mono">${shortClock(lane.rest_seconds)}</strong></div>
            <div class="progress resting"><span style="width:${remaining.toFixed(1)}%"></span></div>
            <p class="lane-hint">${hasAnotherAi(lane.name) ? "Another AI can carry on its work." : "Its work is saved. It tries again then."}</p>`;
    }
    if (lane.state === "drafting") {
        return `<p class="lane-hint">Reading the project to draft a ticket…</p><div class="progress indeterminate"></div>`;
    }
    if (lane.problem && lane.is_enabled) {
        return `<p class="lane-hint">${esc(lane.problem_detail)}</p>
            <button type="button" class="button small" data-open-setup>Open Set up</button>`;
    }
    if (lane.is_waiting_for_review) {
        return '<p class="lane-hint">Enough finished changes are waiting for you. Approve some and work carries on.</p>';
    }
    const takes = lane.takes || [];
    return `<div class="takes"><span class="takes-label">Takes</span>${DIFFICULTIES.map(difficulty =>
        `<span class="take${takes.includes(difficulty) ? " is-on" : ""}">${difficulty}</span>`).join("")}</div>`;
}

function laneCard(lane) {
    const isRunning = Boolean(app.data?.is_running);
    const isPulsing = (app.pulseUntil[lane.name] || 0) > Date.now();
    const isStuckOff = Boolean(lane.problem) && !lane.is_enabled;
    const switchTitle = isRunning ? "Stop the factory to switch AIs on or off"
        : isStuckOff ? `${lane.problem_detail} Fix it in Set up.` : `Switch ${lane.name} ${lane.is_enabled ? "off" : "on"}`;
    return `<article class="lane-card s-${esc(lane.state)}${lane.is_enabled ? "" : " is-off"}${lane.problem && lane.is_enabled ? " is-broken" : ""}${isPulsing ? " is-pulsing" : ""}"
            style="--lane:${laneColour(lane.name)}">
        <div class="lane-head">
            ${avatar(lane.name)}
            <div class="lane-id">
                <span class="lane-name">${esc(lane.name)}</span>
                <span class="lane-state"><span class="state-dot"></span>${esc(laneLabel(lane))}</span>
            </div>
            <label class="switch" title="${esc(switchTitle)}">
                <input type="checkbox" role="switch" data-lane-toggle="${esc(lane.name)}" aria-label="${esc(lane.name)} on"
                    ${lane.is_enabled ? "checked" : ""} ${isRunning || isStuckOff ? "disabled" : ""}>
                <span class="switch-track" aria-hidden="true"></span>
            </label>
        </div>
        <div class="lane-body">${laneBody(lane)}</div>
    </article>`;
}

function renderLanes(lanes) {
    lanes.forEach(lane => {
        if (lane.state === "resting") {
            app.restTotals[lane.name] = Math.max(app.restTotals[lane.name] || 0, lane.rest_seconds);
        } else {
            delete app.restTotals[lane.name];
        }
    });
    patchKeyed($("#lanes"), lanes.map(lane => ({ key: lane.name, html: laneCard(lane) })));
    const onCount = lanes.filter(lane => lane.is_enabled).length;
    const brokenCount = lanes.filter(lane => lane.is_enabled && lane.problem).length;
    $("#lanes-meta").textContent = `${onCount} of ${lanes.length} on${brokenCount ? ` · ${brokenCount} can't work` : ""}`;
}

// ------------------------------------------------------------------ board
function ticketLanes(ticket) {
    return [ticket.claimed_lane, ticket.lane, ticket.built_lane, laneFromBranch(ticket.resume_branch)].filter(Boolean);
}

function ticketCard(ticket) {
    const isRunning = Boolean(app.data?.is_running);
    const owner = ticket.claimed_lane || ticket.lane || "";
    const handoffLane = ticket.resume_branch ? laneFromBranch(ticket.resume_branch) || "another AI" : "";
    const blocked = ticket.blocked || [];
    const canRetry = ticket.status === "needs_human" || (ticket.status === "in_progress" && !isRunning);
    const kind = ticket.kind || "impl";
    const difficulty = ticket.difficulty || "";
    const tags = [
        `<span class="pill kind-${esc(kind)}">${esc(KIND_LABELS[kind] || kind)}</span>`,
        difficulty ? `<span class="pill difficulty d-${esc(difficulty)}"><span class="pips" aria-hidden="true"><i></i><i></i><i></i></span>${esc(difficulty)}</span>` : "",
        ticket.covers ? `<button type="button" class="pill link" data-goto="${esc(ticket.covers)}">tests for <span class="mono">${esc(ticket.covers)}</span></button>` : "",
        ticket.built_lane && ticket.built_lane !== owner ? `<span class="pill built-by">built by ${esc(ticket.built_lane)}</span>` : "",
    ].filter(Boolean).join("");
    return `<article class="ticket${handoffLane ? " is-handoff" : ""}${blocked.length ? " is-blocked" : ""} st-${esc(ticket.status)}"
            data-ticket="${esc(ticket.key)}" data-lanes="${esc(ticketLanes(ticket).join(" "))}">
        ${handoffLane ? `<div class="handoff-strip">⇄ continues ${esc(handoffLane)}'s unfinished work</div>` : ""}
        <header class="ticket-head">
            <span class="key">${esc(ticket.key)}</span>
            ${owner ? laneChip(owner) : ""}
        </header>
        <p class="ticket-summary">${esc(ticket.summary)}</p>
        <div class="tags">${tags}</div>
        ${blocked.length ? `<ul class="blocked">${blocked.map(reason => `<li>${esc(reason)}</li>`).join("")}</ul>` : ""}
        ${ticket.published ? `<p class="ticket-note">Approved. ${/^https:\/\//.test(ticket.published)
            ? `<a href="${esc(ticket.published)}" target="_blank" rel="noreferrer">Open the pull request</a>`
            : ticket.status === "done" ? `${esc(ticket.published)}.`
            : `Sent as ${esc(ticket.published)}; open its pull request on GitHub.`}</p>` : ""}
        ${ticket.note && !ticket.published && !ticket.merged ? `<p class="ticket-note">${esc(ticket.note)}</p>` : ""}
        ${approvalBlock(ticket)}
        ${canRetry ? `<button type="button" class="button small" data-retry="${esc(ticket.key)}">Put back in the queue</button>` : ""}
    </article>`;
}

// What a person approves: the exact commit and what each check said about it. Approving names this
// check by its id, so the engine refuses it if anything it covers changed in the meantime.
function verificationBlock(ticket, record) {
    const passed = record.checks.filter(check => check.is_passed).length;
    const checks = record.checks.map(check => `<li class="${check.is_passed ? "is-passed" : "is-failed"}">
            <span class="check-name">${esc(check.name)}</span>
            <span class="check-line">${esc(check.summary || (check.is_passed ? "passed" : "failed"))}</span></li>`).join("");
    const acceptance = (ticket.acceptance || []).length
        ? `<p class="evidence-hint">Not checked automatically: read the ${ticket.acceptance.length === 1 ? "acceptance line" : `${ticket.acceptance.length} acceptance lines`} yourself before approving.</p>`
        : "";
    return `<div class="evidence">
        <p class="evidence-head">Checked commit <span class="mono" title="${esc(record.candidate)}">${esc(record.candidate.slice(0, 7))}</span>
            for ${esc(record.target)}${record.target_commit ? ` at <span class="mono" title="${esc(record.target_commit)}">${esc(record.target_commit.slice(0, 7))}</span>` : ""}
            · ${passed} of ${record.checks.length} checks passed</p>
        <ul class="evidence-checks">${checks}</ul>
        ${acceptance}
    </div>`;
}

function approvalBlock(ticket) {
    if (ticket.merged) {
        return `<p class="ticket-note">Added to your project (main is at <span class="mono">${esc(ticket.merged.slice(0, 7))}</span>).${app.data?.try?.can_try ? " Try it to see the change." : ""}</p>`;
    }
    if (ticket.approved_with) {
        return `<p class="evidence-hint">Approved together with its tests, <button type="button" class="pill link" data-goto="${esc(ticket.approved_with)}"><span class="mono">${esc(ticket.approved_with)}</span></button>.</p>`;
    }
    const record = ticket.verification;
    const key = esc(ticket.key);
    const id = esc(record ? record.id : "");
    const buttons = [
        ticket.can_merge ? `<button type="button" class="button small primary" data-approve="${key}" data-verification="${id}"
            title="Moves ${esc(record.target)} on this computer to exactly the commit above. Nothing is uploaded.">Approve: add to my project</button>` : "",
        ticket.can_send ? `<button type="button" class="button small" data-send="${key}" data-verification="${id}"
            title="Uploads exactly the commit above and opens a pull request">Send to GitHub instead</button>` : "",
        ticket.can_check_again ? `<button type="button" class="button small" data-check-again="${key}">Check again</button>` : "",
        ticket.can_reject ? `<button type="button" class="button small ghost" data-reject="${key}"
            title="Keeps the work on its branch; Put back in the queue continues from it">Reject</button>` : "",
    ].filter(Boolean).join("");
    return `${record ? verificationBlock(ticket, record) : ""}
        ${ticket.approval_problem ? `<ul class="blocked"><li>${esc(ticket.approval_problem)}</li></ul>` : ""}
        ${buttons ? `<div class="ticket-actions">${buttons}</div>` : ""}`;
}

function emptyHint(status, isRunning) {
    const hints = {
        todo: "Nothing queued. Press <kbd>N</kbd> to write a ticket.",
        in_progress: isRunning ? "Waiting for a ticket an AI can take." : "No one is working. Press Start.",
        built: "Code that passed its gates waits here for its tests.",
        review: "Finished, gated work lands here.",
    };
    return `<p class="column-empty">${hints[status] || "Empty."}</p>`;
}

function pipelineSummary(board) {
    const count = status => board.filter(ticket => ticket.status === status).length;
    const parts = [
        `${count("todo")} queued`,
        `${count("in_progress")} working`,
        `${count("built")} built`,
        `${count("review")} ready for review`,
    ];
    const needsYou = count("needs_human");
    if (needsYou) parts.push(`<span class="tone-bad">${needsYou} need${needsYou === 1 ? "s" : ""} you</span>`);
    const handoffs = board.filter(ticket => ticket.resume_branch && ["todo", "in_progress"].includes(ticket.status)).length;
    if (handoffs) parts.push(`<span class="tone-handoff">⇄ ${plural(handoffs, "handoff")}</span>`);
    return parts.join(' <span class="sep">·</span> ');
}

// The empty board's guide: what to do first, and whether Start is still needed.
function renderFirstChangeGuide() {
    const { lanes = [], is_running: isRunning, try: trying } = app.data;
    const [title, note] = !lanes.some(isUsable)
        ? ["Turn on an AI", "None can work yet. Open Set up and turn one on, then press Start."]
        : isRunning
            ? ["Your AI picks it up", "Handoff is already started. It checks the change on a clean copy."]
            : ["Press Start", "Your AI makes the change; Handoff checks it on a clean copy."];
    $("#first-start-title").textContent = title;
    $("#first-start-note").textContent = note;
    $("#first-approve-note").textContent = "It joins your project only then."
        + (trying?.can_try ? " Press Try it to see it." : "");
}

function renderBoard(board) {
    const isEmpty = board.length === 0;
    $("#onboarding").hidden = !isEmpty;
    $("#board").hidden = isEmpty;
    setHtml($("#pipeline-summary"), isEmpty ? "No tickets yet" : pipelineSummary(board));
    if (isEmpty) {
        renderFirstChangeGuide();
        return;
    }

    const isRunning = Boolean(app.data?.is_running);
    const isFirstRender = app.placements === null;
    const previousPlacements = app.placements || new Map();
    app.placements = new Map(board.map(ticket => [ticket.key, ticket.status]));
    const visibleColumns = COLUMNS.filter(column =>
        !column.isOptional || board.some(ticket => ticket.status === column.status));

    patchKeyed($("#board"), visibleColumns.map(column => ({
        key: column.status,
        html: `<section class="kanban-column col-${column.status}" aria-label="${esc(column.title)}">
            <header class="kanban-head"><span class="kanban-title">${esc(column.title)}${column.subtitle
                ? ` <span class="kanban-subtitle">${esc(column.subtitle)}</span>` : ""}</span>
                <span class="kanban-count"></span></header>
            <div class="kanban-body"></div></section>`,
    })));

    visibleColumns.forEach(column => {
        const columnNode = $(`#board [data-key="${column.status}"]`);
        const tickets = board.filter(ticket => ticket.status === column.status);
        setHtml(columnNode.querySelector(".kanban-count"), String(tickets.length));
        const items = tickets.length
            ? tickets.map(ticket => ({ key: ticket.key, html: ticketCard(ticket) }))
            : [{ key: "__empty", html: emptyHint(column.status, isRunning) }];
        const freshKeys = patchKeyed(columnNode.querySelector(".kanban-body"), items);
        if (isFirstRender) return;
        tickets.forEach(ticket => {
            if (!freshKeys.has(ticket.key) || previousPlacements.get(ticket.key) === ticket.status) return;
            const node = columnNode.querySelector(`[data-key="${CSS.escape(ticket.key)}"]`);
            node.classList.add("is-entering");
            setTimeout(() => node.classList.remove("is-entering"), ENTER_CLASS_MS);
        });
    });
    applyLaneFocus();
}

function applyLaneFocus() {
    const board = $("#board");
    board.classList.toggle("is-focusing", Boolean(app.focusLane));
    board.querySelectorAll(".ticket").forEach(card => {
        const isMatch = Boolean(app.focusLane) && card.dataset.lanes.split(" ").includes(app.focusLane);
        card.classList.toggle("is-focus", isMatch);
    });
    document.querySelectorAll(".lane-card").forEach(card =>
        card.classList.toggle("is-hovered", card.dataset.key === app.focusLane));
}

function goToTicket(key) {
    const card = $(`#board [data-ticket="${CSS.escape(key)}"]`);
    if (!card) {
        toast(`${key} is not on the board`, true);
        return;
    }
    card.scrollIntoView({ block: "center", inline: "center", behavior: "smooth" });
    card.classList.remove("is-flashing");
    void card.offsetWidth; // restart the flash
    card.classList.add("is-flashing");
}

// ------------------------------------------------------------------ activity
function momentKind(text) {
    return MOMENT_KINDS.find(kind => kind.pattern.test(text));
}

function readableMoment(text) {
    return text
        .replace(/ -> review/, " → ready for review")
        .replace(/ -> needs_human/, " → needs you");
}

function momentItem(line) {
    const parsed = parseLogLine(line);
    const kind = momentKind(parsed.text);
    const laneHtml = isKnownLane(parsed.lane)
        ? `<span class="moment-lane" style="--lane:${laneColour(parsed.lane)}">${esc(parsed.lane)}</span>`
        : `<span class="moment-lane is-system">${esc(parsed.lane || "app")}</span>`;
    return `<li class="moment tone-${kind.tone} m-${kind.name}">
        <span class="moment-icon">${icon(kind.icon)}</span>
        <div class="moment-body">
            <div class="moment-meta">${laneHtml}<time>${esc(parsed.time)}</time></div>
            <p class="moment-text">${keyChips(esc(readableMoment(parsed.text)))}</p>
        </div>
    </li>`;
}

function renderMoments(lines) {
    const moments = lines.filter(line => momentKind(parseLogLine(line).text)).slice(-MOMENTS_SHOWN).reverse();
    if (!moments.length) {
        patchKeyed($("#moments"), [{
            key: "__empty",
            html: `<li class="timeline-empty">Press Start. Claims, gate results, usage limits and handoffs show up here.</li>`,
        }]);
        return;
    }
    const occurrences = {};
    patchKeyed($("#moments"), moments.map(line => {
        occurrences[line] = (occurrences[line] || 0) + 1;
        return { key: `${line}#${occurrences[line]}`, html: momentItem(line) };
    }));
}

function consoleLine(line) {
    const parsed = parseLogLine(line);
    const kind = momentKind(parsed.text);
    const tone = kind ? kind.tone : "plain";
    if (!parsed.time) return `<span class="log-line tone-${tone}">${esc(line)}</span>`;
    return `<span class="log-line tone-${tone}"><span class="log-time">${esc(parsed.time)}</span> <span class="log-lane">[${esc(parsed.lane)}]</span> ${esc(parsed.text)}</span>`;
}

function renderLog(lines) {
    const signature = `${lines.length}|${lines[lines.length - 1] || ""}|${app.laneColoursSignature || ""}`;
    if (signature === app.lastLogSignature) return;
    app.lastLogSignature = signature;
    renderMoments(lines);
    const box = $("#console");
    const isAtBottom = box.scrollHeight - box.scrollTop - box.clientHeight < STICK_TO_BOTTOM_PX;
    box.innerHTML = lines.map(consoleLine).join("\n") || '<span class="log-line tone-plain">The log is empty.</span>';
    if (isAtBottom) box.scrollTop = box.scrollHeight;
}

function showActivity(name) {
    app.activity = name;
    document.querySelectorAll(".segment").forEach(segment =>
        segment.setAttribute("aria-selected", String(segment.dataset.activity === name)));
    $("#moments-scroll").hidden = name !== "moments";
    $("#console").hidden = name !== "raw";
    if (name === "raw") $("#console").scrollTop = $("#console").scrollHeight;
}

// ------------------------------------------------------------------ handoff banner
function watchForHandoffs(lines) {
    if (app.seenLines === null) {
        app.seenLines = new Set(lines);
        return;
    }
    lines.filter(line => !app.seenLines.has(line)).forEach(line => {
        const parsed = parseLogLine(line);
        if (/hit its usage limit/.test(parsed.text)) {
            showBanner("limit", `${parsed.lane} hit its usage limit. ${hasAnotherAi(parsed.lane)
                ? "Its unfinished work goes to the next free AI." : "Its unfinished work is saved until it can continue."}`);
            pulseLanes([parsed.lane]);
        }
        const handoff = parsed.text.match(/^(\S+) continues the unfinished work of (\S+)/);
        if (handoff) {
            const previousLane = laneFromBranch(handoff[2]) || "another AI";
            showBanner("handoff", `Handoff: ${parsed.lane} picked up ${handoff[1]} where ${previousLane} left off.`);
            pulseLanes([parsed.lane, previousLane]);
        }
    });
    app.seenLines = new Set(lines); // the log is capped, so only the current window matters
}

function showBanner(kind, message) {
    const banner = $("#banner");
    banner.className = `banner banner-${kind}`;
    $("#banner-icon").textContent = kind === "handoff" ? "⇄" : "⏸";
    $("#banner-text").textContent = message;
    banner.hidden = false;
    void banner.offsetWidth; // restart the slide-in
    banner.classList.add("is-shown");
    clearTimeout(showBanner.timer);
    showBanner.timer = setTimeout(hideBanner, BANNER_MS);
}

function hideBanner() {
    $("#banner").hidden = true;
}

function pulseLanes(names) {
    const until = Date.now() + PULSE_MS;
    names.filter(Boolean).forEach(name => { app.pulseUntil[name] = until; });
}

// ------------------------------------------------------------------ landing
function renderLanding(data) {
    $("#live-project").textContent = data.project || "–";
    setHtml($("#live-lanes"), data.lanes.length
        ? data.lanes.map(lane => `<span class="live-lane${isUsable(lane) ? "" : " is-off"}" style="--lane:${laneColour(lane.name)}">
            <span class="live-lane-dot"></span>${esc(lane.name)}</span>`).join("")
        : "none yet");
    $("#live-queue").textContent = String(data.board.filter(ticket => ticket.status === "todo").length);
    const lanes = data.lanes.map(lane => lane.name);
    if (lanes[0]) {
        $("#demo-name-a").textContent = lanes[0];
        $("#demo-strip").textContent = `⇄ continues ${lanes[0]}'s work`;
    }
    if (lanes[1]) $("#demo-name-b").textContent = lanes[1];
    if (app.history) {
        const totals = historyTotals(app.history);
        $("#live-runs").textContent = String(totals.runs);
        $("#live-pass").textContent = totals.judged ? percent(totals.passed / totals.judged) : "–";
    }
}

// ------------------------------------------------------------------ insights
function historyTotals(history) {
    const lanes = history.lanes || [];
    const sum = field => lanes.reduce((total, lane) => total + (Number(lane[field]) || 0), 0);
    return {
        runs: sum("runs"),
        passed: sum("passed"),
        judged: sum("judged"),
        limits: sum("limits"),
        cost: sum("cost"),
        unknownCosts: sum("unknown_costs"),
        handoffs: (history.runs || []).filter(run => run.resumed_from).length,
    };
}

function kpiTile(label, value, detail = "", tone = "") {
    return `<div class="kpi${tone ? ` tone-${tone}` : ""}"><span class="kpi-label">${label}</span>
        <span class="kpi-value">${value}</span><span class="kpi-detail">${detail}</span></div>`;
}

function renderKpis(history) {
    const totals = historyTotals(history);
    setHtml($("#kpis"), [
        kpiTile("Runs", String(totals.runs), `${plural(totals.passed, "passed", "passed")}`),
        kpiTile("Pass rate", totals.judged ? percent(totals.passed / totals.judged) : "–", "of runs that were not cut short"),
        kpiTile("Cost at API prices", totals.unknownCosts === totals.runs ? "–" : money(totals.cost, 2),
            totals.unknownCosts ? `${plural(totals.unknownCosts, "run")} with no known cost`
                : totals.passed ? `${money(totals.cost / totals.passed)} per pass` : "no passes yet"),
        kpiTile("Usage limits hit", String(totals.limits), "an AI ran out mid-ticket", totals.limits ? "warn" : ""),
        kpiTile("Handoffs", `⇄ ${totals.handoffs}`, "runs that continued another AI's work", "handoff"),
    ].join(""));
}

function renderScorecard(scorecard) {
    if (!scorecard.length) {
        setHtml($("#scorecard"), `<tbody><tr><td class="table-empty">No runs yet. Routing starts from an even prior.</td></tr></tbody>`);
        return;
    }
    const groups = [];
    scorecard.forEach(row => {
        const name = `${row.kind} · ${row.difficulty}`;
        if (!groups.length || groups[groups.length - 1].name !== name) groups.push({ name, kind: row.kind, rows: [] });
        groups[groups.length - 1].rows.push(row);
    });
    const head = `<thead><tr><th>AI</th><th class="num">Runs</th><th class="num">Passed</th><th title="Careful with few runs: it starts at one half and moves with every result">Estimated pass rate</th>
        <th class="num">Avg cost</th><th class="num">Cost per finished ticket</th></tr></thead>`;
    // With no cost on record nobody is "cheapest" yet, and one AI alone is not a comparison.
    const isCheapest = (group, index) => index === 0 && group.rows[0].cost_per_success !== null
        && group.rows.filter(row => row.cost_per_success !== null).length > 1;
    const body = groups.map(group => `<tbody>
        <tr class="group-row"><th colspan="6"><span class="pill kind-${esc(group.kind)}">${esc(KIND_LABELS[group.kind] || group.kind)}</span>
            ${esc(group.name.split(" · ")[1] || "")}</th></tr>
        ${group.rows.map((row, index) => `<tr class="${isCheapest(group, index) ? "is-cheapest" : ""}">
            <td>${laneChip(row.lane)}${isCheapest(group, index) ? '<span class="badge good">cheapest</span>' : ""}</td>
            <td class="num">${row.runs}</td><td class="num">${row.passes}</td>
            <td>${row.runs === 0 ? '<span class="muted">no runs yet</span>' : `<span class="rate"><span class="rate-bar"><span style="width:${(row.pass_rate * PERCENT).toFixed(0)}%;--lane:${laneColour(row.lane)}"></span></span>
                <span class="mono">${Number(row.pass_rate).toFixed(2)}</span></span>`}</td>
            <td class="num">${money(row.mean_cost)}</td><td class="num strong">${money(row.cost_per_success)}</td>
        </tr>`).join("")}</tbody>`).join("");
    setHtml($("#scorecard"), head + body);
}

function renderLaneStats(lanes) {
    setHtml($("#lane-stats"), lanes.length ? lanes.map(lane => `
        <div class="lane-stat" style="--lane:${laneColour(lane.lane)}">
            <div class="lane-stat-head">${avatar(lane.lane)}<span class="lane-name">${esc(lane.lane)}</span></div>
            <dl>
                <div><dt>Runs</dt><dd>${lane.runs}</dd></div>
                <div><dt>Passed</dt><dd>${lane.passed}</dd></div>
                <div><dt>Limits</dt><dd class="${lane.limits ? "tone-warn" : ""}">${lane.limits}</dd></div>
                <div><dt>Cost</dt><dd>${money(lane.cost, 3)}</dd></div>
                <div class="wide"><dt>Cost per pass</dt><dd>${money(lane.cost_per_pass)}</dd></div>
            </dl>
        </div>`).join("") : `<p class="table-empty">No runs yet.</p>`);
}

function outcomeBadge(outcome) {
    const labels = { quota: "usage limit", stopped: "stopped by you", unavailable: "AI not set up", needs_human: "needs you" };
    const tone = ["review", "built", "done"].includes(outcome) ? "good"
        : ["quota", "stopped", "unavailable"].includes(outcome) ? "warn" : "bad";
    const label = labels[outcome] || outcome;
    return `<span class="badge ${tone}">${esc(label)}</span>`;
}

function renderRuns(runs) {
    const head = `<thead><tr><th>Time</th><th>Ticket</th><th>AI</th><th>Outcome</th><th class="num">Tries</th>
        <th class="num">Seconds</th><th class="num">Cost</th><th>Continued from</th></tr></thead>`;
    const body = runs.length ? runs.map(run => `<tr${run.resumed_from ? ' class="is-handoff-row"' : ""}>
        <td class="mono muted">${esc(localTime(run.at))}</td>
        <td><span class="key">${esc(run.ticket)}</span></td>
        <td>${laneChip(run.lane)}</td>
        <td>${outcomeBadge(run.outcome)}</td>
        <td class="num">${esc(run.attempts)}</td>
        <td class="num">${esc(run.seconds)}</td>
        <td class="num">${money(run.cost_usd, 4)}</td>
        <td>${run.resumed_from ? `<span class="badge handoff">⇄ ${esc(laneFromBranch(run.resumed_from) || run.resumed_from)}</span>` : ""}</td>
    </tr>`).join("") : `<tr><td colspan="8" class="table-empty">No runs yet.</td></tr>`;
    setHtml($("#runs"), head + `<tbody>${body}</tbody>`);
}

function renderInsights(history) {
    renderKpis(history);
    renderScorecard(history.scorecard || []);
    renderLaneStats(history.lanes || []);
    renderRuns(history.runs || []);
}

async function refreshHistory(isForced = false) {
    const now = Date.now();
    const isDue = app.view === "insights" || now - app.historyFetchedAt > LANDING_HISTORY_EVERY_MS;
    if (!isForced && !isDue) return;
    app.historyFetchedAt = now;
    try {
        app.history = await api("/api/history");
        if (app.view === "insights") renderInsights(app.history);
        if (app.data) renderLanding(app.data);
    } catch (error) {
        if (app.view === "insights") showError(error);
    }
}

// ------------------------------------------------------------------ composer
function isComposerOpen() {
    return $("#composer").classList.contains("is-open");
}

function openComposer() {
    if (hasNoAi()) { // an AI has to be on, and able to work, before it can draft or take a ticket
        toast("Set up an AI that can work first.");
        showView("setup");
        return;
    }
    if (app.view === "landing") showView("control");
    app.composerOpener = document.activeElement;
    const composer = $("#composer");
    composer.classList.add("is-open");
    composer.setAttribute("aria-hidden", "false");
    $("#scrim").classList.add("is-open");
    document.body.classList.add("has-drawer");
    $("#nt-autostart").checked = !app.data?.is_running;
    $("#nt-autostart-row").hidden = Boolean(app.data?.is_running);
    setTimeout(() => $("#nt-idea").focus(), 50);
}

function closeComposer() {
    const composer = $("#composer");
    composer.classList.remove("is-open");
    composer.setAttribute("aria-hidden", "true");
    $("#scrim").classList.remove("is-open");
    document.body.classList.remove("has-drawer");
    if (app.composerOpener && document.contains(app.composerOpener)) app.composerOpener.focus();
}

function resetComposer() {
    $("#ticket-form").reset();
    $("#ticket-form").hidden = true;
    $("#nt-submit").disabled = true;
    $("#nt-idea").value = "";
    $("#nt-idea-hint").hidden = true;
    $("#nt-draft-state").textContent = "";
    syncTestFiles();
}

function showDetailsStep() {
    const form = $("#ticket-form");
    form.hidden = false;
    $("#nt-submit").disabled = false;
    syncTestFiles();
    form.scrollIntoView({ block: "start", behavior: "smooth" });
}

function fillSelect(select, options) {
    const current = select.value;
    const html = options.map(option => `<option>${esc(option)}</option>`).join("");
    if (setHtml(select, html) && options.includes(current)) select.value = current;
}

function splitList(text, separator) {
    return String(text || "").split(separator).map(item => item.trim()).filter(Boolean);
}

function syncTestFiles() {
    const form = $("#ticket-form");
    const isCode = form.kind.value === "impl";
    $("#nt-with-tests-row").hidden = !isCode;
    $("#nt-test-files").hidden = !isCode || !form.with_tests.checked;
}

function fillForm(ticket) {
    const form = $("#ticket-form");
    form.summary.value = ticket.summary || "";
    form.kind.value = ticket.kind || "impl";
    form.difficulty.value = ticket.difficulty || "medium";
    form.files.value = (ticket.files || []).join(", ");
    form.acceptance.value = (ticket.acceptance || []).join("\n");
    form.with_tests.checked = Boolean(ticket.with_tests);
    form.test_files.value = (ticket.test_files || []).join(", ");
    showDetailsStep();
    form.querySelectorAll("input:not([type=checkbox]), textarea, select").forEach(field => {
        field.classList.remove("is-filled");
        void field.offsetWidth; // restart the highlight
        field.classList.add("is-filled");
    });
}

async function draft() {
    if (app.isDrafting) return;
    const idea = $("#nt-idea").value.trim();
    if (!idea) {
        $("#nt-idea-hint").hidden = false;
        $("#nt-idea").focus();
        return;
    }
    $("#nt-idea-hint").hidden = true;
    const button = $("#nt-draft");
    const label = $("#nt-draft-state");
    const laneName = $("#nt-lane").value;
    app.isDrafting = true;
    button.disabled = true;
    button.classList.add("is-busy");
    label.className = "draft-state is-working";
    label.textContent = `${laneName} is reading the project…`;
    try {
        const id = await api("/api/tickets/draft", { template: $("#nt-template").value, lane: laneName, idea });
        for (;;) {
            await new Promise(resolve => setTimeout(resolve, DRAFT_POLL_MS));
            const status = await api("/api/tickets/draft/status", { id });
            if (status.state === "working") continue;
            label.className = `draft-state ${status.state === "done" ? "is-done" : "is-failed"}`;
            label.textContent = status.state === "done"
                ? (status.message || "Drafted. Check it, then create.")
                : (status.message || "Drafting failed.");
            if (status.state === "done" && status.ticket) fillForm(status.ticket);
            else toast(status.message || "Drafting failed", true);
            break;
        }
    } catch (error) {
        label.className = "draft-state is-failed";
        label.textContent = error.message;
        showError(error);
    } finally {
        app.isDrafting = false;
        button.disabled = false;
        button.classList.remove("is-busy");
    }
}

async function createTicket(event) {
    event.preventDefault();
    const form = $("#ticket-form");
    if (form.hidden) return;
    if (!form.reportValidity()) return;
    const isCode = form.kind.value === "impl";
    const shouldStart = $("#nt-autostart").checked && !app.data?.is_running;
    const submit = $("#nt-submit");
    submit.disabled = true;
    try {
        const keys = await api("/api/tickets/add", {
            summary: form.summary.value.trim(),
            kind: form.kind.value,
            difficulty: form.difficulty.value,
            files: splitList(form.files.value, ","),
            acceptance: splitList(form.acceptance.value, "\n"),
            with_tests: form.with_tests.checked && isCode,
            test_files: isCode && form.with_tests.checked ? splitList(form.test_files.value, ",") : [],
        });
        closeComposer();
        resetComposer();
        toast(`Created ${keys.join(" and ")}`);
        if (shouldStart) await api("/api/start", {});
        await refresh();
    } catch (error) {
        submit.disabled = false;
        showError(error);
    }
}

function trapFocus(event) {
    if (event.key !== "Tab" || !isComposerOpen()) return;
    const focusable = [...$("#composer").querySelectorAll("button, input, select, textarea")]
        .filter(element => !element.disabled && element.offsetParent !== null);
    if (!focusable.length) return;
    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
    }
}

// ------------------------------------------------------------------ main loop
function assignLaneColours(lanes) {
    lanes.forEach(lane => laneColour(lane.name));
    app.laneColoursSignature = Object.keys(app.laneColours).join(",");
}

async function refresh() {
    let data;
    try {
        data = await api("/api/state");
        app.isReachable = true;
        app.problem = "";
    } catch (error) {
        app.isReachable = !(error instanceof TypeError); // fetch throws TypeError when nobody answers
        const problem = app.isReachable ? error.message : "";
        if (problem && problem !== app.problem) showError(error);
        app.problem = problem;
        tickTimer();
        return;
    }
    data.lanes = data.lanes || [];
    data.board = data.board || [];
    data.log = data.log || [];
    data.templates = data.templates || [];
    app.data = data;
    assignLaneColours(data.lanes);
    $("#project-name").textContent = data.project || "";
    const mode = data.is_demo ? "Demo" : "Live";
    $("#project-mode").textContent = mode;
    $("#checkout").textContent = data.checkout;
    $("#project-context").title = [data.project_path, data.checkout, "Switch project"].join("\n");
    $("#project-path").textContent = data.project_path;
    $("#project-branch").textContent = mode + " · " + data.checkout;
    document.title = data.project ? `Handoff · ${data.project}` : "Handoff";
    updateRunStatus(Boolean(data.is_running), Boolean(data.is_stopping), Number(data.started_at) || Date.now() / 1000);
    watchForHandoffs(data.log);
    renderLanes(data.lanes);
    renderBoard(data.board);
    renderLog(data.log);
    renderLanding(data);
    updateSetup(data);
    renderTry(data.try);
    fillSelect($("#nt-template"), data.templates);
    // Only AIs that are on and can work are offered for drafting.
    fillSelect($("#nt-lane"), data.lanes.filter(isUsable).map(lane => lane.name));
    $("#nt-tests-by").textContent = data.lanes.filter(isUsable).length > 1
        ? "Another AI writes its tests once this is built."
        : "The same AI writes its tests once this is built. Turn on a second AI for an independent check.";
    if (app.view !== "control") refreshHistory();
}

// ------------------------------------------------------------------ try it
const TRY_ACTIVE = ["setting_up", "running"];

function renderTry(trying) {
    const canTry = Boolean(trying?.can_try);
    const isActive = canTry && TRY_ACTIVE.includes(trying.state);
    $("#try-it").hidden = !canTry;
    $("#try-it").disabled = isActive;
    $("#try-it").title = canTry ? `Runs ${trying.command} in your project folder` : "";
    if (isActive) app.isTryShown = true;
    $("#try-panel").hidden = !canTry || !app.isTryShown || trying.state === "idle";
    if (!canTry) return;
    $("#try-message").textContent = trying.message;
    $("#try-stop").hidden = !isActive;
    const output = $("#try-output");
    if (output.textContent !== trying.output) {
        output.textContent = trying.output;
        output.scrollTop = output.scrollHeight;
    }
}

function runAction(path) {
    return api(path, {}).then(refresh).catch(showError);
}

function isTyping(target) {
    return target instanceof HTMLElement && (target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName));
}

function bindEvents() {
    $("#logo").addEventListener("click", () => showView("landing"));
    $("#landing-open").addEventListener("click", () => showView(hasNoAi() ? "setup" : "control"));
    $("#landing-open-top").addEventListener("click", () => showView(hasNoAi() ? "setup" : "control"));
    $("#landing-write").addEventListener("click", openComposer);
    $("#onboarding-new").addEventListener("click", openComposer);
    $("#try-it").addEventListener("click", () => { app.isTryShown = true; runAction("/api/try/start"); });
    $("#try-stop").addEventListener("click", () => runAction("/api/try/stop"));
    $("#try-close").addEventListener("click", () => { app.isTryShown = false; $("#try-panel").hidden = true; });
    document.querySelectorAll(".view-tab").forEach(tab =>
        tab.addEventListener("click", () => showView(tab.dataset.view)));
    document.querySelectorAll(".segment").forEach(segment =>
        segment.addEventListener("click", () => showActivity(segment.dataset.activity)));

    $("#start").addEventListener("click", () => {
        if (hasNoAi()) showView("setup");
        else runAction("/api/start");
    });
    $("#stop").addEventListener("click", () => runAction("/api/stop"));
    $("#stop-now").addEventListener("click", () => runAction("/api/stop-now"));
    $("#new-ticket-button").addEventListener("click", openComposer);
    $("#banner-close").addEventListener("click", hideBanner);

    const lanes = $("#lanes");
    lanes.addEventListener("click", event => {
        if (event.target.closest("[data-open-setup]")) showView("setup");
    });
    lanes.addEventListener("change", event => {
        const box = event.target.closest("input[data-lane-toggle]");
        if (!box) return;
        api("/api/lanes/enabled", { name: box.dataset.laneToggle, is_enabled: box.checked })
            .then(refresh).catch(error => { box.checked = !box.checked; showError(error); });
    });
    const focusLane = name => {
        if (app.focusLane === name) return;
        app.focusLane = name;
        applyLaneFocus();
    };
    lanes.addEventListener("pointerover", event => focusLane(event.target.closest(".lane-card")?.dataset.key || null));
    lanes.addEventListener("pointerleave", () => focusLane(null));
    lanes.addEventListener("focusin", event => focusLane(event.target.closest(".lane-card")?.dataset.key || null));
    lanes.addEventListener("focusout", () => focusLane(null));

    $("#board").addEventListener("click", event => {
        const retry = event.target.closest("button[data-retry]");
        if (retry) {
            retry.disabled = true;
            api("/api/tickets/retry", { key: retry.dataset.retry }).then(refresh).catch(error => {
                retry.disabled = false;
                showError(error);
            });
            return;
        }
        const actions = [
            ["data-approve", "/api/tickets/approve", "approve"],
            ["data-send", "/api/tickets/send", "send"],
            ["data-reject", "/api/tickets/reject", "reject"],
            ["data-check-again", "/api/tickets/check-again", "checkAgain"],
        ];
        for (const [attribute, path, name] of actions) {
            const button = event.target.closest(`button[${attribute}]`);
            if (!button) continue;
            button.disabled = true;
            api(path, { key: button.dataset[name], verification: button.dataset.verification || "" })
                .then(refresh).catch(error => {
                    button.disabled = false;
                    showError(error);
                });
            return;
        }
        const link = event.target.closest("[data-goto]");
        if (link) goToTicket(link.dataset.goto);
    });

    $("#composer-close").addEventListener("click", closeComposer);
    $("#composer-cancel").addEventListener("click", closeComposer);
    $("#scrim").addEventListener("click", closeComposer);
    $("#nt-draft").addEventListener("click", draft);
    $("#nt-myself").addEventListener("click", () => {
        showDetailsStep();
        const summary = $("#ticket-form").summary;
        if (!summary.value) summary.value = $("#nt-idea").value.trim();
        summary.focus();
    });
    $("#nt-idea").addEventListener("input", () => { $("#nt-idea-hint").hidden = true; });
    $("#nt-idea").addEventListener("keydown", event => {
        if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
            event.preventDefault();
            draft();
        }
    });
    $("#ticket-form").addEventListener("submit", createTicket);
    $("#ticket-form").with_tests.addEventListener("change", syncTestFiles);
    $("#ticket-form").kind.addEventListener("change", syncTestFiles);
    $("#ticket-form").addEventListener("animationend", event => event.target.classList.remove("is-filled"));

    $("#project-context").addEventListener("click", () => {
        $("#project-details").showModal();
        showProjectSwitcher();
    });
    document.addEventListener("keydown", event => {
        if ($("#project-details").open) return;
        trapFocus(event);
        if (event.key === "Escape" && isComposerOpen()) {
            event.preventDefault();
            closeComposer();
            return;
        }
        const isPlainKey = !event.ctrlKey && !event.metaKey && !event.altKey;
        if (isPlainKey && (event.key === "n" || event.key === "N") && !isComposerOpen() && !isTyping(event.target)) {
            event.preventDefault();
            openComposer();
        }
    });
}

function start() {
    if (/Mac|iPhone|iPad/.test(navigator.platform || "")) $("#nt-draft-kbd").textContent = "⌘ ↵";
    bindEvents();
    bindSetup();
    syncTestFiles();
    showActivity("moments");
    showView(initialView());
    window.addEventListener("hashchange", () => {
        const name = location.hash.slice(1);
        if (VIEWS.includes(name) && name !== app.view) showView(name);
    });
    refresh();
    setInterval(refresh, POLL_MS);
    setInterval(tickTimer, POLL_MS / 2);
}

start();
