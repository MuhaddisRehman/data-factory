// "Start a new project" on the opening page (see tools/factory/new_project.py and setup.py).
// The engine does every step and decides what is allowed; this page shows the state it reports
// and sends the person's choices. Nothing the AI proposed runs until the person approves it.
"use strict";

const NEW_POLL_MILLISECONDS = 2000;
const AI_POLL_MILLISECONDS = 1000;
const SETUP_POLL_MILLISECONDS = 1500;
const PROPOSAL_FIELDS = ["checks", "setup", "try", "tests", "check_settings"];
const NODE_URL = "https://nodejs.org/en/download";
// Where each state sits on the four steps the page shows.
const STAGE_OF = {
    generating: 0, not_written: 0, needs_approval: 1, needs_identity: 2, failed: 2,
    proving: 2, repairing: 2, done: 3, cancelled: 0,
};
const STAGE_WORDS = { generating: "writing", proving: "checking", repairing: "fixing" };

function element(tag, className, text) {
    const made = document.createElement(tag);
    if (className) made.className = className;
    if (text !== undefined) made.textContent = text;
    return made;
}

function externalLink(url, text) {
    const link = element("a", "", text);
    link.href = url;  // the engine only passes https addresses
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    return link;
}

function programItem(program) {
    const item = element("li");
    item.append(element("strong", "", program.name));
    const status = element("span");
    if (!program.program) {
        status.textContent = " — Handoff can't look for this one; check it is installed";
    } else {
        status.className = program.is_found ? "found" : "missing";
        status.textContent = program.is_found ? " — found" : ` — not found (${program.program})`;
    }
    item.append(status);
    if (program.needed_for === "try") item.append(" · needed to try it");
    if (program.url && !program.is_found) item.append(" · ", externalLink(program.url, "Get it"));
    return item;
}

function firstLine(text) {
    return (text || "").split("\n").map(line => line.trim()).filter(Boolean);
}

// The approval in plain words: what will run, and what it needs. The exact commands stay below it.
function approvalSummary(start) {
    const box = document.createDocumentFragment();
    const say = (words, commands) => {
        if (!commands.length) return;
        const line = element("p", "", words + " ");
        commands.forEach((command, index) => {
            if (index) line.append(", then ");
            line.append(element("code", "", command));
        });
        box.append(line);
    };
    say("To check it, Handoff will run", firstLine(start.form.checks));
    say("A fresh copy is set up first with", firstLine(start.form.setup));
    say("Try it starts it with", firstLine(start.form.try));
    const missing = start.programs.filter(program => program.program && !program.is_found);
    const names = list => list.map(program => program.name).join(", ");
    const found = start.programs.filter(program => program.program && program.is_found);
    const unknown = start.programs.filter(program => !program.program);  // an app with no command
    if (missing.length) {
        box.append(element("p", "bad", `Install ${names(missing)} first (links above), then press Check again.`));
    }
    if (found.length) box.append(element("p", "", `It needs ${names(found)}, which Handoff found.`));
    if (unknown.length) {
        box.append(element("p", "", `It also needs ${names(unknown)}. Handoff can't look for that, so check it is installed.`));
    }
    return box;
}

function mountNewProject(page, showSection) {
    const section = page.querySelector("#new-project");
    if (!section) return;
    const $s = selector => section.querySelector(selector);
    const form = $s(".new-project-form");
    const hint = $s(".new-hint");
    const cards = $s(".ai-cards");
    const gitRow = $s(".git-row");
    const getReady = $s(".get-ready");
    const progress = $s(".new-progress");
    const message = $s(".new-message");
    const elapsed = $s(".new-elapsed");
    const summary = $s(".new-summary");
    const programs = $s(".new-programs");
    const output = $s(".new-output");
    const proposal = $s(".new-proposal");
    const identity = $s(".new-identity");
    const unfinishedHeading = $s(".new-unfinished-heading");
    const unfinished = $s(".new-unfinished");
    const submit = form.querySelector("button[type=submit]");
    const buttons = {
        open: $s(".new-open"), repair: $s(".new-repair"), again: $s(".new-again"),
        cancel: $s(".new-cancel"), recheck: $s(".new-recheck"), refresh: $s(".refresh-ais"),
    };
    let current = null;  // the start on screen
    let filledFormFor = "";  // the state and form last copied into the proposal fields
    let pollTimer = null;
    let aiTimer = null;
    let setupTimer = null;
    let clockOffset = 0;  // engine clock minus this page's clock, in milliseconds
    let choices = { ais: [], git: { is_found: true } };
    let jobs = {};  // AI -> install, sign-in or test at work (from the engine's state)
    let chosenAi = "";
    let hasPickedAi = false;  // the person chose; until then the first ready AI in the list is used

    // ------------------------------------------------------------------ getting ready
    const canStart = () => {
        const ai = choices.ais.find(each => each.name === chosenAi);
        return Boolean(choices.git.is_found && ai?.is_ready && !ai.is_checking);
    };

    const setupAction = async (action, body, button) => {
        if (button) button.disabled = true;
        try {
            await projectsApi(`/api/setup/${action}`, body);
            watchSetup();
        } catch (error) {
            sayIn(hint, error.message, true);
            if (button) button.disabled = false;
        }
    };

    const nextStep = ai => {
        const job = jobs[ai.name];
        const actions = element("span", "ai-actions");
        const button = (label, action, isPrimary = true) => {
            const made = element("button", `button small${isPrimary ? " primary" : ""}`, label);
            made.type = "button";
            made.addEventListener("click", () => setupAction(action, { name: ai.name }, made));
            actions.append(made);
        };
        const guide = text => ai.help_url && actions.append(externalLink(ai.help_url, text || "Install guide"));
        let status = "";
        let note = "";
        if (ai.is_checking) {
            status = "Checking…";
        } else if (job?.state === "working") {
            status = "Working…";
            note = job.message;
            if (job.action !== "test") button("Cancel", "cancel", false);
        } else if (!ai.is_installed) {
            status = "Not installed";
            if (ai.can_install) button("Install", "install");
            else if (ai.needs_node) {
                note = "Installing it needs Node.js first.";
                actions.append(externalLink(NODE_URL, "Get Node.js"), " ");
            }
            guide();
        } else if (ai.signed_in === "no") {
            status = "Signed out";
            if (ai.can_sign_in) button("Sign in", "sign-in");
            else guide("How to sign in");
        } else if (ai.problem) {
            status = ai.problem;
            note = ai.problem_detail;
            guide("Help");
        } else if (ai.is_ready) {
            status = "Ready";
        } else {
            status = "Can't confirm sign-in";
            note = "Test it gives it one tiny task, using a little of your plan.";
            button("Test it", "test");
        }
        if (job && job.state !== "working") note = job.message;
        return { status, note, actions, job };
    };

    const aiCard = ai => {
        const step = nextStep(ai);
        const card = element("label", `ai-card${ai.is_ready ? " is-ready" : ""}${chosenAi === ai.name ? " is-chosen" : ""}`);
        const radio = element("input");
        radio.type = "radio";
        radio.name = "ai";
        radio.value = ai.name;
        radio.disabled = !ai.is_ready;
        radio.checked = chosenAi === ai.name;
        radio.addEventListener("change", () => { chosenAi = ai.name; hasPickedAi = true; renderAis(); });
        const who = element("span", "ai-who");
        who.append(element("strong", "", ai.label), element("span", "field-note", ai.plan));
        const status = element("span", `ai-status${ai.is_ready ? " good" : ""}`, step.status);
        const row = element("span", "ai-row");
        row.append(radio, who, status, step.actions);
        card.append(row);
        if (step.note) card.append(element("span", "ai-note field-note", step.note));
        if (step.job?.state === "working" && step.job.url) {
            const link = externalLink(step.job.url, "Open the sign-in page");
            card.append(link);
            if (ai.can_paste_code) {
                const codeForm = element("span", "ai-code");
                const input = element("input");
                input.placeholder = "If the page shows a code, paste it here";
                input.setAttribute("aria-label", "Sign-in code");
                const send = element("button", "button small primary", "Send code");
                send.type = "button";
                send.addEventListener("click", () => setupAction("code", { name: ai.name, code: input.value }, send));
                codeForm.append(input, send);
                card.append(codeForm);
            }
        }
        return card;
    };

    const renderAis = () => {
        const isFocusedInCards = cards.contains(document.activeElement) && document.activeElement.tagName === "INPUT"
            && document.activeElement.type !== "radio";
        if (!isFocusedInCards) cards.replaceChildren(...choices.ais.map(aiCard));  // never under someone typing a code
        gitRow.replaceChildren();
        if (choices.git.is_found) {
            gitRow.append(element("span", "good", "Git ✓ found"));
        } else {
            gitRow.append(element("span", "bad", "Git isn't installed. "), externalLink(choices.git.url, "Get Git"),
                ` — install it, then press Check again. ${choices.git.hint || ""}`);
        }
        const ai = choices.ais.find(each => each.name === chosenAi);
        form.querySelector(".chosen-ai").textContent = ai ? ai.label : "this AI";
        submit.disabled = !canStart();
        if (!choices.ais.some(each => each.is_ready) && !choices.is_checking) {
            sayIn(hint, "None of your AIs is ready yet. Install and sign in to the one you pay for above.", false);
        } else if (hint.textContent.startsWith("None of your AIs")) {
            sayIn(hint, "");
        }
    };

    const applyChoices = fetched => {
        choices = fetched;
        const ready = choices.ais.filter(ai => ai.is_ready);
        if (!hasPickedAi || !ready.some(ai => ai.name === chosenAi)) chosenAi = ready.length ? ready[0].name : "";
        if (!form.elements.parent.value && choices.default_parent) form.elements.parent.value = choices.default_parent;
        renderAis();
        clearTimeout(aiTimer);
        if (choices.is_checking) aiTimer = setTimeout(loadChoices, AI_POLL_MILLISECONDS);
    };

    const loadChoices = async (isForced = false) => {
        try {
            const fetched = isForced
                ? await projectsApi("/api/projects/new/refresh", {})
                : await projectsApi("/api/projects/new");
            applyChoices(fetched);
            listUnfinished(fetched.starts);
            if (fetched.starts.length && !current) showSection();
        } catch (error) {
            sayIn(hint, error.message, true);
        }
    };

    // While an install, sign-in or test works, follow it; when it ends, look at the AIs again.
    const watchSetup = async (isFirstLook = false) => {
        clearTimeout(setupTimer);
        try {
            const state = await projectsApi("/api/state");
            jobs = state.setup_jobs || {};
        } catch (error) {
            sayIn(hint, error.message, true);
            return;
        }
        renderAis();
        if (Object.values(jobs).some(job => job.state === "working")) {
            setupTimer = setTimeout(watchSetup, SETUP_POLL_MILLISECONDS);
        } else if (!isFirstLook) {
            loadChoices(true);
        }
    };

    // ------------------------------------------------------------------ a start in progress
    const tickElapsed = () => {
        if (!current || !current.is_running || !current.stage_started_at) {
            elapsed.hidden = true;
            return;
        }
        const seconds = Math.max(0, Math.round((Date.now() + clockOffset) / 1000 - current.stage_started_at));
        const minutes = Math.floor(seconds / 60);
        const words = STAGE_WORDS[current.state] || "working";
        elapsed.textContent = `Still ${words}: ${minutes ? `${minutes} min ` : ""}${seconds % 60} s so far. `
            + "You can leave this open. Cancel stops it and keeps your files.";
        elapsed.hidden = false;
    };
    setInterval(tickElapsed, 1000);

    const render = start => {
        current = start;
        clockOffset = start.now ? start.now * 1000 - Date.now() : 0;
        form.hidden = true;
        getReady.hidden = true;
        progress.hidden = false;
        $s(".new-progress-name").textContent = start.name;
        const stage = STAGE_OF[start.state] ?? 0;
        section.querySelectorAll(".new-stages li").forEach((item, index) => {
            item.classList.toggle("is-done", index < stage || start.state === "done");
            item.classList.toggle("is-current", index === stage && start.state !== "done");
        });
        sayIn(message, start.message, start.state === "failed" || start.state === "not_written");
        tickElapsed();
        summary.hidden = !start.summary;
        summary.textContent = start.summary ? `The AI says: ${start.summary}` : "";
        const isEditable = start.state === "needs_approval" || start.state === "failed";
        programs.hidden = !(isEditable && start.programs.length);
        $s(".new-program-list").replaceChildren(...start.programs.map(programItem));
        output.hidden = !start.output;
        output.textContent = start.output;
        proposal.hidden = !isEditable;
        proposal.querySelector(".not-run-yet").hidden = start.state === "failed";  // by then they have run
        proposal.querySelector("button[type=submit]").textContent =
            start.state === "failed" ? "Check again with these commands" : "Approve and check";
        const formKey = `${start.state}:${JSON.stringify(start.form)}`;
        if (isEditable && formKey !== filledFormFor) {  // never overwrite the person's edits
            PROPOSAL_FIELDS.forEach(name => { proposal.elements[name].value = start.form[name] || ""; });
            filledFormFor = formKey;
        }
        if (isEditable) {
            const shown = { ...start, form: Object.fromEntries(PROPOSAL_FIELDS.map(n => [n, proposal.elements[n].value])) };
            $s(".approval-summary").replaceChildren(approvalSummary(shown));
        }
        identity.hidden = start.state !== "needs_identity";
        buttons.open.hidden = start.state !== "done";
        buttons.repair.hidden = !start.can_repair;
        buttons.again.hidden = start.state !== "not_written";
        buttons.cancel.hidden = start.state === "done" || start.state === "cancelled";
        clearTimeout(pollTimer);
        if (start.is_running) pollTimer = setTimeout(poll, NEW_POLL_MILLISECONDS);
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

    const listUnfinished = starts => {
        unfinished.replaceChildren(...starts.map(start => {
            const item = element("li");
            const button = element("button", "button recent-project");
            button.type = "button";
            button.append(element("strong", "", start.name), element("span", "recent-path", start.message));
            button.addEventListener("click", () => { showSection(); filledFormFor = ""; render(start); });
            item.append(button);
            return item;
        }));
        unfinished.hidden = unfinishedHeading.hidden = starts.length === 0;
    };

    // ------------------------------------------------------------------ the buttons
    buttons.refresh.addEventListener("click", () => loadChoices(true));
    $s(".browse-parent").addEventListener("click", async event => {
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
        if (!canStart()) return;
        submit.disabled = true;
        sayIn(hint, "Creating the folder…");
        try {
            filledFormFor = "";
            render(await projectsApi("/api/projects/new/start", {
                idea: form.elements.idea.value, name: form.elements.name.value,
                parent: form.elements.parent.value, ai: chosenAi,
                should_use_ai: form.elements.should_use_ai.checked,
            }));
            sayIn(hint, "");
        } catch (error) {
            sayIn(hint, error.message, true);
        } finally {
            submit.disabled = !canStart();
        }
    });
    proposal.addEventListener("input", () => {
        if (!current) return;
        const edited = { ...current, form: Object.fromEntries(PROPOSAL_FIELDS.map(n => [n, proposal.elements[n].value])) };
        $s(".approval-summary").replaceChildren(approvalSummary(edited));
    });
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
            getReady.hidden = false;
            progress.hidden = true;
            sayIn(hint, current.message);
            current = null;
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
    watchSetup(true);  // an install or sign-in may already be at work, from before a reload
}
