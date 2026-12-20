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
    if (data.error) throw new Error(data.error);
    return data.result !== undefined ? data.result : data;
}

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

// Fills `root` with the folder form and the recent projects. `root` holds a form with an input
// named "path", a .field-hint for messages and a .recent-projects list.
async function mountProjectSwitcher(root) {
    const form = root.querySelector("form.open-project");
    const hint = root.querySelector(".open-hint");
    const list = root.querySelector(".recent-projects");
    const say = (message, isBad) => {
        hint.textContent = message;
        hint.classList.toggle("bad", Boolean(isBad));
    };
    const open = async path => {
        const submit = form.querySelector("button[type=submit]");
        submit.disabled = true;
        say("Checking the folder…");
        try {
            const opened = await projectsApi("/api/projects/open", { path });
            say(`Opening ${opened.name}…`);
            root.dispatchEvent(new CustomEvent("project-opening", { detail: opened }));
        } catch (error) {
            say(error.message, true);
            submit.disabled = false;
        }
    };
    form.addEventListener("submit", event => {
        event.preventDefault();
        open(form.path.value);
    });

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
