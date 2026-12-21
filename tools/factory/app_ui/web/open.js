// The opening page: start a new project or open a folder (E5). Shown while the engine has no
// project open, and from a project's "Start something new…" link.
"use strict";

(async () => {
    const page = document.getElementById("open-page");
    const heading = page.querySelector(".recent-heading");
    const list = page.querySelector(".recent-projects");
    const sections = { new: page.querySelector("#new-project"), open: page.querySelector("#open-folder") };
    const cards = { new: page.querySelector(".show-new-project"), open: page.querySelector(".show-open-folder") };
    const reveal = name => {
        sections[name].hidden = false;
        cards[name].setAttribute("aria-expanded", "true");
    };
    let view = null;
    try {
        view = await mountProjectSwitcher(page);
    } catch (error) {
        const hint = page.querySelector(".open-hint");
        hint.textContent = `Handoff's engine didn't answer: ${error.message}`;
        hint.classList.add("bad");
        reveal("open");
    }
    heading.hidden = list.hidden;
    if (view?.current) {  // reached from an open project: offer the way back
        page.querySelector(".back-link").hidden = false;
        page.querySelector(".back-name").textContent = view.current_name;
    }
    mountNewProject(page);
    page.addEventListener("path-shown", event => reveal(event.detail));
    cards.new.addEventListener("click", () => {
        reveal("new");
        page.querySelector("textarea[name=idea]").focus();
    });
    cards.open.addEventListener("click", () => {
        reveal("open");
        page.querySelector("input[name=path]").focus();
    });

    const hasRecent = Boolean(view?.recent?.length);
    cards.new.classList.toggle("is-leading", !hasRecent);  // someone new starts with something new
    const pathField = page.querySelector("input[name=path]");
    const handedOver = location.hash === "#new" ? "" : decodeURIComponent(location.hash.slice(1));
    if (handedOver) {
        // The project dialog sent a folder that needs setting up.
        reveal("open");
        pathField.value = handedOver;
        page.querySelector("form.open-project").requestSubmit();
    } else if (location.hash === "#new" || !hasRecent) {
        reveal("new");
    }
})();
