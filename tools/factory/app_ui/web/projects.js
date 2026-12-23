// Opening a project: the "Open a project" page and the switcher in the project dialog share this.
// The engine checks the folder and says plainly what is wrong. When it accepts one, it restarts on
// it and the desktop app shows the new project by itself; this page only says what is happening.
"use strict";

const PROJECTS_TOKEN = document.querySelector('meta[name="df-token"]').content;

async function projectsApi(path, body) {
    const options = body === undefined
        ? { headers: { "X-DF-Token": PROJECTS_TOKEN } }
        : {
            method: "POST",
            headers: { "X-DF-Token": PROJECTS_TOKEN, "Content-Type": "application/json" },
            body: JSON.stringify(body),
        };
    const response = await fetch(path, options);
    const data = await response.json();
    if (data.error) {
        const error = new Error(data.error);
        error.details = data;
        throw error;
    }
    return data.result !== undefined ? data.result : data;
}

const SET_UP_PAGE = "/open.html";

function projectButton(project) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "button recent-project";
    button.disabled = !project.is_here;
    button.title = project.is_here ? project.path : `${project.path} (not found)`;
    const name = document.createElement("strong");
    name.textContent = project.name;
    const path = document.createElement("span");
    path.className = "recent-path";
    path.textContent = project.path;
    button.append(name, path);
    return button;
}

function sayIn(hint, message, isBad) {
    hint.textContent = message;
    hint.classList.toggle("bad", Boolean(isBad));
}

// The setup form, for a Git project with no settings yet. Only on the "Open a project" page.
function showSetUp(root, path, name) {
    const setUp = root.querySelector("form.set-up-project");
    if (!setUp) {
        location.href = `${SET_UP_PAGE}#${encodeURIComponent(path)}`;
        return;
    }
    if (setUp.dataset.path !== path) setUp.reset();  // another folder's answers don't carry over
    setUp.dataset.path = path;
    setUp.querySelector(".set-up-name").textContent = name || "this project";
    setUp.hidden = false;
    setUp.checks.focus();
}

function mountSetUp(root) {
    const setUp = root.querySelector("form.set-up-project");
    if (!setUp) return;
    const hint = setUp.querySelector(".set-up-hint");
    setUp.addEventListener("submit", async event => {
        event.preventDefault();
        const submit = setUp.querySelector("button[type=submit]");
        submit.disabled = true;
        sayIn(hint, "Running the setup and checks on a clean copy. A first install can take a few minutes…");
        try {
            const opened = await projectsApi("/api/projects/setup", {
                path: setUp.dataset.path,
                checks: setUp.checks.value,
                setup: setUp.setup.value,
                tests: setUp.tests.value,
                check_settings: setUp.check_settings.value,
            });
            sayIn(hint, `The checks pass. Opening ${opened.name}…`);
        } catch (error) {
            sayIn(hint, error.message, true);
            submit.disabled = false;
        }
    });
}

// Fills `root` with the folder form and the recent projects. `root` holds a form with an input
// named "path", a .field-hint for messages and a .recent-projects list; on the "Open a project"
// page it also holds the setup form.
async function mountProjectSwitcher(root) {
    const form = root.querySelector("form.open-project");
    const hint = root.querySelector(".open-hint");
    const list = root.querySelector(".recent-projects");
    const browse = root.querySelector(".browse-folder");
    const say = (message, isBad) => sayIn(hint, message, isBad);
    const open = async path => {
        const submit = form.querySelector("button[type=submit]");
        submit.disabled = true;
        say("Checking the folder…");
        try {
            const opened = await projectsApi("/api/projects/open", { path });
            say(`Opening ${opened.name}…`);
            root.dispatchEvent(new CustomEvent("project-opening", { detail: opened }));
        } catch (error) {
            const details = error.details || {};
            say(error.message, !details.needs_setup);
            submit.disabled = false;
            if (details.needs_setup) {
                const name = details.path.split(/[\\/]/).pop();
                showSetUp(root, details.path, name);
            }
        }
    };
    form.addEventListener("submit", event => {
        event.preventDefault();
        open(form.path.value);
    });
    browse?.addEventListener("click", async () => {
        browse.disabled = true;
        try {
            const chosen = await projectsApi("/api/projects/browse", {});
            if (chosen) {
                form.path.value = chosen;
                open(chosen);
            }
        } catch (error) {
            say(error.message, true);
        } finally {
            browse.disabled = false;
        }
    });
    mountSetUp(root);

    const view = await projectsApi("/api/projects");
    if (!view.can_switch) return view;
    if (view.notice) say(view.notice, true);
    list.replaceChildren(...view.recent.map(project => {
        const item = document.createElement("li");
        const button = projectButton(project);
        button.addEventListener("click", () => {
            form.path.value = project.path;
            open(project.path);
        });
        item.append(button);
        return item;
    }));
    list.hidden = view.recent.length === 0;
    return view;
}
