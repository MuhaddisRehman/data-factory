// The "Open a project" page, shown while the engine has no project open, or from the project dialog
// to start a new one. Two equal paths: start a new project, or open a folder the person has.
"use strict";

(async () => {
    const page = document.getElementById("open-page");
    const heading = page.querySelector(".recent-heading");
    const list = page.querySelector(".recent-projects");
    const existing = page.querySelector(".open-existing");
    const fresh = page.querySelector("#new-project");
    const tabs = { new: page.querySelector(".choose-new"), existing: page.querySelector(".choose-existing") };
    const choose = which => {
        existing.hidden = which !== "existing";
        fresh.hidden = which !== "new";
        Object.entries(tabs).forEach(([name, tab]) => {
            tab.setAttribute("aria-selected", String(name === which));
            tab.classList.toggle("primary", name === which);
        });
    };
    tabs.new.addEventListener("click", () => choose("new"));
    tabs.existing.addEventListener("click", () => {
        choose("existing");
        page.querySelector("input[name=path]").focus();
    });

    let view = null;
    try {
        view = await mountProjectSwitcher(page);
    } catch (error) {
        const hint = page.querySelector(".open-hint");
        hint.textContent = `Handoff's engine didn't answer: ${error.message}`;
        hint.classList.add("bad");
    }
    heading.hidden = list.hidden;
    if (view?.current_name) {  // opened from a project: offer the way back
        const back = page.querySelector(".back-to-current");
        back.querySelector(".current-name").textContent = view.current_name;
        back.hidden = false;
    }
    mountNewProject(page, () => choose("new"));
    const handedOver = location.hash === "#new" ? "" : decodeURIComponent(location.hash.slice(1));
    if (handedOver) {
        // The project dialog sent a folder that needs setting up.
        choose("existing");
        page.querySelector("input[name=path]").value = handedOver;
        page.querySelector("form.open-project").requestSubmit();
    } else if (location.hash === "#new" || list.hidden) {
        choose("new");  // a first launch, with nothing to open yet, starts with making something
    } else {
        choose("existing");
    }
})();
