// Workshop visual preview: the real scene, driven by a scripted story instead of /api/state.
// Three agents open the shop, pick up sticky notes, fail and pass gates, hit a usage limit, nap,
// hand unfinished work over, ring the "needs you" bell, and close up. Then it loops.
"use strict";

const STAGE_WIDTH = 1600;
const STAGE_HEIGHT = 1000;
const STAGE_MARGIN = 0.98;
const AGENT_FOOT_X = 65;
const AGENT_FOOT_Y = 154;
const WALK_Y = 360;
const SEAT_Y = 470;
const BOARD_STAND_Y = 402;
const DESK_TOP = 372;
const DESK_HALF_WIDTH = 120;
const DESK_CENTRES = [620, 900, 1180];
const AISLE_X = 1336;
const WALK_PX_PER_SECOND = 250;
const BUBBLE_MS = 2600;
const FEED_KEPT = 7;
const NAP_SECONDS = 12;
const LOOP_PAUSE_MS = 3500;
const MAX_ATTEMPTS = 2;
const NOTE_WIDTH = 124;
const HAND_SCALE = 0.55;
const GATES = ["lint", "format", "test", "smoke"];
const BOARD_SLOTS = [
    { x: 62, y: 74 }, { x: 204, y: 74 }, { x: 346, y: 74 },
    { x: 62, y: 214 }, { x: 204, y: 214 }, { x: 346, y: 214 },
];
const OUTBOX = {
    review: { stand: { x: AISLE_X, y: 392 }, target: { x: 1486, y: 320 }, slot: "slot-review" },
    built: { stand: { x: AISLE_X, y: 548 }, target: { x: 1486, y: 476 }, slot: "slot-built" },
    needs: { stand: { x: AISLE_X, y: 704 }, target: { x: 1486, y: 632 }, slot: "slot-needs" },
};
const NAP_SPOT = { x: 215, y: 655 };
const LANES = ["claude", "codex", "gemini"];
const IS_REDUCED_MOTION = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

const $ = selector => document.querySelector(selector);
const room = $("#room");
const layer = $("#layer");
const sleep = milliseconds => new Promise(resolve => setTimeout(resolve, milliseconds));

// ------------------------------------------------------------------ stage fit
function fitStage() {
    const scale = Math.min(window.innerWidth / STAGE_WIDTH, window.innerHeight / STAGE_HEIGHT) * STAGE_MARGIN;
    const left = (window.innerWidth - STAGE_WIDTH * scale) / 2;
    const top = (window.innerHeight - STAGE_HEIGHT * scale) / 2;
    $("#stage").style.transform = `translate(${left}px, ${top}px) scale(${scale})`;
}

// ------------------------------------------------------------------ helpers
function element(tag, className, html = "") {
    const node = document.createElement(tag);
    if (className) node.className = className;
    node.innerHTML = html;
    return node;
}

function clockText(totalSeconds) {
    const seconds = Math.max(0, Math.round(totalSeconds));
    return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
}

function nowText() {
    return new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

function translateOf(node) {
    const matrix = new DOMMatrixReadOnly(getComputedStyle(node).transform);
    return { x: matrix.m41, y: matrix.m42 };
}

// ------------------------------------------------------------------ storybook
function addFeed(lane, html, tone = "") {
    const item = element("li", tone ? `tone-${tone}` : "");
    const avatar = lane ? avatarSvg(lane) : `<span style="font-size:30px">🏠</span>`;
    item.innerHTML = `<span class="avatar">${avatar}</span><span class="feed-text">${html}<span class="feed-time">${nowText()}</span></span>`;
    const feed = $("#feed");
    feed.prepend(item);
    while (feed.children.length > FEED_KEPT) feed.lastElementChild.remove();
}

// ------------------------------------------------------------------ particles
function burst(x, y, kinds = ["heart", "sparkle", "star"], count = 9) {
    if (IS_REDUCED_MOTION) return;
    for (let index = 0; index < count; index += 1) {
        const isConfetti = index % 3 === 2;
        const node = isConfetti
            ? element("span", "confetti")
            : element("span", "particle", PARTICLES[kinds[index % kinds.length]]);
        if (isConfetti) node.style.background = CONFETTI_COLOURS[index % CONFETTI_COLOURS.length];
        layer.append(node);
        const angle = -Math.PI / 2 + (Math.random() - 0.5) * 2.2;
        const distance = 70 + Math.random() * 70;
        const endX = x + Math.cos(angle) * distance;
        const endY = y + Math.sin(angle) * distance;
        const spin = (Math.random() - 0.5) * 540;
        node.animate(
            [
                { transform: `translate(${x}px, ${y}px) scale(0.3) rotate(0deg)`, opacity: 1 },
                { transform: `translate(${endX}px, ${endY}px) scale(1) rotate(${spin / 2}deg)`, opacity: 1, offset: 0.6 },
                { transform: `translate(${endX}px, ${endY + 40}px) scale(0.8) rotate(${spin}deg)`, opacity: 0 },
            ],
            { duration: 1300 + Math.random() * 500, easing: "cubic-bezier(.2,.7,.4,1)" }
        ).finished.then(() => node.remove());
    }
}

// ------------------------------------------------------------------ sticky notes
const board = { notes: new Map() };

function makeNote(ticket) {
    const node = element("div", `note kind-${ticket.kind}`);
    const pinColour = ticket.lane ? laneLook(ticket.lane).body : "";
    node.innerHTML = `
        <span class="note-pin" ${pinColour ? `style="--pin:${pinColour}"` : ""}></span>
        <span class="lock">🔒</span>
        <div class="note-key">${ticket.key}</div>
        <div class="note-title">${ticket.summary}</div>
        <div class="blocked-why">${ticket.blockedBy ? `waits for ${ticket.blockedBy}` : ""}</div>
        <div class="ribbon"></div>
        <div class="note-meta"><span class="kind-chip">${ticket.kind === "tests" ? "tests" : "code"}${ticket.lane ? ` · ${ticket.lane}` : ""}</span>
        <span class="difficulty">${"●".repeat({ easy: 1, medium: 2, hard: 3 }[ticket.difficulty])}</span></div>`;
    node.classList.toggle("blocked", Boolean(ticket.blockedBy));
    const note = { ...ticket, node, slot: -1, tilt: (Math.random() - 0.5) * 6 };
    board.notes.set(ticket.key, note);
    layer.append(node);
    return note;
}

function freeSlot() {
    const taken = new Set([...board.notes.values()].map(note => note.slot));
    return BOARD_SLOTS.findIndex((_, index) => !taken.has(index));
}

function pinToBoard(note, slot = freeSlot()) {
    note.slot = slot;
    const { x, y } = BOARD_SLOTS[slot];
    note.node.style.transform = `translate(${x}px, ${y}px) rotate(${note.tilt}deg)`;
    note.node.style.zIndex = 50;
    updateBoardCount();
}

function updateBoardCount() {
    $("#board-count").textContent = [...board.notes.values()].filter(note => note.slot >= 0).length;
}

function unblock(key) {
    const note = board.notes.get(key);
    if (!note) return;
    note.node.classList.remove("blocked");
    note.node.animate([{ transform: note.node.style.transform + " scale(1.08)" }, { transform: note.node.style.transform }], { duration: 400 });
}

function flyNote(note, toX, toY, rotate, scale, milliseconds = 450) {
    const from = note.node.style.transform || getComputedStyle(note.node).transform;
    const to = `translate(${toX}px, ${toY}px) rotate(${rotate}deg) scale(${scale})`;
    note.node.style.transform = to;
    if (IS_REDUCED_MOTION) return Promise.resolve();
    return note.node.animate([{ transform: from }, { transform: to }], { duration: milliseconds, easing: "cubic-bezier(.3,1.2,.5,1)" }).finished;
}

function addMini(slotId, key, kind) {
    const mini = element("span", `mini kind-${kind}`, key);
    mini.dataset.key = key;
    $(`#${slotId}`).append(mini);
}

// ------------------------------------------------------------------ agents
class Agent {
    constructor(lane, index) {
        this.lane = lane;
        this.home = { x: DESK_CENTRES[index], y: SEAT_Y };
        this.carried = null;
        this.screen = { mode: "closed" };
        this.timerStart = 0;

        this.node = element("div", "agent", agentSvg(lane) + `<div class="zzz"><span>z</span><span>z</span><span>Z</span></div>`);
        this.node.style.cssText = `${lookStyle(lane)};--blink:${(3.8 + index * 0.9).toFixed(1)}s`;
        this.node.setAttribute("role", "img");
        this.node.addEventListener("click", () => this.say(this.describe()));
        layer.append(this.node);

        this.desk = element("div", "desk", deskSvg() + `<div class="code-sparks"><span>{ }</span><span>&lt;/&gt;</span><span>;</span></div><div class="screen"></div><div class="name-tag">${lane}</div>`);
        this.desk.style.cssText = `${lookStyle(lane)};transform:translate(${this.home.x - DESK_HALF_WIDTH}px, ${DESK_TOP}px)`;
        layer.append(this.desk);

        const pendant = element("div", "pendant", `<span class="cord"></span><span class="shade"></span><span class="bulb"></span>`);
        pendant.style.left = `${this.home.x - 40}px`;
        layer.append(pendant);
        const cone = element("div", "glow-cone");
        cone.style.cssText = `left:${this.home.x - 180}px;--delay:${index * 0.18}s`;
        this.deskGlow = element("div", "desk-glow");
        this.deskGlow.style.cssText = `left:${this.home.x - DESK_HALF_WIDTH + 54 - 75}px;top:${DESK_TOP + 32 - 75}px`;
        $("#glows").append(cone, this.deskGlow);

        this.place(this.home.x, this.home.y);
        this.setMood("sleepy");
        this.setPose("idle");
    }

    describe() {
        const screen = this.screen;
        if (screen.mode === "work") return `${screen.key}: ${screen.phase}`;
        if (screen.mode === "nap") return "Shh… napping 💤";
        if (screen.mode === "closed") return "Shop's closed 🌙";
        return "Waiting for a ticket ☕";
    }

    place(x, y) {
        this.x = x;
        this.y = y;
        this.node.style.transform = `translate(${x - AGENT_FOOT_X}px, ${y - AGENT_FOOT_Y}px)`;
        this.node.style.zIndex = Math.round(y);
    }

    setMood(mood) { this.node.dataset.mood = mood; }
    setPose(pose) { this.node.dataset.pose = pose; }

    async moveTo(x, y) {
        const distance = Math.hypot(x - this.x, y - this.y);
        if (distance < 1) return;
        if (Math.abs(x - this.x) > 4) this.node.classList.toggle("facing-left", x < this.x);
        const from = this.node.style.transform;
        const goingDown = y > this.y;
        if (goingDown) this.node.style.zIndex = Math.round(y);
        const startY = this.y;
        this.place(x, y);
        this.node.style.zIndex = Math.round(goingDown ? y : startY);
        if (!IS_REDUCED_MOTION) {
            const duration = (distance / WALK_PX_PER_SECOND) * 1000;
            await this.node.animate([{ transform: from }, { transform: this.node.style.transform }], { duration, easing: "linear" }).finished;
        } else {
            await sleep(150);
        }
        this.node.style.zIndex = Math.round(y);
    }

    // Every trip goes along the walkway behind the desks, so nobody walks through furniture.
    async walkTo(x, y) {
        this.setPose("walk");
        if (Math.abs(this.y - WALK_Y) > 2) await this.moveTo(this.x, WALK_Y);
        await this.moveTo(x, WALK_Y);
        await this.moveTo(x, y);
        this.setPose(this.carried ? "carry" : "idle");
    }

    async goHome() {
        await this.walkTo(this.home.x, this.home.y);
        this.node.classList.remove("facing-left");
        this.setPose("idle");
    }

    say(text, tone = "", milliseconds = BUBBLE_MS) {
        this.node.querySelector(".bubble")?.remove();
        const bubble = element("div", `bubble${tone ? ` tone-${tone}` : ""}`, text);
        this.node.append(bubble);
        setTimeout(() => {
            bubble.classList.add("leaving");
            setTimeout(() => bubble.remove(), 300);
        }, milliseconds);
    }

    handPosition() {
        const { x, y } = translateOf(this.node);
        return { x: x + AGENT_FOOT_X - NOTE_WIDTH / 2, y: y + AGENT_FOOT_Y - 80 };
    }

    async pickUp(key) {
        const note = board.notes.get(key);
        const { x } = BOARD_SLOTS[note.slot];
        await this.walkTo(x + NOTE_WIDTH / 2, BOARD_STAND_Y);
        this.node.classList.remove("facing-left");
        this.setPose("stretch");
        await sleep(250);
        note.slot = -1;
        updateBoardCount();
        note.node.classList.add("carried");
        const hand = this.handPosition();
        note.node.style.zIndex = Math.round(this.y) + 1;
        await flyNote(note, hand.x, hand.y, -6, HAND_SCALE);
        this.carried = note;
        this.node.classList.add("carrying");
        this.setPose("carry");
        this.say(`Ooh, ${key}!`);
        addFeed(this.lane, `<b>${this.lane}</b> picked up <b>${key}</b> ✨`);
        await sleep(350);
        return note;
    }

    // Puts the carried note in an outbox cubby (it becomes a small card there).
    async dropIn(where) {
        const outbox = OUTBOX[where];
        await this.walkTo(outbox.stand.x, outbox.stand.y);
        this.node.classList.remove("facing-left");
        const note = this.carried;
        this.carried = null;
        this.node.classList.remove("carrying");
        await flyNote(note, outbox.target.x - 30, outbox.target.y - 20, 0, 0.35, 380);
        note.node.remove();
        board.notes.delete(note.key);
        addMini(outbox.slot, note.key, note.kind);
        this.setPose("idle");
    }

    async returnToBoard(ribbonText) {
        const note = this.carried;
        const slot = freeSlot();
        const { x, y } = BOARD_SLOTS[slot];
        await this.walkTo(x + NOTE_WIDTH / 2, BOARD_STAND_Y);
        this.carried = null;
        this.node.classList.remove("carrying");
        note.node.classList.remove("carried");
        note.node.querySelector(".ribbon").textContent = ribbonText;
        note.node.classList.add("unfinished");
        note.tilt = -3;
        await flyNote(note, x, y, note.tilt, 1);
        pinToBoard(note, slot);
        this.setPose("idle");
    }

    // ---------------------------------------------------------- desk screen
    renderScreen() {
        const screen = this.screen;
        const target = this.desk.querySelector(".screen");
        this.desk.classList.toggle("typing", screen.mode === "work" && screen.phase === "coding");
        if (screen.mode !== "work") {
            const idle = {
                closed: "🌙 closed for the night",
                idle: "☕ waiting for a ticket",
                nap: `💤 usage limit · back in ${clockText(screen.restLeft || 0)}`,
                away: "🚶 away from the desk",
            }[screen.mode];
            target.innerHTML = `<div class="screen-row"><span class="screen-idle">${idle}</span></div>`;
            return;
        }
        const elapsed = (performance.now() - this.timerStart) / 1000;
        const dots = Array.from({ length: MAX_ATTEMPTS }, (_, index) => {
            const result = screen.results[index];
            const className = result ? result : index + 1 === screen.attempt ? "on" : "";
            return `<span class="dot ${className}"></span>`;
        }).join("");
        const gates = GATES.map(gate => `<span class="gate ${screen.gates[gate] || ""}">${gate === "format" ? "fmt" : gate}</span>`).join("");
        target.innerHTML = `
            <div class="screen-row"><span class="screen-key">${screen.key}</span><span class="screen-timer">⏱ ${clockText(elapsed)}</span></div>
            <div class="screen-row"><span class="screen-phase ${screen.tone ? `tone-${screen.tone}` : ""}">${screen.phase}</span><span class="dots">${dots}</span></div>
            <div class="screen-row"><span class="gates">${gates}</span></div>`;
    }

    showScreen(update) {
        this.screen = { ...this.screen, ...update };
        this.renderScreen();
    }

    startWork(key) {
        this.timerStart = performance.now();
        this.showScreen({ mode: "work", key, phase: "coding", tone: "", attempt: 1, results: [], gates: {} });
    }

    async sitDown() {
        await this.goHome();
        if (this.carried) {
            const note = this.carried;
            this.carried = null;
            this.node.classList.remove("carrying");
            await flyNote(note, this.home.x + 30, DESK_TOP + 52, 8, 0.4, 300);
            note.node.style.zIndex = 510;
            this.deskNote = note;
        }
    }

    async takeDeskNote() {
        const note = this.deskNote;
        this.deskNote = null;
        const hand = this.handPosition();
        note.node.style.zIndex = Math.round(this.y) + 1;
        await flyNote(note, hand.x, hand.y, -6, HAND_SCALE, 300);
        this.carried = note;
        this.node.classList.add("carrying");
    }

    async code(attempt, milliseconds) {
        this.showScreen({ phase: attempt > 1 ? `repairing · try ${attempt}` : "coding", tone: "", attempt, gates: {} });
        this.setMood("focused");
        this.setPose("type");
        this.node.dataset.ticks = "0";
        await sleep(milliseconds);
    }

    // Runs the four gates one after another; stops at `failAt` (a gate name) if given.
    async runGates(failAt = "") {
        this.setPose("clipboard");
        this.setMood("focused");
        this.showScreen({ phase: "running gates", tone: "warn" });
        const gates = {};
        for (const [index, gate] of GATES.entries()) {
            gates[gate] = "run";
            this.showScreen({ gates: { ...gates } });
            await sleep(650);
            if (gate === failAt) {
                gates[gate] = "fail";
                const results = [...this.screen.results, "bad"];
                this.showScreen({ gates: { ...gates }, results, phase: `${gate} failed`, tone: "bad" });
                this.setMood("worried");
                this.node.classList.add("wobble");
                setTimeout(() => this.node.classList.remove("wobble"), 900);
                return false;
            }
            gates[gate] = "pass";
            this.node.dataset.ticks = String(Math.min(index + 1, 3));
            this.showScreen({ gates: { ...gates } });
        }
        const results = [...this.screen.results, "good"];
        this.showScreen({ results, phase: "gates passed", tone: "good" });
        this.setMood("proud");
        this.setPose("cheer");
        burst(this.x, this.y - 120);
        await sleep(1100);
        this.setPose("idle");
        return true;
    }

    idle() {
        this.setMood("happy");
        this.setPose("idle");
        this.showScreen({ mode: "idle" });
    }

    setLamp(isOn) {
        this.desk.classList.toggle("lamp-on", isOn);
        this.deskGlow.classList.toggle("on", isOn);
    }
}

// ------------------------------------------------------------------ the shop
const agents = {};
const signals = new Map();

function signal(name) {
    const entry = signals.get(name);
    if (entry) entry.resolve();
    else signals.set(name, { promise: Promise.resolve(), resolve() {} });
}

function waitFor(name) {
    if (!signals.has(name)) {
        let resolve;
        const promise = new Promise(done => { resolve = done; });
        signals.set(name, { promise, resolve });
    }
    return signals.get(name).promise;
}

function setLever(state) {
    const lever = $("#lever");
    lever.dataset.open = state;
    lever.setAttribute("aria-pressed", String(state === "true"));
    $("#lever-label").textContent = { true: "Close shop", false: "Open shop", closing: "Closing…" }[state];
}

function flipSign(isOpen) {
    const sign = $("#door-sign");
    sign.classList.remove("flip");
    void sign.offsetWidth;
    sign.classList.add("flip");
    setTimeout(() => { $("#sign-face").textContent = isOpen ? "OPEN" : "CLOSED"; }, 350);
}

async function lightsOn() {
    room.classList.add("flicker");
    room.dataset.lights = "on";
    flipSign(true);
    for (const agent of Object.values(agents)) {
        await sleep(160);
        agent.setLamp(true);
    }
    setTimeout(() => room.classList.remove("flicker"), 1600);
}

function lightsOff() {
    room.dataset.lights = "off";
    flipSign(false);
    for (const agent of Object.values(agents)) agent.setLamp(false);
}

const TICKETS = [
    { key: "DEMO-5", summary: "Count distinct values per column", kind: "impl", difficulty: "medium" },
    { key: "DEMO-6", summary: "Tests for distinct counts", kind: "tests", difficulty: "medium", blockedBy: "DEMO-5" },
    { key: "DEMO-7", summary: "Flag all-missing columns", kind: "impl", difficulty: "easy", lane: "gemini" },
    { key: "DEMO-8", summary: "Detect outlier rows (IQR)", kind: "impl", difficulty: "hard" },
    { key: "DEMO-10", summary: "Summarise column dtypes", kind: "impl", difficulty: "easy" },
    { key: "DEMO-11", summary: "Add a --json flag to smoke", kind: "impl", difficulty: "easy", blockedBy: "DEMO-10" },
];

function resetScene() {
    for (const note of board.notes.values()) note.node.remove();
    board.notes.clear();
    signals.clear();
    for (const id of ["slot-review", "slot-built", "slot-needs", "slot-done"]) $(`#${id}`).innerHTML = "";
    for (const key of ["DEMO-1", "DEMO-2", "DEMO-3", "DEMO-4"]) addMini("slot-done", key, key === "DEMO-2" || key === "DEMO-4" ? "tests" : "impl");
    TICKETS.forEach(ticket => pinToBoard(makeNote(ticket)));
    for (const agent of Object.values(agents)) {
        agent.carried = null;
        agent.node.classList.remove("carrying", "facing-left");
        agent.place(agent.home.x, agent.home.y);
        agent.setMood("sleepy");
        agent.setPose("idle");
        agent.showScreen({ mode: "closed" });
        agent.setLamp(false);
    }
    $("#nap-sign").hidden = true;
    clearThread();
    room.dataset.lights = "off";
    $("#sign-face").textContent = "CLOSED";
    setLever("false");
}

// ------------------------------------------------------------------ the story, per agent
async function claudeStory() {
    const claude = agents.claude;
    await claude.pickUp("DEMO-5");
    await claude.sitDown();
    claude.startWork("DEMO-5");
    await claude.code(1, 3600);
    if (!(await claude.runGates("test"))) {
        claude.say("test failed… one more try 💪", "bad");
        addFeed("claude", `<b>DEMO-5</b> attempt 1: <b>test</b> failed`, "bad");
        await sleep(1400);
    }
    await claude.code(2, 2800);
    await claude.runGates();
    claude.say("All green! 💚", "good");
    addFeed("claude", `<b>DEMO-5</b> attempt 2: gates passed 🎉`, "good");
    claude.showScreen({ phase: "handing off", tone: "good" });
    await claude.takeDeskNote();
    await claude.dropIn("built");
    addFeed("claude", `built <b>DEMO-5</b> · its tests ticket is next`, "good");
    unblock("DEMO-6");
    claude.idle();
    await claude.pickUp("DEMO-6");
    await claude.sitDown();
    claude.startWork("DEMO-6");
    await claude.code(1, 3000);
    await claude.runGates();
    claude.showScreen({ phase: "handing off", tone: "good" });
    await claude.takeDeskNote();
    await claude.dropIn("review");
    // The built impl rides along to review with its tests.
    const built = document.querySelector('#slot-built .mini[data-key="DEMO-5"]');
    if (built) {
        built.remove();
        addMini("slot-review", "DEMO-5", "impl");
    }
    claude.say("DEMO-5 + DEMO-6 ready for you 📬", "good");
    addFeed("claude", `<b>DEMO-5</b> + <b>DEMO-6</b> are ready for review 📬`, "good");
    burst(claude.x, claude.y - 120, ["heart", "star"], 6);
    await claude.goHome();
    claude.idle();
}

async function codexStory() {
    const codex = agents.codex;
    await sleep(900);
    await codex.pickUp("DEMO-8");
    await codex.sitDown();
    codex.startWork("DEMO-8");
    await codex.code(1, 4200);
    codex.setMood("yawn");
    codex.setPose("idle");
    codex.showScreen({ phase: "usage limit", tone: "warn" });
    codex.say("Out of juice… 🥱", "warn");
    addFeed("codex", `hit its usage limit · saved its unfinished work on <b>DEMO-8</b>`, "warn");
    await sleep(1500);
    await codex.takeDeskNote();
    codex.showScreen({ mode: "away" });
    await codex.returnToBoard("unfinished · codex");
    signal("demo8-unfinished");
    await codex.walkTo(NAP_SPOT.x, NAP_SPOT.y);
    codex.setMood("sleepy");
    codex.setPose("sleep");
    const napSign = $("#nap-sign");
    napSign.hidden = false;
    for (let left = NAP_SECONDS; left >= 0; left -= 1) {
        $("#nap-text").textContent = `codex back in ${clockText(left)}`;
        $("#ring-fg").style.strokeDashoffset = String(100.5 * (1 - left / NAP_SECONDS));
        codex.showScreen({ mode: "nap", restLeft: left });
        await sleep(1000);
    }
    napSign.hidden = true;
    codex.setPose("stretch");
    codex.setMood("yawn");
    await sleep(900);
    codex.setMood("happy");
    codex.say("I'm back! ☀️");
    addFeed("codex", `<b>codex</b> rested and is back to work ☀️`);
    await codex.goHome();
    codex.idle();
    await sleep(500);
    await codex.pickUp("DEMO-10");
    await codex.sitDown();
    codex.startWork("DEMO-10");
    await codex.code(1, 2600);
    await codex.runGates();
    codex.showScreen({ phase: "handing off", tone: "good" });
    await codex.takeDeskNote();
    await codex.dropIn("review");
    addFeed("codex", `<b>DEMO-10</b> is ready for review 📬`, "good");
    unblock("DEMO-11");
    await codex.goHome();
    codex.idle();
}

async function geminiStory() {
    const gemini = agents.gemini;
    await sleep(1800);
    await gemini.pickUp("DEMO-7");
    await gemini.sitDown();
    gemini.startWork("DEMO-7");
    await gemini.code(1, 3000);
    await gemini.runGates("test");
    gemini.say("Hmm, test failed…", "bad");
    addFeed("gemini", `<b>DEMO-7</b> attempt 1: <b>test</b> failed`, "bad");
    await sleep(1300);
    await gemini.code(2, 2600);
    await gemini.runGates("smoke");
    gemini.setMood("sad");
    gemini.say("I need a human 🙏", "bad");
    gemini.showScreen({ phase: "needs you", tone: "bad" });
    await sleep(1200);
    await gemini.takeDeskNote();
    await gemini.dropIn("needs");
    const bell = $("#bell");
    bell.classList.remove("ringing");
    void bell.offsetWidth;
    bell.classList.add("ringing");
    addFeed("gemini", `<b>DEMO-7</b> still fails after 2 tries · needs you 🔔`, "bad");
    await gemini.goHome();
    gemini.idle();
    await waitFor("demo8-unfinished");
    await sleep(600);
    await gemini.pickUp("DEMO-8");
    drawThread(agents.codex, gemini, "DEMO-8");
    gemini.say("Picking up codex's work! 🤝", "warn");
    addFeed("gemini", `continues the unfinished work of <b>codex</b> on <b>DEMO-8</b>`, "warn");
    await gemini.sitDown();
    fadeThread();
    gemini.startWork("DEMO-8");
    await gemini.code(1, 3000);
    await gemini.runGates();
    gemini.say("Finished codex's work! ✨", "good");
    gemini.showScreen({ phase: "handing off", tone: "good" });
    await gemini.takeDeskNote();
    await gemini.dropIn("review");
    addFeed("gemini", `<b>DEMO-8</b> is ready for review 📬`, "good");
    await gemini.goHome();
    gemini.idle();
}

// A dashed amber thread from the agent that left unfinished work to the one continuing it.
// Both ends follow the agents every frame (see `follow` in start), and a tag says who and what.
const THREAD_FADE_MS = 4000;
let thread = null;

function drawThread(from, to, key) {
    clearThread();
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("class", "thread");
    svg.setAttribute("viewBox", "0 0 1600 818");
    const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
    svg.append(path);
    const tag = element("div", "thread-tag", `🤝 ${from.lane} → ${to.lane} · ${key}`);
    layer.append(svg, tag);
    thread = { from, to, svg, path, tag };
    updateThread();
}

function updateThread() {
    if (!thread) return;
    const start = translateOf(thread.from.node);
    const end = translateOf(thread.to.node);
    const startX = start.x + AGENT_FOOT_X;
    const startY = start.y + 40;
    const endX = end.x + AGENT_FOOT_X;
    const endY = end.y + 40;
    const apexX = (startX + endX) / 2;
    const apexY = Math.min(startY, endY) - 150;
    thread.path.setAttribute("d", `M${startX} ${startY} Q${apexX} ${apexY} ${endX} ${endY}`);
    // A quadratic curve's midpoint sits halfway between the control point and the chord.
    const middleY = (apexY + (startY + endY) / 2) / 2;
    thread.tag.style.transform = `translate(${apexX}px, ${middleY}px) translate(-50%, -130%)`;
}

function fadeThread() {
    const current = thread;
    if (!current) return;
    setTimeout(() => {
        if (thread !== current) return;
        current.svg.classList.add("leaving");
        current.tag.classList.add("leaving");
        setTimeout(() => { if (thread === current) clearThread(); }, 600);
    }, THREAD_FADE_MS);
}

function clearThread() {
    if (!thread) return;
    thread.svg.remove();
    thread.tag.remove();
    thread = null;
}

async function runStory() {
    for (;;) {
        resetScene();
        addFeed("", `The workshop is closed. Everyone's dozing at their desks 🌙`);
        await sleep(2200);
        setLever("true");
        await lightsOn();
        addFeed("", `<b>Shop's open!</b> Lights on ☀️`, "good");
        for (const agent of Object.values(agents)) {
            agent.setPose("stretch");
            agent.setMood("yawn");
        }
        await sleep(1000);
        for (const agent of Object.values(agents)) agent.idle();
        await sleep(700);
        await Promise.all([claudeStory(), codexStory(), geminiStory()]);
        await sleep(1500);
        setLever("closing");
        addFeed("", `Closing after the current work finishes…`);
        await sleep(1500);
        lightsOff();
        setLever("false");
        for (const agent of Object.values(agents)) {
            agent.setMood("sleepy");
            agent.showScreen({ mode: "closed" });
        }
        addFeed("", `Lights out. Good night, little agents 🌙`);
        await sleep(LOOP_PAUSE_MS);
    }
}

// ------------------------------------------------------------------ character sheet
const SHEET_MOODS = ["happy", "focused", "worried", "sleepy", "yawn", "proud", "sad"];
const SHEET_POSES = ["idle", "walk", "type", "carry", "clipboard", "cheer", "sleep"];
const SHEET_LANES = ["claude", "codex", "gemini", "antigravity", "local-llama"];

function sheetAgent(lane, mood, pose) {
    const cell = element("div", "sheet-cell");
    const agent = element("div", "agent", agentSvg(lane) + `<div class="zzz"><span>z</span><span>z</span><span>Z</span></div>`);
    agent.style.cssText = lookStyle(lane);
    agent.dataset.mood = mood;
    agent.dataset.pose = pose;
    if (pose === "clipboard") agent.dataset.ticks = "2";
    cell.append(agent);
    return cell;
}

function buildSheet() {
    const grid = $("#sheet-grid");
    grid.append(element("span", "sheet-head", ""));
    SHEET_MOODS.forEach(mood => grid.append(element("span", "sheet-head", mood)));
    for (const lane of SHEET_LANES) {
        grid.append(element("span", "sheet-lane", lane));
        SHEET_MOODS.forEach(mood => grid.append(sheetAgent(lane, mood, "idle")));
    }
    grid.append(element("span", "sheet-head", ""));
    SHEET_POSES.forEach(pose => grid.append(element("span", "sheet-head", pose)));
    grid.append(element("span", "sheet-lane", "poses"));
    SHEET_POSES.forEach((pose, index) => {
        const lane = LANES[index % LANES.length];
        const mood = { type: "focused", clipboard: "focused", cheer: "proud", sleep: "sleepy" }[pose] || "happy";
        grid.append(sheetAgent(lane, mood, pose));
    });
}

// ------------------------------------------------------------------ start
function start() {
    fitStage();
    window.addEventListener("resize", fitStage);
    $("#brand-mark").innerHTML = avatarSvg("claude");
    $("#bell").innerHTML = BELL_SVG;
    document.querySelector(".plant").innerHTML = PLANT_SVG;
    LANES.forEach((lane, index) => { agents[lane] = new Agent(lane, index); });
    buildSheet();
    $("#sheet-open").addEventListener("click", () => { $("#sheet").hidden = false; });
    $("#sheet-close").addEventListener("click", () => { $("#sheet").hidden = true; });
    for (const id of ["#lever", "#new-note", "#notebook"]) {
        $(id).addEventListener("click", () => addFeed("", `In the preview this button is only for show. In the real page it drives the factory.`));
    }
    // Carried notes follow their agent's hands every frame, even mid-walk.
    const follow = () => {
        for (const agent of Object.values(agents)) {
            if (!agent.carried) continue;
            const hand = agent.handPosition();
            agent.carried.node.style.transform = `translate(${hand.x}px, ${hand.y}px) rotate(-6deg) scale(${HAND_SCALE})`;
            agent.carried.node.style.zIndex = Number(agent.node.style.zIndex) + 1;
        }
        updateThread();
        // Timers on the desk screens.
        for (const agent of Object.values(agents)) {
            if (agent.screen.mode === "work") {
                const timer = agent.desk.querySelector(".screen-timer");
                if (timer) timer.textContent = `⏱ ${clockText((performance.now() - agent.timerStart) / 1000)}`;
            }
        }
        requestAnimationFrame(follow);
    };
    requestAnimationFrame(follow);
    runStory();
}

start();
