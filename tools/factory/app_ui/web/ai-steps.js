// One AI's state and its one next step, in words. Shared by the Set up page (setup.js) and the
// opening page (new-project.js), which draw it their own way. The engine decides what is true; this
// only names it.
"use strict";

const NODE_DOWNLOAD = "https://nodejs.org/en/download";

// { status, tone, action: {kind, label, isPrimary} | null, guide: url | "", needsNode }
function aiNextStep(tool) {
    const step = (status, action = null, tone = "") => ({
        status, tone, action, guide: action ? "" : tool.help_url || "", needsNode: false,
    });
    if (!tool.is_installed) {
        if (tool.can_install) return step("Not installed", { kind: "install", label: "Install", isPrimary: true });
        return { ...step("Not installed"), needsNode: Boolean(tool.needs_node) };
    }
    if (tool.signed_in === "no") return step("Not signed in", { kind: "sign-in", label: "Sign in", isPrimary: true });
    if (tool.problem) return step(tool.problem);
    const hasPassed = Boolean(tool.is_tested);
    const hasFailed = tool.test?.is_passed === false;
    const status = hasPassed ? "Ready" : hasFailed ? "Test failed"
        : tool.signed_in === "yes" ? "Signed in" : "Couldn't confirm sign-in";
    const tone = hasPassed ? "is-good" : hasFailed ? "is-bad" : "";
    return step(status, { kind: "test", label: hasPassed ? "Test again" : "Test it", isPrimary: !hasPassed }, tone);
}
