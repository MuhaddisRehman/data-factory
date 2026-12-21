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
    mountNewProject(page);
    const pathField = page.querySelector("input[name=path]");
    const handedOver = location.hash === "#new" ? "" : decodeURIComponent(location.hash.slice(1));
    if (handedOver) {
        // The project dialog sent a folder that needs setting up.
        pathField.value = handedOver;
        page.querySelector("form.open-project").requestSubmit();
    } else if (location.hash !== "#new") {
        pathField.focus();
    }
})();
