# Handoff new-user audit: creating projects with AI subscriptions

Audit date: 2026-12-21 · Branch: `feat/HO-1-start-new-project` · Inspected live at `http://127.0.0.1:8790/open.html` (`/api/projects`, `/api/projects/new`, `/api/state`, `/api/setup`) and in source.

**Persona:** A brand-new user who already pays for AI subscriptions (Claude, ChatGPT, Google) and wants to create new projects in Handoff from scratch.

---

## Verdict

The underlying safety and verification design for "Start something new" is solid (nothing the AI proposes runs without approval, checks are proven on a clean copy, settings stay outside the repo), **but a brand-new user with AI subscriptions currently hits a setup Catch-22 and several onboarding dead-ends on `open.html`.** If their AI CLIs aren't already installed and signed in outside Handoff, they cannot get started from `open.html` at all.

---

## 1. Blockers & Dead-Ends

1. **Setup Catch-22 on first launch**
   * When no AI CLI is ready yet, `tools/factory/app_ui/web/new-project.js:153` displays: *"None of your AI tools can run yet. Set one up first."*
   * There is **no way to install or sign in to an AI from `open.html`**. The **Set up** tab only exists in `tools/factory/app_ui/web/index.html:257-297`, which is unreachable until a project is already open (`tools/factory/app_ui/server.py:225-227` serves `open.html` with `NoProject`, which does not expose `/api/setup/*`).
   * `ai_choices()` in `tools/factory/new_project.py:507` returns `help_url` for each AI, but `new-project.js:141-148` never renders it.

2. **Disabled AI options hide *why* they are unavailable**
   * In `tools/factory/app_ui/web/new-project.js:146-160`, unavailable AIs are rendered as `<option disabled>`, and `aiNote` only updates on the `<select>` `change` event.
   * Because users cannot select disabled `<option>` elements, they never see `problem_detail` (e.g., *"Local model needs Ollama"* or *"Claude Code isn't signed in"*) or any next step to resolve it.

3. **Newly created projects open with every AI turned OFF**
   * After creating a project with an AI (e.g., Claude Code) and clicking **Open the project**, `tools/factory/project_setup.py:116` saves `DEFAULT_LANES` where every lane has `enabled: false`.
   * On opening the new project, `tools/factory/app_ui/web/setup.js:28-31` immediately redirects the user to the **Set up** tab to turn on the AI they just used.

4. **Opening a project stalls in a plain browser tab**
   * Clicking **Open** or **Open the project** calls `POST /api/projects/open`, which exits the server with `RESTART_EXIT_CODE = 75` (`tools/factory/app_ui/server.py:325-327`).
   * `new-project.js:218` and `projects.js:102` dispatch a `project-opening` CustomEvent, but nothing listens for it. Outside the Tauri shell that restarts on exit code 75, the page stays stuck on `"Opening <name>…"` after the server exits.

---

## 2. AI Subscriptions Experience

1. **No subscription/plan labels on `open.html`**
   * `CATALOG` in `tools/factory/setup.py:89-126` includes plain-language `plan` labels (`"Uses your Claude plan"`, `"Uses your ChatGPT plan"`, `"Uses your Google account"`), but `ai_choices()` in `tools/factory/new_project.py:501-510` drops `plan`.
   * A ChatGPT subscriber seeing `"Codex"` in the dropdown isn't told that it uses their ChatGPT subscription (and not an API key).

2. **10–16 second stall while detecting AIs**
   * On the live server, `GET /api/projects/new` took ~16 seconds (and `GET /api/setup` timed out at 5 seconds) because `tool_view()` shells out to `claude auth status`, `codex login status`, `agy models`, and `ollama list` synchronously on every page load.
   * While loading, the **AI that writes it** `<select>` is empty (`"Looking for your AI tools…"`), yet the **Start** button remains enabled—submitting quickly fails with `"Choose one of your AI tools."`

3. **Gemini CLI sign-in is not detected**
   * `CATALOG["gemini"]` in `tools/factory/setup.py:115-120` has no `status` or `sign_in` command. Once installed, Gemini CLI appears available even when signed out, failing only after project generation begins.

4. **Google Antigravity (`agy`) permissions are hardcoded to Python tools**
   * `tools/factory/default_lanes.py:45-47` restricts headless `agy` to `python`, `python3`, `uv`, `pytest`, `ruff`, and read-only utilities. If a new user chooses Google Antigravity to scaffold a JS/TS, Rust, Go, or Godot project, it cannot run `npm`/`node`/`cargo` to check its own output.

---

## 3. First-Impression & Creation Flow Friction

1. **"Start something new" is buried under Git / `factory.yaml` jargon**
   * `tools/factory/app_ui/web/open.html:13-15` opens with **`Open a project`** and *"Handoff works in a Git project with a `factory.yaml` that says how to check its work."*
   * **Start something new…** is a secondary button below the Open form (`open.html:46`) with the creation form hidden by default. New users who want to create a project are immediately met with prerequisites for existing repositories.

2. **No navigation back to an already-open project**
   * When a project is already open (e.g., navigating to `/open.html#new` from `index.html`'s project dialog), `open.html` provides no **Back to `<current project>`** link, and `recent` excludes `current`.

3. **Windows-only path placeholders**
   * `open.html:20` and `open.html:58` hardcode Windows example paths (`C:\Users\you\code\my-project`, `C:\Users\you\code`) on Linux and macOS as well.

4. **Silent wait during multi-minute AI generation**
   * `AI_TIMEOUT_SECONDS = 1800` (`tools/factory/new_project.py:56`), yet the progress view (`new-project.js:67-95`) only shows a static status sentence with no spinner, elapsed timer, or live activity indicator while polling every 2 seconds.

5. **"Try command" has no UI to run it after creation**
   * The approval form (`open.html:87-89`) asks the user to review and approve a `Try command` (*"starts the project so you can use it"*), which is saved into `contract.try` (`new_project.py:234`), but no UI in Handoff currently exposes a button to run it once the project opens.

---

## 4. What Already Works Well

* **Strong safety & trust model:** Nothing the AI proposes runs until explicitly approved; commands run without a shell; AI-written `factory.yaml` / `lanes.local.yaml` files are refused (`refuse_settings_files`); checks are proven on a clean Git worktree copy before settings are saved outside the repository.
* **Resilient recovery:** Unfinished starts survive restarts (`Not finished yet`), cancelling never deletes user files, and missing Git `user.name`/`user.email` is handled inline with a repo-local identity form.

---

## Recommended Next Fixes (Priority Order)

1. **Make AI setup reachable from `open.html`:** Allow installing and signing in to AIs even when `NoProject` is active, and display each AI's `plan` (*"Uses your Claude / ChatGPT / Google plan"*) and `help_url` directly instead of hiding details inside disabled `<option>`s.
2. **Promote "Start a new project" to a first-class choice:** Offer a clear two-path start (**Start a new project** vs. **Open an existing folder**) at the top of `open.html`, and add a **Back to `<current>`** link when a project is already open.
3. **Pre-enable the chosen AI on newly created projects:** Save the selected AI lane as `enabled: true` in the new project's settings so opening it drops the user straight into working instead of back into Setup.
4. **Fix perceived latency & waiting feedback:** Cache or stream AI availability checks, disable **Start** until AI choices finish loading, and add an elapsed timer / spinner during `generating`, `proving`, and `repairing`.
