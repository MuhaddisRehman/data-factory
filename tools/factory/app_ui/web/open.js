// The "Open a project" page, shown while the engine has no project open.
"use strict";

(async () => {
    const page = document.getElementById("open-page");
    const heading = page.querySelector(".recent-heading");
    const list = page.querySelector(".recent-projects");
    try {
        await mountProjectSwitcher(page);
    } catch (error) {
        const hint = page.querySelector(".open-hint");
        hint.textContent = `Handoff's engine didn't answer: ${error.message}`;
        hint.classList.add("bad");
    }
    heading.hidden = list.hidden;
    page.querySelector("input[name=path]").focus();
})();
