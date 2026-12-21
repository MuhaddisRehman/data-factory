// Try it: runs the project's approved Try command in the project folder (tools/factory/try_it.py).
// Loaded before app.js and uses its helpers ($, api, showError) at run time.
"use strict";

const TRY_ACTIVE = ["setting_up", "running"];

function updateTry(data) {
    const trial = data.try || {};
    const button = $("#try-it");
    button.hidden = !trial.can_try;
    button.textContent = TRY_ACTIVE.includes(trial.state) ? "Trying…" : "Try it";
    if (!trial.can_try) return;
    const isActive = TRY_ACTIVE.includes(trial.state);
    $("#try-command").textContent = trial.command;
    sayIn($("#try-message"), trial.message || "Run it to see your project working.",
        trial.state === "failed");
    const output = $("#try-output");
    const isAtBottom = output.scrollTop + output.clientHeight >= output.scrollHeight - 8;
    output.hidden = !trial.output;
    if (output.textContent !== trial.output) {
        output.textContent = trial.output;
        if (isAtBottom) output.scrollTop = output.scrollHeight;  // follow it unless they scrolled up
    }
    $("#try-run").hidden = isActive;
    $("#try-run").textContent = trial.state === "idle" ? "Run it" : "Run it again";
    $("#try-stop").hidden = !isActive;
}

function bindTry() {
    $("#try-it").addEventListener("click", () => {
        const dialog = $("#try-dialog");
        if (!dialog.open) dialog.showModal();
        if (app.data?.try?.state === "idle") runTry("start");  // the first press runs it
    });
    $("#try-run").addEventListener("click", () => runTry("start"));
    $("#try-stop").addEventListener("click", () => runTry("stop"));
}

function runTry(action) {
    const button = action === "start" ? $("#try-run") : $("#try-stop");
    button.disabled = true;
    return api(`/api/try/${action}`, {}).then(refresh).catch(showError)
        .finally(() => { button.disabled = false; });
}
