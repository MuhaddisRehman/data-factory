import "pixi.js/unsafe-eval"; // lets Pixi run under the app's CSP, which has no 'unsafe-eval'
import { Graphics, Container, Application } from "pixi.js";

import type { EngineEvent, EngineState } from "../api/types";

import { Room } from "./room";
import { Agent } from "./agent";
import { FrameBudget } from "./frame-budget";
import { beatForEvent } from "./choreography";
import { Thread, Particles } from "./effects";
import { seatLayout, STAGE_WIDTH, STAGE_HEIGHT } from "./layout";

const LOW_POWER_FPS = 30;
const LOW_POWER_RESOLUTION = 0.5;
const MAX_FRAME_SECONDS = 0.1; // a long pause (a hidden window) is not one giant step

interface KnownTicket {
    summary: string;
    kind: string;
}

/**
 * The PixiJS workshop on live engine data: the room, one agent per session, and the effects.
 * State updates say where everyone should be; events give the little story of how they got there.
 */
export class WorkshopScene {
    private readonly app = new Application();

    private readonly room = new Room();

    private readonly agents = new Map<string, Agent>();

    private readonly floor = new Container();

    private readonly overlay = new Container();

    private readonly particles = new Particles();

    private readonly thread = new Thread();

    private readonly budget = new FrameBudget();

    private readonly known = new Map<string, KnownTicket>();

    private threadEnds: { from: Agent; to: Agent } | null = null;

    private state: EngineState | null = null;

    private keptNotes = "";

    private readonly reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");

    isLowPower = false;

    async mount(host: HTMLElement): Promise<void> {
        await this.app.init({
            antialias: true,
            autoDensity: true,
            background: 0x2a2320,
            preference: "webgl",
            resizeTo: host,
        });
        host.appendChild(this.app.canvas);
        this.floor.sortableChildren = true;
        const roomMask = new Graphics().rect(0, 0, STAGE_WIDTH, STAGE_HEIGHT).fill(0xffffff);
        this.overlay.addChild(this.particles.view, this.thread.view);
        this.app.stage.addChild(this.room.back, this.floor, this.room.lights, this.overlay);
        this.app.stage.addChild(roomMask);
        this.app.stage.mask = roomMask;
        this.app.ticker.add(ticker => this.tick(ticker.deltaMS));
        this.app.renderer.on("resize", () => this.fit());
        this.fit();
        document.addEventListener("visibilitychange", this.onVisibility);
    }

    show(state: EngineState): void {
        this.state = state;
        for (const ticket of state.board) {
            this.known.set(ticket.key, { kind: ticket.kind, summary: ticket.summary });
        }
        const now = performance.now();
        const seen = new Set<string>();
        const sessions = state.lanes.flatMap(lane =>
            lane.sessions.map(session => ({ lane, session }))
        );
        const { scale, seats } = seatLayout(sessions.length);
        sessions.forEach(({ lane, session }, index) => {
            seen.add(session.label);
            let agent = this.agents.get(session.label);
            const isNew = !agent;
            if (!agent) {
                agent = new Agent(lane, session, this.hooks, now);
                this.agents.set(session.label, agent);
                this.floor.addChild(agent.view, agent.desk.view);
                this.overlay.addChild(agent.bubble.view);
                agent.view.eventMode = "static";
                agent.view.cursor = "pointer";
                const clicked = agent;
                agent.view.on("pointertap", () => clicked.say(clicked.describe()));
            }
            agent.seat(seats[index], scale, index, isNew);
            agent.update(lane, session, state, now);
        });
        for (const [label, agent] of this.agents) {
            if (!seen.has(label)) {
                agent.view.destroy({ children: true });
                agent.desk.view.destroy({ children: true });
                agent.bubble.view.destroy({ children: true });
                this.agents.delete(label);
            }
        }
        this.room.setLamps(seats, scale);
        this.room.show(state);
        this.keptNotes = "";
    }

    /** One engine event: the agent it is about acts it out. */
    receive(event: EngineEvent): void {
        const now = performance.now();
        if (event.kind === "shop_open") {
            for (const each of this.agents.values()) {
                each.say("Good morning! ☀️");
            }
        }
        const agent = this.agentFor(event.lane, event.slot);
        if (!agent) {
            return;
        }
        const beat = beatForEvent(event);
        if (beat) {
            agent.push(beat, now);
        }
        if (event.kind === "resumed" && event.source) {
            const from = this.agentFor(event.source, 1);
            agent.say(`Picking up ${event.source}'s work! 🤝`, "warn");
            if (from && from !== agent) {
                this.threadEnds = { from, to: agent };
                this.thread.start(`🤝 ${event.source} → ${event.lane} · ${event.ticket ?? ""}`);
            }
        }
    }

    destroy(): void {
        document.removeEventListener("visibilitychange", this.onVisibility);
        this.app.destroy(true, { children: true });
    }

    private readonly hooks = {
        burst: (at: { x: number; y: number }) => {
            if (!this.reducedMotion.matches && !this.isLowPower) {
                this.particles.burst(at);
            }
        },
        ringBell: () => this.room.ringBell(),
        room: this.room,
        ticketInfo: (key: string) => this.known.get(key) ?? { kind: "impl", summary: "" },
    };

    private agentFor(lane: string, slot: number): Agent | undefined {
        for (const agent of this.agents.values()) {
            const [name, number] = agent.label.split("#");
            if (name === lane && Number(number ?? 1) === slot) {
                return agent;
            }
        }
        return undefined;
    }

    private readonly onVisibility = (): void => {
        if (document.hidden) {
            this.app.ticker.stop();
        } else {
            this.app.ticker.start();
        }
    };

    private tick(deltaMilliseconds: number): void {
        if (!this.isLowPower && this.budget.add(deltaMilliseconds)) {
            this.enterLowPower();
        }
        const now = performance.now();
        const seconds = Math.min(MAX_FRAME_SECONDS, deltaMilliseconds / 1000);
        const isStill = this.reducedMotion.matches;
        this.keepFetchedNotes(); // before the agents move, so each finds its note on the board
        for (const agent of this.agents.values()) {
            agent.tick(now, seconds, isStill);
        }
        this.keepFetchedNotes();
        this.room.tick(seconds, isStill);
        this.particles.tick(seconds);
        if (this.threadEnds) {
            this.thread.tick(seconds, this.threadEnds.from.head, this.threadEnds.to.head);
        }
    }

    /** A note stays on the board until the agent fetching it takes it, though the state moved on. */
    private keepFetchedNotes(): void {
        const fetching = [...this.agents.values()].flatMap(agent => agent.fetching);
        const signature = fetching.join(",");
        if (signature !== this.keptNotes && this.state) {
            this.keptNotes = signature;
            this.room.showBoard(this.state.board, fetching, this.known);
        }
    }

    private enterLowPower(): void {
        this.isLowPower = true;
        this.app.ticker.maxFPS = LOW_POWER_FPS;
        this.app.renderer.resolution = LOW_POWER_RESOLUTION;
        this.fit();
    }

    private fit(): void {
        const { height, width } = this.app.screen;
        const scale = Math.min(width / STAGE_WIDTH, height / STAGE_HEIGHT);
        this.app.stage.scale.set(scale);
        this.app.stage.position.set(
            (width - STAGE_WIDTH * scale) / 2,
            (height - STAGE_HEIGHT * scale) / 2
        );
    }
}

/** True when this web view can give Pixi a WebGL context. */
export function hasWebGl(): boolean {
    const canvas = document.createElement("canvas");
    return Boolean(canvas.getContext("webgl2") ?? canvas.getContext("webgl"));
}
