// "Start a new project" on the opening page (see tools/factory/new_project.py).
// The engine does every step and decides what is allowed; this page shows the state it reports
// and sends the person's choices. Nothing the AI proposed runs until the person approves it.
// Getting an AI ready uses the same setup actions as the Set up page (/api/setup/*) and the same
// words for each AI's next step (ai-steps.js).
"use strict";

const NEW_POLL_MILLISECONDS = 2000;
const READY_POLL_MILLISECONDS = 1500;
const PROPOSAL_FIELDS = ["checks", "setup", "try", "tests", "check_settings"];
const STAGE_NAMES = {
    generating: "Writing the first version",
    proving: "Checking it on a clean copy",
    repairing: "Fixing it",
};

function programItem(program) {
    const item = document.createElement("li");
    const name = document.createElement("strong");
    name.textContent = program.name;
    const status = document.createElement("span");
    if (!program.program) {
        status.textContent = " — Handoff can't look for this one; check it is installed";
    } else {
        status.className = program.is_found ? "found" : "missing";
        status.textContent = program.is_found ? " — found" : ` — not found (${program.program})`;
    }
    item.append(name, status);
    if (program.needed_for === "try") item.append(" · needed to try it");
    if (program.url && !program.is_found) item.append(" · ", newTabLink(program.url, program.url));
    return item;
}

function newTabLink(url, text) {
    const link = document.createElement("a");
    link.href = url;  // the engine only passes https addresses
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.textContent = text;
    return link;
}

function codeList(text) {
    const lines = text.split("\n").map(line => line.trim()).filter(Boolean);
    const fragment = document.createDocumentFragment();
    lines.forEach((line, index) => {
        if (index) fragment.append(lines.length > 2 && index === lines.length - 1 ? ", then " : index === lines.length - 1 ? " then " : ", ");
        const code = document.createElement("code");
        code.textContent = line;
        fragment.append(code);
    });
    return fragment;
}

// "To check it, Handoff will run: npm test." in plain words above the exact commands (E6).
function proposalSummary(form, programs) {
    const parts = [];
    const sentence = (lead, text) => {
        const paragraph = document.createElement("p");
        paragraph.append(lead, codeList(text), ".");
        parts.push(paragraph);
    };
    if (form.setup.trim()) sentence("To set it up, Handoff will run: ", form.setup);
    if (form.checks.trim()) sentence("To check it: ", form.checks);
    if (form.try.trim()) sentence("To start it so you can use it: ", form.try);
    if (programs.length) {
        const paragraph = document.createElement("p");
        paragraph.append("It needs: ", programs.map(program => `${program.name} (${!program.program
            ? "check it is installed" : program.is_found ? "found" : "not found"})`).join(", "), ".");
        parts.push(paragraph);
    }
    return parts;
}

function clock(seconds) {
    const whole = Math.max(0, Math.floor(seconds));
    const minutes = Math.floor(whole / 60);
    return `${minutes}:${String(whole % 60).padStart(2, "0")}`;
}

function mountNewProject(page) {
    const section = page.querySelector("#new-project");
    if (!section) return null;
    const form = section.querySelector(".new-project-form");
    const startButton = form.querySelector("button[type=submit]");
    const hint = section.querySelector(".new-hint");
    const gitLine = section.querySelector(".ready-git");
    const cards = section.querySelector(".ai-cards");
    const refreshButton = section.querySelector(".ready-refresh");
    const useAiName = section.querySelector(".use-ai-name");
    const progress = section.querySelector(".new-progress");
    const stage = section.querySelector(".new-stage");
    const message = section.querySelector(".new-message");
    const summary = section.querySelector(".new-summary");
    const programs = section.querySelector(".new-programs");
    const output = section.querySelector(".new-output");
    const proposal = section.querySelector(".new-proposal");
    const proposalSummaryBox = proposal.querySelector(".proposal-summary");
    const identity = section.querySelector(".new-identity");
    const unfinishedHeading = section.querySelector(".new-unfinished-heading");
    const unfinished = section.querySelector(".new-unfinished");
    const buttons = {
        open: section.querySelector(".new-open"),
        repair: section.querySelector(".new-repair"),
        again: section.querySelector(".new-again"),
        cancel: section.querySelector(".new-cancel"),
        recheck: section.querySelector(".new-recheck"),
    };
    let current = null;  // the start on screen
    let filledFormFor = "";  // the state and form last copied into the proposal fields
    let pollTimer = null;
    let clockTimer = null;
    let readyTimer = null;
    let choices = { ais: [], git: { is_found: true }, starts: [] };
    let jobs = {};  // the setup jobs the engine reports (install, sign-in, test)
    let selected = "";  // the AI the person picked; kept across every refresh
    let hasFilledParent = false;

    // ---------------------------------------------------------------- getting ready (E2)
    const selectedAi = () => choices.ais.find(ai => ai.name === selected);

    const updateStart = () => {
        const ai = selectedAi();
        const isGitFound = Boolean(choices.git?.is_found);
        startButton.disabled = !(ai?.is_ready && isGitFound);
        useAiName.textContent = ai ? ai.label : "this AI";
        if (!isGitFound) sayIn(hint, "Install Git first (see Get ready above).", true);
        else if (!ai) sayIn(hint, "Pick the AI that writes it.");
        else if (!ai.is_ready) sayIn(hint, `${ai.label} isn't ready yet: ${aiNextStep(ai).status.toLowerCase()}.`, true);
        else sayIn(hint, "");
    };

    const renderGit = git => {
        gitLine.replaceChildren();
        gitLine.classList.toggle("is-good", Boolean(git.is_found));
        gitLine.classList.toggle("bad", !git.is_found);
        if (git.is_found) {
            gitLine.textContent = "Git is installed.";
            return;
        }
        gitLine.append("Handoff needs Git to keep your project's history. ",
            newTabLink(git.url, "Download Git"), git.hint ? ` ${git.hint}` : "",
            " Then press Check again.");
    };

    const jobNote = (ai, job) => {
        const note = document.createElement("p");
        note.className = "ai-card-note";
        if (job?.state === "working") {
            note.append(job.message);
            if (job.url) note.append(" ", newTabLink(job.url, "Open the sign-in page"));
        } else if (job) {
            note.textContent = job.message;
            note.classList.toggle("is-bad", job.state !== "done");
        } else {
            const step = aiNextStep(ai);
            if (step.needsNode) {
                note.append("Needs Node.js first: ", newTabLink(NODE_DOWNLOAD, "get it here"), ", then press Check again.");
            } else if (ai.problem && ai.signed_in !== "no") {
                note.textContent = ai.problem_detail || ai.problem;
            } else if (step.action?.kind === "test" && !ai.is_tested) {
                note.textContent = ai.signed_in === "yes"
                    ? "Ready. Test it if you like: it gives the AI one tiny task and uses a little of your plan."
                    : "Handoff can't tell whether it is signed in. Test it gives it one tiny task and uses a little of your plan.";
            } else {
                return null;
            }
        }
        return note;
    };

    const aiCard = ai => {
        const job = jobs[ai.name];
        const isWorking = job?.state === "working";
        const card = document.createElement("div");
        card.className = "ai-card";
        card.classList.toggle("is-selected", ai.name === selected);
        const head = document.createElement("div");
        head.className = "ai-card-head";
        const label = document.createElement("label");
        const radio = document.createElement("input");
        radio.type = "radio";
        radio.name = "ai";
        radio.value = ai.name;
        radio.checked = ai.name === selected;
        const name = document.createElement("strong");
        name.textContent = ai.label;
        const plan = document.createElement("span");
        plan.className = "ai-card-plan";
        plan.textContent = ai.plan;
        label.append(radio, name, plan);
        const status = document.createElement("span");
        status.className = "ai-card-status";
        head.append(label, status);
        card.append(head);
        if (!("is_installed" in ai)) {  // not answered yet, or the check itself failed
            status.textContent = ai.is_checking ? "Checking…" : ai.problem || "Not checked yet";
            if (!ai.is_checking && ai.problem_detail) {
                const note = document.createElement("p");
                note.className = "ai-card-note is-bad";
                note.textContent = ai.problem_detail;
                card.append(note);
            }
            return card;
        }
        const step = aiNextStep(ai);
        status.textContent = isWorking ? "Working…" : ai.is_ready ? "Ready" : step.status;
        status.classList.toggle("is-good", !isWorking && Boolean(ai.is_ready));
        status.classList.toggle("is-bad", !isWorking && step.tone === "is-bad");
        if (isWorking && job.action !== "test") {
            head.append(actionButton(ai, "cancel", "Cancel", false));
        } else if (!isWorking && step.action) {
            head.append(actionButton(ai, step.action.kind, step.action.label, step.action.isPrimary && !ai.is_ready));
        } else if (!isWorking && step.guide) {
            head.append(newTabLink(step.guide, "Guide"));
        }
        const note = jobNote(ai, job);
        if (note) card.append(note);
        if (isWorking && job.url && ai.can_paste_code) {
            const code = document.createElement("div");
            code.className = "ai-card-code";
            const input = document.createElement("input");
            input.autocomplete = "off";
            input.setAttribute("aria-label", "Sign-in code");
            input.placeholder = "If the page shows a code, paste it here";
            const send = document.createElement("button");
            send.type = "button";
            send.className = "button small primary";
            send.textContent = "Send code";
            send.addEventListener("click", () => runSetupAction("code", ai.name, send, { code: input.value }));
            code.append(input, send);
            card.append(code);
        }
        return card;
    };

    const actionButton = (ai, kind, text, isPrimary) => {
        const button = document.createElement("button");
        button.type = "button";
        button.className = `button small${isPrimary ? " primary" : ""}`;
        button.textContent = text;
        button.addEventListener("click", () => runSetupAction(kind, ai.name, button));
        return button;
    };

    const renderCards = () => {
        const focused = document.activeElement;
        const isTypingCode = cards.contains(focused) && focused.tagName === "INPUT" && focused.type !== "radio";
        if (isTypingCode) return;  // never wipe a code being typed; the next refresh draws it
        cards.replaceChildren(...choices.ais.map(aiCard));
        updateStart();
    };

    const renderChoices = () => {
        renderGit(choices.git || { is_found: true });
        if (!selected || !choices.ais.some(ai => ai.name === selected)) {
            selected = choices.ais.find(ai => ai.is_ready)?.name || "";
        }
        if (!hasFilledParent && choices.default_parent && !form.elements.parent.value) {
            form.elements.parent.value = choices.default_parent;  // Browse is optional (E5)
            hasFilledParent = true;
        }
        renderCards();
        listUnfinished(choices.starts || []);
    };

    // Polls while an AI is still being checked or a setup job runs, then stops.
    const keepReadyFresh = () => {
        clearTimeout(readyTimer);
        const isBusy = choices.is_checking || Object.values(jobs).some(job => job.state === "working");
        if (isBusy) readyTimer = setTimeout(pollReady, READY_POLL_MILLISECONDS);
    };

    const pollReady = async () => {
        try {
            const previous = jobs;
            jobs = (await projectsApi("/api/state")).setup_jobs || {};
            const hasFinished = Object.entries(jobs).some(([name, job]) =>
                job.state !== "working" && previous[name]?.state === "working");
            choices = await projectsApi(hasFinished ? "/api/projects/new/refresh" : "/api/projects/new",
                hasFinished ? {} : undefined);
            renderChoices();
        } catch (error) {
            sayIn(hint, error.message, true);
        }
        keepReadyFresh();
    };

    const runSetupAction = async (kind, name, button, extra = {}) => {
        button.disabled = true;
        try {
            await projectsApi(`/api/setup/${kind}`, { name, ...extra });
        } catch (error) {
            sayIn(hint, error.message, true);
        }
        await pollReady();
    };

    const loadChoices = async (isForced = false) => {
        try {
            choices = await projectsApi(isForced ? "/api/projects/new/refresh" : "/api/projects/new",
                isForced ? {} : undefined);
            jobs = (await projectsApi("/api/state")).setup_jobs || {};
            renderChoices();
            if ((choices.starts || []).length) show();
        } catch (error) {
            sayIn(hint, error.message, true);
        }
        keepReadyFresh();
    };

    cards.addEventListener("change", event => {
        if (event.target.name !== "ai") return;
        selected = event.target.value;
        renderCards();
    });
    refreshButton.addEventListener("click", async () => {
        refreshButton.disabled = true;
        await loadChoices(true);  // looks for Git and every AI again; nothing typed is cleared
        refreshButton.disabled = false;
    });

    // ---------------------------------------------------------------- one start
    const show = () => {
        section.hidden = false;
        page.dispatchEvent(new CustomEvent("path-shown", { detail: "new" }));
    };

    const tickClock = () => {
        if (!current?.is_running) return;
        const elapsed = current.now - current.stage_started_at + (Date.now() - current.receivedAt) / 1000;
        section.querySelector(".new-elapsed").textContent = clock(elapsed);
    };

    const render = start => {
        current = { ...start, receivedAt: Date.now() };
        form.hidden = true;
        progress.hidden = false;
        section.querySelector(".new-progress-name").textContent = start.name;
        stage.hidden = !start.is_running;
        section.querySelector(".new-stage-name").textContent = STAGE_NAMES[start.state] || "";
        clearInterval(clockTimer);
        if (start.is_running) {
            tickClock();
            clockTimer = setInterval(tickClock, 1000);
        }
        sayIn(message, start.message, start.state === "failed" || start.state === "not_written");
        summary.hidden = !start.summary;
        summary.textContent = start.summary ? `The AI says: ${start.summary}` : "";
        const isEditable = start.state === "needs_approval" || start.state === "failed";
        programs.hidden = !(isEditable && start.programs.length);
        section.querySelector(".new-program-list").replaceChildren(...start.programs.map(programItem));
        output.hidden = !start.output;
        output.textContent = start.output;
        proposal.hidden = !isEditable;
        proposal.querySelector("button[type=submit]").textContent =
            start.state === "failed" ? "Check again with these commands" : "Approve and check";
        const formKey = `${start.state}:${JSON.stringify(start.form)}`;
        if (isEditable && formKey !== filledFormFor) {  // never overwrite the person's edits
            PROPOSAL_FIELDS.forEach(name => { proposal.elements[name].value = start.form[name] || ""; });
            filledFormFor = formKey;
        }
        if (isEditable) renderSummary();
        identity.hidden = start.state !== "needs_identity";
        buttons.open.hidden = start.state !== "done";
        buttons.repair.hidden = !start.can_repair;
        buttons.again.hidden = start.state !== "not_written";
        buttons.cancel.hidden = start.state === "done" || start.state === "cancelled";
        clearTimeout(pollTimer);
        if (start.is_running) pollTimer = setTimeout(poll, NEW_POLL_MILLISECONDS);
    };

    const renderSummary = () => {
        const values = Object.fromEntries(PROPOSAL_FIELDS.map(name => [name, proposal.elements[name].value]));
        proposalSummaryBox.replaceChildren(...proposalSummary(values, current?.programs || []));
    };

    const poll = async () => {
        if (!current) return;
        try {
            render(await projectsApi("/api/projects/new/status", { id: current.id }));
        } catch (error) {
            sayIn(message, error.message, true);
        }
    };

    const act = async (action, extra = {}, button = null) => {
        if (button) button.disabled = true;
        try {
            render(await projectsApi("/api/projects/new/act", { id: current.id, action, ...extra }));
        } catch (error) {
            sayIn(message, error.message, true);
        } finally {
            if (button) button.disabled = false;
        }
    };

    function listUnfinished(starts) {
        unfinished.replaceChildren(...starts.map(start => {
            const item = document.createElement("li");
            const button = document.createElement("button");
            button.type = "button";
            button.className = "button recent-project";
            const name = document.createElement("strong");
            name.textContent = start.name;
            const note = document.createElement("span");
            note.className = "recent-path";
            note.textContent = start.message;
            button.append(name, note);
            button.addEventListener("click", () => { show(); filledFormFor = ""; render(start); });
            item.append(button);
            return item;
        }));
        unfinished.hidden = unfinishedHeading.hidden = starts.length === 0;
    }

    section.querySelector(".browse-parent").addEventListener("click", async event => {
        event.target.disabled = true;
        try {
            const chosen = await projectsApi("/api/projects/new/browse", {});
            if (chosen) form.elements.parent.value = chosen;
        } catch (error) {
            sayIn(hint, error.message, true);
        } finally {
            event.target.disabled = false;
        }
    });
    form.addEventListener("submit", async event => {
        event.preventDefault();
        startButton.disabled = true;
        sayIn(hint, "Creating the folder…");
        try {
            filledFormFor = "";
            render(await projectsApi("/api/projects/new/start", {
                idea: form.elements.idea.value, name: form.elements.name.value,
                parent: form.elements.parent.value, ai: selected,
                should_use_ai: form.elements.should_use_ai.checked,
            }));
            sayIn(hint, "");
        } catch (error) {
            sayIn(hint, error.message, true);
        } finally {
            updateStart();
        }
    });
    proposal.addEventListener("input", renderSummary);
    proposal.addEventListener("submit", event => {
        event.preventDefault();
        const values = Object.fromEntries(PROPOSAL_FIELDS.map(name => [name, proposal.elements[name].value]));
        act("approve", values, proposal.querySelector("button[type=submit]"));
    });
    identity.addEventListener("submit", event => {
        event.preventDefault();
        act("identity", { name: identity.elements.name.value, email: identity.elements.email.value },
            identity.querySelector("button[type=submit]"));
    });
    buttons.recheck.addEventListener("click", () => act("recheck", {}, buttons.recheck));
    buttons.repair.addEventListener("click", () => act("repair", {}, buttons.repair));
    buttons.again.addEventListener("click", () => act("generate", {}, buttons.again));
    buttons.cancel.addEventListener("click", async () => {
        await act("cancel", {}, buttons.cancel);
        if (current?.state === "cancelled") {
            form.hidden = false;
            progress.hidden = true;
            clearInterval(clockTimer);
            sayIn(hint, current.message);
            loadChoices();
        }
    });
    buttons.open.addEventListener("click", async () => {
        buttons.open.disabled = true;
        try {
            const opened = await projectsApi("/api/projects/open", { path: current.folder });
            sayIn(message, `Opening ${opened.name}…`);
            page.dispatchEvent(new CustomEvent("project-opening", { detail: opened }));
        } catch (error) {
            sayIn(message, error.message, true);
            buttons.open.disabled = false;
        }
    });

    loadChoices();
    return { show };
}
