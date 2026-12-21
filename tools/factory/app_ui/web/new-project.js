// "Start something new" on the "Open a project" page (see tools/factory/new_project.py).
// The engine does every step and decides what is allowed; this page shows the state it reports
// and sends the person's choices. Nothing the AI proposed runs until the person approves it.
"use strict";

const NEW_POLL_MILLISECONDS = 2000;
const NEW_RUNNING_STATES = ["generating", "proving", "repairing"];
const PROPOSAL_FIELDS = ["checks", "setup", "try", "tests", "check_settings"];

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
    if (program.url && !program.is_found) {
        const link = document.createElement("a");
        link.href = program.url;  // the engine only passes https addresses
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        link.textContent = program.url;
        item.append(" · ", link);
    }
    return item;
}

function mountNewProject(page) {
    const section = page.querySelector("#new-project");
    if (!section) return;
    const opener = page.querySelector(".show-new-project");
    const form = section.querySelector(".new-project-form");
    const hint = section.querySelector(".new-hint");
    const aiNote = section.querySelector(".ai-note");
    const progress = section.querySelector(".new-progress");
    const message = section.querySelector(".new-message");
    const summary = section.querySelector(".new-summary");
    const programs = section.querySelector(".new-programs");
    const output = section.querySelector(".new-output");
    const proposal = section.querySelector(".new-proposal");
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
    let aiProblems = {};

    const show = () => {
        section.hidden = false;
        if (opener) opener.hidden = true;
    };

    const render = start => {
        current = start;
        form.hidden = true;
        progress.hidden = false;
        section.querySelector(".new-progress-name").textContent = start.name;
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
    };

    const loadChoices = async () => {
        sayIn(hint, "Looking for your AI tools…");
        try {
            const choices = await projectsApi("/api/projects/new");
            aiProblems = {};
            form.elements.ai.replaceChildren(...choices.ais.map(ai => {
                aiProblems[ai.name] = ai.problem ? ai.problem_detail || ai.problem : "";
                const option = document.createElement("option");
                option.value = ai.name;
                option.textContent = ai.problem ? `${ai.label} (${ai.problem.toLowerCase()})` : ai.label;
                option.disabled = Boolean(ai.problem);
                return option;
            }));
            const ready = choices.ais.find(ai => !ai.problem);
            if (ready) form.elements.ai.value = ready.name;
            form.elements.ai.dispatchEvent(new Event("change"));
            listUnfinished(choices.starts);
            sayIn(hint, ready ? "" : "None of your AI tools can run yet. Set one up first.", !ready);
            if (choices.starts.length) show();
        } catch (error) {
            sayIn(hint, error.message, true);
        }
    };

    form.elements.ai.addEventListener("change", () => { aiNote.textContent = aiProblems[form.elements.ai.value] || ""; });
    opener?.addEventListener("click", () => { show(); form.elements.idea.focus(); });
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
        const submit = form.querySelector("button[type=submit]");
        submit.disabled = true;
        sayIn(hint, "Creating the folder…");
        try {
            filledFormFor = "";
            render(await projectsApi("/api/projects/new/start", {
                idea: form.elements.idea.value, name: form.elements.name.value,
                parent: form.elements.parent.value, ai: form.elements.ai.value,
            }));
            sayIn(hint, "");
        } catch (error) {
            sayIn(hint, error.message, true);
        } finally {
            submit.disabled = false;
        }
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
            progress.hidden = true;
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
    if (location.hash === "#new") show();
}
