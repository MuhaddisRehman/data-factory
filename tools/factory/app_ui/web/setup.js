// The Set up page: install, sign in, test and turn on each AI, all without a terminal.
// Loaded before app.js and uses its helpers ($, api, esc, avatar, patchKeyed) at run time.
"use strict";

const setup = { data: null, jobs: {}, isLoading: false, hasOpened: false };

function hasNoAi() {
    return Boolean(app.data) && !app.data.lanes.some(isUsable);
}

async function refreshSetup() {
    if (setup.isLoading) return;
    setup.isLoading = true;
    $("#setup-check").disabled = true;
    try {
        setup.data = await api("/api/setup");
        renderSetup();
    } catch (error) {
        showError(error);
    } finally {
        setup.isLoading = false;
        $("#setup-check").disabled = false;
    }
}

// Called by the main loop with every new state.
function updateSetup(data) {
    if (!setup.hasOpened) {
        setup.hasOpened = true;
        if (hasNoAi() && app.view !== "setup") showView("setup"); // first run: start here
    }
    const previous = setup.jobs;
    setup.jobs = data.setup_jobs || {};
    const hasFinished = Object.entries(setup.jobs).some(([name, job]) =>
        job.state !== "working" && previous[name]?.state === "working");
    if (hasFinished) refreshSetup();
    renderSetup();
}

// The one next step for an AI: what its status says and which button moves it forward.
function nextStep(tool) {
    const button = (action, label, isPrimary = true) =>
        `<button type="button" class="button small${isPrimary ? " primary" : ""}" data-setup="${action}" data-name="${esc(tool.name)}">${label}</button>`;
    const guide = tool.help_url
        ? `<a href="${esc(tool.help_url)}" target="_blank" rel="noopener">Install guide</a>` : "";
    if (!tool.is_installed) {
        return { status: "Not installed", tone: "", actions: tool.can_install ? button("install", "Install") : guide };
    }
    if (tool.signed_in === "no") {
        return { status: "Signed out", tone: "", actions: button("sign-in", "Sign in") };
    }
    if (tool.problem) return { status: tool.problem, tone: "", actions: "" };
    const hasPassed = Boolean(tool.is_tested);
    const hasFailed = tool.test?.is_passed === false;
    const status = hasPassed ? "Ready" : hasFailed ? "Test failed" : tool.signed_in === "yes" ? "Signed in" : "Installed";
    return {
        status,
        tone: hasPassed ? "is-good" : hasFailed ? "is-bad" : "",
        actions: button("test", hasPassed ? "Test again" : "Test it", !hasPassed),
    };
}

function setupSwitch(tool) {
    const isRunning = Boolean(app.data?.is_running);
    const canTurnOn = !tool.problem;
    const isDisabled = isRunning || (!canTurnOn && !tool.is_enabled);
    const title = isRunning ? "Stop the factory to switch AIs on or off"
        : isDisabled ? tool.problem_detail : `Switch ${tool.label} ${tool.is_enabled ? "off" : "on"}`;
    return `<label class="switch" style="--lane:${laneColour(tool.name)}" title="${esc(title)}">
        <input type="checkbox" role="switch" data-setup-toggle="${esc(tool.name)}" aria-label="${esc(tool.label)} on"
            ${tool.is_enabled ? "checked" : ""} ${isDisabled ? "disabled" : ""}>
        <span class="switch-track" aria-hidden="true"></span></label>`;
}

function setupNote(tool, job) {
    if (job?.state === "working") {
        const link = job.url
            ? ` <a href="${esc(job.url)}" target="_blank" rel="noopener">Open the sign-in page</a>` : "";
        return `<p class="setup-note" role="status">${esc(job.message)}${link}</p>`;
    }
    if (job) {
        return `<p class="setup-note ${job.state === "done" ? "is-good" : "is-bad"}" role="status">${esc(job.message)}</p>`;
    }
    if (tool.needs_node && !tool.is_installed) {
        return `<p class="setup-note">Needs Node.js first: <a href="https://nodejs.org" target="_blank" rel="noopener">get it here</a>, then check again.</p>`;
    }
    if (tool.problem && tool.signed_in !== "no") return `<p class="setup-note">${esc(tool.problem_detail)}</p>`;
    if (tool.is_installed && !tool.test && tool.signed_in !== "no") {
        return `<p class="setup-note">The test gives it one tiny task and uses a little of your plan.</p>`;
    }
    return "";
}

function toolRow(tool) {
    const job = setup.jobs[tool.name];
    const isWorking = job?.state === "working";
    const step = nextStep(tool);
    const actions = isWorking
        ? (job.action === "test" ? "" : `<button type="button" class="button small" data-setup="cancel" data-name="${esc(tool.name)}">Cancel</button>`)
        : step.actions;
    return `<article class="setup-tool">
        <div class="setup-tool-row">
            ${avatar(tool.name)}
            <div class="setup-tool-id"><strong>${esc(tool.label)}</strong><span>${esc(tool.plan)}</span></div>
            <div class="setup-tool-actions">
                <span class="setup-status ${isWorking ? "" : step.tone}">${isWorking ? "Working…" : step.status}</span>
                ${actions}${setupSwitch(tool)}
            </div>
        </div>
        ${setupNote(tool, job)}
        ${isWorking && job.url && tool.can_paste_code ? `<form class="setup-code" data-code-for="${esc(tool.name)}">
            <input name="code" autocomplete="off" aria-label="Sign-in code" placeholder="If the page shows a code, paste it here">
            <button type="submit" class="button small primary">Send code</button></form>` : ""}
    </article>`;
}

function publishingChoice(value, title, detail, isChecked, isDisabled) {
    return `<label class="setup-choice"><input type="radio" name="publishing" value="${value}"
        ${isChecked ? "checked" : ""} ${isDisabled ? "disabled" : ""}>
        <span><strong>${title}</strong><small>${esc(detail)}</small></span></label>`;
}

function renderSetup() {
    if (!setup.data || app.view !== "setup") return;
    const isRunning = Boolean(app.data?.is_running);
    const enabled = new Map((app.data?.lanes || []).map(lane => [lane.name, lane.is_enabled]));
    const tools = setup.data.tools.map(tool => ({ ...tool, is_enabled: enabled.get(tool.name) ?? tool.is_enabled }));
    if (!isRunning) $("#setup-quit").textContent = "Quit Handoff";
    $("#setup-tools .setup-loading")?.remove();
    patchKeyed($("#setup-tools"), tools.map(tool => ({ key: tool.name, html: toolRow(tool) })));

    const { is_pushing: isPushing, github, shortcut } = setup.data;
    setHtml($("#setup-publishing"),
        publishingChoice("local", "Keep it on this computer", "Approving adds each change to your project here. Nothing is uploaded.", !isPushing, isRunning)
        + publishingChoice("github", "Open pull requests on GitHub",
            github.can_push ? "Nothing is uploaded until you approve a ticket." : github.reason, isPushing, isRunning || !github.can_push));

    const count = tools.filter(tool => tool.is_enabled && !tool.problem).length;
    $("#setup-first-ticket").disabled = count === 0;
    $("#setup-ticket-hint").textContent = count
        ? `${plural(count, "AI is", "AIs are")} on. Describe one change; an AI drafts the rest.`
        : "Turn on an AI that can work above first.";
    $("#setup-shortcut").hidden = !shortcut.is_supported || shortcut.exists;
}

// Resolves to whether it worked, so a control can go back to what is really set.
function runSetup(action, body) {
    return api(`/api/setup/${action}`, body).then(refresh).then(() => true)
        .catch(error => { showError(error); return false; });
}

function bindSetup() {
    $("#setup-check").addEventListener("click", refreshSetup);
    $("#setup-first-ticket").addEventListener("click", () => { showView("control"); openComposer(); });
    $("#setup-shortcut").addEventListener("click", () =>
        runSetup("shortcut", {}).then(refreshSetup));
    $("#setup-quit").addEventListener("click", event => {
        const question = "AIs are working. Save their work and quit?";
        if (app.data?.is_running && event.currentTarget.textContent !== question) {
            event.currentTarget.textContent = question;
            return;
        }
        api("/api/shutdown", {}).then(() => {
            document.body.innerHTML = '<p class="setup-inner">Handoff is closed. You can close this tab.</p>';
        }).catch(showError);
    });
    const tools = $("#setup-tools");
    tools.addEventListener("click", event => {
        const button = event.target.closest("button[data-setup]");
        if (!button) return;
        button.disabled = true;
        runSetup(button.dataset.setup, { name: button.dataset.name }).then(() => { button.disabled = false; });
    });
    tools.addEventListener("submit", event => {
        event.preventDefault();
        const form = event.target;
        runSetup("code", { name: form.dataset.codeFor, code: form.code.value });
    });
    tools.addEventListener("change", event => {
        const box = event.target.closest("input[data-setup-toggle]");
        if (!box) return;
        api("/api/lanes/enabled", { name: box.dataset.setupToggle, is_enabled: box.checked })
            .then(refresh).catch(error => { box.checked = !box.checked; showError(error); });
    });
    $("#setup-publishing").addEventListener("change", event =>
        runSetup("publishing", { is_pushing: event.target.value === "github" }).then(isSaved => {
            if (!isSaved) renderedHtml.delete($("#setup-publishing")); // draw the real choice again
            return refreshSetup();
        }));
}
