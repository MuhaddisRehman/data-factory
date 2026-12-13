// data-factory app. Trimmed port of Game Factory's app.js: polls /api/state once a second.
"use strict";

const TOKEN = document.querySelector('meta[name="df-token"]').content;
const POLL_MS = 1000;
const DRAFT_POLL_MS = 800;
const COLUMNS = [
    ["todo", "Waiting"],
    ["in_progress", "Working"],
    ["built", "Built, tests next"],
    ["review", "Ready for review"],
    ["needs_human", "Needs you"],
    ["done", "Done"],
];
const STATE_LABELS = {
    working: "Working",
    waiting: "Waiting for a ticket",
    resting: "Resting: usage limit",
    drafting: "Drafting a ticket",
    stopped: "Stopped",
    off: "Off",
};
// Log lines worth a line in "Moments", with the class that colours them.
const MOMENTS = [
    [/hit its usage limit/, "warn"],
    [/continues the unfinished work/, "good"],
    [/saved its unfinished work/, "warn"],
    [/gates failed/, "bad"],
    [/gates passed/, "good"],
    [/-> review|built; waiting/, "good"],
    [/-> needs_human/, "bad"],
    [/routed /, ""],
    [/drafted it|created /, "good"],
];

const $ = selector => document.querySelector(selector);
const state = { data: null, lastLogLength: -1, lastLogTail: "", laneColours: {} };

function esc(text) {
    return String(text ?? "").replace(/[&<>"']/g, c =>
        ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
}

async function api(path, body) {
    const options = body === undefined
        ? { headers: { "X-DF-Token": TOKEN } }
        : { method: "POST", headers: { "X-DF-Token": TOKEN, "Content-Type": "application/json" },
            body: JSON.stringify(body) };
    const response = await fetch(path, options);
    const data = await response.json();
    if (data.error) throw new Error(data.error);
    return data.result !== undefined ? data.result : data;
}

function toast(message, isBad = false) {
    const box = $("#toast");
    box.textContent = message;
    box.className = "toast" + (isBad ? " bad" : "");
    box.hidden = false;
    clearTimeout(toast.timer);
    toast.timer = setTimeout(() => { box.hidden = true; }, 4000);
}

function laneColour(name) {
    if (!(name in state.laneColours)) {
        state.laneColours[name] = `var(--series-${Object.keys(state.laneColours).length % 4 + 1})`;
    }
    return state.laneColours[name];
}

// ------------------------------------------------------------------ Live
function renderLanes(lanes) {
    $("#lanes").innerHTML = lanes.map(lane => {
        const meta = lane.state === "working" ? esc(lane.ticket)
            : lane.state === "resting" ? `back in ${lane.rest_seconds} s`
            : `takes ${esc(lane.takes.join(", ") || "nothing")} tickets`;
        return `<div class="lane s-${lane.state}${lane.is_enabled ? "" : " off"}" style="--c:${laneColour(lane.name)}">
            <div class="lane-top"><span class="state-dot"></span><span class="lane-name">${esc(lane.name)}</span>
              <label><input type="checkbox" data-lane="${esc(lane.name)}" ${lane.is_enabled ? "checked" : ""}
                ${state.data && state.data.is_running ? "disabled" : ""}> on</label></div>
            <div class="lane-state">${STATE_LABELS[lane.state] || esc(lane.state)}</div>
            <div class="lane-meta muted">${meta}</div></div>`;
    }).join("");
}

function lineClass(line) {
    const found = MOMENTS.find(([pattern]) => pattern.test(line));
    return found ? found[1] || "info" : "";
}

function renderLog(lines) {
    const tail = lines[lines.length - 1] || "";
    if (lines.length === state.lastLogLength && tail === state.lastLogTail) return;
    state.lastLogLength = lines.length;
    state.lastLogTail = tail;
    const box = $("#console");
    const isAtBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 40;
    box.innerHTML = lines.map(line => {
        const match = line.match(/^\[(\d\d:\d\d:\d\d)\] (.*)$/);
        const body = match ? `<span class="when">${match[1]}</span> ${esc(match[2])}` : esc(line);
        return `<span class="${lineClass(line)}">${body}</span>`;
    }).join("\n");
    if (isAtBottom) box.scrollTop = box.scrollHeight;
    const moments = lines.filter(line => MOMENTS.some(([pattern]) => pattern.test(line))).slice(-40).reverse();
    $("#feed").innerHTML = moments.map(line => {
        const match = line.match(/^\[(\d\d:\d\d:\d\d)\] \[([^\]]+)\] (.*)$/);
        if (!match) return `<li>${esc(line)}</li>`;
        return `<li class="${lineClass(line)}"><time>${match[1]}</time><strong>${esc(match[2])}</strong> ${esc(match[3])}</li>`;
    }).join("") || `<li class="muted">Press Start. Claims, checks, limits and handovers show up here.</li>`;
}

// ------------------------------------------------------------------ Tickets
function ticketCard(ticket) {
    const tags = [ticket.kind, ticket.difficulty, ticket.covers ? `tests for ${ticket.covers}` : "",
        ticket.claimed_lane ? `on ${ticket.claimed_lane}` : "", ticket.built_lane ? `built by ${ticket.built_lane}` : "",
    ].filter(Boolean).map(tag => `<span class="pill">${esc(tag)}</span>`);
    if (ticket.resume_branch) {
        const lane = ticket.resume_branch.split("/")[1] || "another AI";
        tags.push(`<span class="pill handoff">unfinished work from ${esc(lane)}</span>`);
    }
    const blocked = (ticket.blocked || []).map(reason => `<div class="why">${esc(reason)}</div>`).join("");
    const note = ticket.note ? `<div class="note">${esc(ticket.note)}</div>` : "";
    const canRetry = ticket.status === "needs_human" || (ticket.status === "in_progress" && !state.data.is_running);
    const retry = canRetry ? `<button type="button" data-retry="${esc(ticket.key)}">Put back in the queue</button>` : "";
    return `<div class="ticket"><div><span class="key">${esc(ticket.key)}</span>${esc(ticket.summary)}</div>
        <div class="tags">${tags.join("")}</div>${blocked}${note}${retry}</div>`;
}

function renderBoard(board) {
    $("#board").innerHTML = COLUMNS.map(([status, title]) => {
        const tickets = board.filter(ticket => ticket.status === status);
        if (!tickets.length && (status === "done" || status === "needs_human")) return "";
        return `<div class="column"><h3>${title} · ${tickets.length}</h3>${tickets.map(ticketCard).join("")}</div>`;
    }).join("");
}

function fillSelect(select, options) {
    const current = select.value;
    const html = options.map(option => `<option>${esc(option)}</option>`).join("");
    if (select.dataset.options !== html) {
        select.innerHTML = html;
        select.dataset.options = html;
        if (options.includes(current)) select.value = current;
    }
}

function splitList(text, separator) {
    return String(text || "").split(separator).map(item => item.trim()).filter(Boolean);
}

function fillForm(ticket) {
    const form = $("#ticket-form");
    form.summary.value = ticket.summary;
    form.kind.value = ticket.kind;
    form.difficulty.value = ticket.difficulty;
    form.files.value = ticket.files.join(", ");
    form.acceptance.value = ticket.acceptance.join("\n");
    form.with_tests.checked = ticket.with_tests;
    form.test_files.value = ticket.test_files.join(", ");
    syncTestFiles();
    form.querySelectorAll("input, textarea, select").forEach(field => {
        field.classList.remove("filled");
        void field.offsetWidth; // restart the highlight
        field.classList.add("filled");
    });
}

function syncTestFiles() {
    const form = $("#ticket-form");
    $("#nt-test-files").hidden = !form.with_tests.checked || form.kind.value !== "impl";
}

async function draft() {
    const button = $("#nt-draft");
    const label = $("#nt-draft-state");
    button.disabled = true;
    button.classList.add("busy");
    try {
        const id = await api("/api/tickets/draft", {
            template: $("#nt-template").value, lane: $("#nt-lane").value, idea: $("#nt-idea").value });
        label.textContent = `${$("#nt-lane").value} is reading the project…`;
        for (;;) {
            await new Promise(resolve => setTimeout(resolve, DRAFT_POLL_MS));
            const status = await api("/api/tickets/draft/status", { id });
            if (status.state === "working") continue;
            label.textContent = status.message;
            if (status.state === "done") fillForm(status.ticket);
            else toast(status.message, true);
            break;
        }
    } catch (error) {
        label.textContent = "";
        toast(error.message, true);
    } finally {
        button.disabled = false;
        button.classList.remove("busy");
    }
}

async function createTicket(event) {
    event.preventDefault();
    const form = event.target;
    try {
        const keys = await api("/api/tickets/add", {
            summary: form.summary.value, kind: form.kind.value, difficulty: form.difficulty.value,
            files: splitList(form.files.value, ","), acceptance: splitList(form.acceptance.value, "\n"),
            with_tests: form.with_tests.checked && form.kind.value === "impl",
            test_files: splitList(form.test_files.value, ","),
        });
        toast(`Created ${keys.join(" and ")}`);
        form.reset();
        $("#nt-idea").value = "";
        $("#nt-draft-state").textContent = "";
        $("#new-ticket").open = false;
        refresh();
    } catch (error) {
        toast(error.message, true);
    }
}

// ------------------------------------------------------------------ History
function localTime(isoText) {
    const when = new Date(isoText);
    return Number.isNaN(when.getTime()) ? "" : when.toLocaleTimeString([], { hour12: false });
}

function money(value, digits = 3) {
    return value === null || value === undefined ? "–" : `$${Number(value).toFixed(digits)}`;
}

async function renderHistory() {
    const history = await api("/api/history");
    const swatch = name => `<span class="swatch" style="--c:${laneColour(name)}"></span>${esc(name)}`;
    let lastGroup = "";
    $("#scorecard").innerHTML = `<tr><th>Kind of ticket</th><th>AI</th><th class="num">Runs</th><th class="num">Passed</th>
        <th class="num">Pass rate</th><th class="num">Avg cost</th><th class="num">Cost per finished ticket</th></tr>` +
        (history.scorecard.map(row => {
            const group = `${row.kind}, ${row.difficulty}`;
            const isFirst = group !== lastGroup;
            lastGroup = group;
            return `<tr class="${isFirst && row.runs ? "best" : ""}"><td>${isFirst ? esc(group) : ""}</td><td>${swatch(row.lane)}</td>
                <td class="num">${row.runs}</td><td class="num">${row.passes}</td><td class="num">${row.pass_rate.toFixed(2)}</td>
                <td class="num">${money(row.mean_cost)}</td><td class="num">${money(row.cost_per_success)}</td></tr>`;
        }).join("") || `<tr><td colspan="7" class="muted">No runs yet.</td></tr>`);
    $("#lane-stats").innerHTML = `<tr><th>AI</th><th class="num">Runs</th><th class="num">Passed</th>
        <th class="num">Usage limits hit</th><th class="num">Cost</th><th class="num">Cost per pass</th></tr>` +
        history.lanes.map(lane => `<tr><td>${swatch(lane.lane)}</td><td class="num">${lane.runs}</td>
            <td class="num">${lane.passed}</td><td class="num">${lane.limits}</td><td class="num">${money(lane.cost)}</td>
            <td class="num">${money(lane.cost_per_pass)}</td></tr>`).join("");
    const outcome = row => {
        const kind = ["review", "built"].includes(row.outcome) ? "good" : row.outcome === "quota" ? "warn" : "bad";
        const label = row.outcome === "quota" ? "usage limit" : row.outcome;
        return `<span class="status ${kind}">${esc(label)}</span>`;
    };
    $("#runs").innerHTML = `<tr><th>When</th><th>Ticket</th><th>AI</th><th>Outcome</th><th class="num">Tries</th>
        <th class="num">Seconds</th><th class="num">Cost</th><th>Continued from</th></tr>` +
        history.runs.map(row => `<tr><td>${esc(localTime(row.at))}</td><td>${esc(row.ticket)}</td>
            <td>${swatch(row.lane)}</td><td>${outcome(row)}</td><td class="num">${row.attempts}</td>
            <td class="num">${row.seconds}</td><td class="num">${money(row.cost_usd, 4)}</td>
            <td>${esc(row.resumed_from || "")}</td></tr>`).join("");
}

// ------------------------------------------------------------------ main loop
async function refresh() {
    try {
        const data = await api("/api/state");
        state.data = data;
        $("#project-name").textContent = data.project;
        $("#run-dot").classList.toggle("on", data.is_running);
        $("#run-label").textContent = data.is_running ? "Running" : "Stopped";
        $("#start").hidden = data.is_running;
        $("#stop").hidden = !data.is_running;
        renderLanes(data.lanes);
        renderLog(data.log);
        renderBoard(data.board);
        fillSelect($("#nt-template"), data.templates);
        fillSelect($("#nt-lane"), data.lanes.map(lane => lane.name));
        if ($("#tab-history").classList.contains("active")) await renderHistory();
    } catch (error) {
        $("#run-label").textContent = "App not reachable";
    }
}

function showTab(name) {
    document.querySelectorAll(".tab").forEach(tab => tab.classList.toggle("active", tab.dataset.tab === name));
    document.querySelectorAll(".panel").forEach(panel => panel.classList.toggle("active", panel.id === `tab-${name}`));
    if (name === "history") renderHistory().catch(error => toast(error.message, true));
}

document.querySelectorAll(".tab").forEach(tab => tab.addEventListener("click", () => showTab(tab.dataset.tab)));
$("#start").addEventListener("click", () => api("/api/start", {}).then(refresh).catch(error => toast(error.message, true)));
$("#stop").addEventListener("click", () => api("/api/stop", {}).then(refresh).catch(error => toast(error.message, true)));
$("#new-ticket-button").addEventListener("click", () => {
    $("#new-ticket").open = true;
    $("#nt-idea").focus();
});
$("#nt-draft").addEventListener("click", draft);
$("#ticket-form").addEventListener("submit", createTicket);
$("#ticket-form").with_tests.addEventListener("change", syncTestFiles);
$("#ticket-form").kind.addEventListener("change", syncTestFiles);
$("#lanes").addEventListener("change", event => {
    const box = event.target.closest("input[data-lane]");
    if (!box) return;
    api("/api/lanes/enabled", { name: box.dataset.lane, is_enabled: box.checked })
        .then(refresh).catch(error => toast(error.message, true));
});
$("#board").addEventListener("click", event => {
    const button = event.target.closest("button[data-retry]");
    if (!button) return;
    api("/api/tickets/retry", { key: button.dataset.retry }).then(refresh).catch(error => toast(error.message, true));
});

refresh();
setInterval(refresh, POLL_MS);
