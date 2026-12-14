/**
 * One session on screen: a bean, its desk, its speech bubble, and the note it carries. It plays
 * the beats its Choreography hands it, as a short script of walks, waits and actions.
 */

import { Container } from "pixi.js";

import type { Point } from "./layout";
import type { Mood, Pose } from "./bean";
import type { Beat } from "./choreography";
import type { BubbleTone } from "./effects";
import type { Tone, ScreenContent } from "./desk";
import type { Room, StickyNote as Note } from "./room";
import type { Lane, Session, EngineState } from "../api/types";

import { Bean } from "./bean";
import { Desk } from "./desk";
import { Bubble } from "./effects";
import { StickyNote } from "./room";
import { truthBeat, Choreography } from "./choreography";
import { WALK_Y, DOORWAY, NAP_SPOT, walkPath, cubbyStand, boardStand } from "./layout";

const WALK_PIXELS_PER_SECOND = 300;
const SEATED_DROP = 22; // how far below the desk top a seated bean's feet are
const CARRIED_SCALE = 0.45;
const DESK_NOTE_SCALE = 0.32;
const HEAD_HEIGHT = 130;
const NAP_SPACING = 56;

type Step =
    | { kind: "do"; run: () => void }
    | { kind: "wait"; seconds: number }
    | { kind: "walk"; to: Point };

export interface AgentHooks {
    room: Room;
    burst: (at: Point) => void;
    ringBell: () => void;
    /** The ticket's summary and kind, for drawing its note. */
    ticketInfo: (key: string) => { summary: string; kind: string };
}

export class Agent {
    readonly view = new Container();

    readonly bean: Bean;

    readonly desk = new Desk();

    readonly bubble = new Bubble();

    readonly choreography: Choreography;

    label: string;

    private readonly carried: Note = new StickyNote();

    private readonly deskNote: Note = new StickyNote();

    private steps: Step[] = [];

    private position: Point;

    private home: Point = { x: 0, y: 0 };

    private scale = 1;

    private napIndex = 0;

    private session: Session;

    private maxAttempts = 2;

    private results: ("bad" | "good")[] = [];

    private resultsTicket = "";

    private workingSeconds = 0;

    private isAway = false;

    constructor(
        lane: Lane,
        session: Session,
        private readonly hooks: AgentHooks,
        now: number
    ) {
        this.session = session;
        this.label = session.label;
        this.bean = new Bean(lane.name);
        this.carried.view.scale.set(CARRIED_SCALE);
        this.carried.view.visible = false;
        this.carried.view.position.set(0, -62);
        this.carried.view.rotation = -0.1;
        this.deskNote.view.visible = false;
        this.view.addChild(this.bean.view, this.carried.view);
        this.desk.view.addChild(this.deskNote.view);
        this.deskNote.view.position.set(150, 72);
        this.deskNote.view.scale.set(DESK_NOTE_SCALE);
        this.deskNote.view.rotation = 0.12;
        this.position = { x: 0, y: 0 };
        this.choreography = new Choreography(truthBeat(lane, session, false), now);
        this.desk.setName(lane.sessions.length > 1 ? `${lane.name} #${session.slot}` : lane.name);
    }

    /** Puts the desk at its seat; a new agent starts in its chair. */
    seat(seat: Point, scale: number, napIndex: number, isFirst: boolean): void {
        this.scale = scale;
        this.napIndex = napIndex;
        this.home = { x: seat.x, y: seat.y + SEATED_DROP * scale };
        this.desk.placeAt(seat, scale);
        this.view.scale.set(scale);
        if (isFirst) {
            this.place(this.home);
        }
    }

    /** The engine's latest view of this session. */
    update(lane: Lane, session: Session, state: EngineState, now: number): void {
        this.session = session;
        this.maxAttempts = state.maxAttempts;
        this.workingSeconds = session.workingSeconds;
        this.desk.setName(lane.sessions.length > 1 ? `${lane.name} #${session.slot}` : lane.name);
        this.desk.setLamp(state.isRunning && lane.isEnabled);
        this.choreography.setTruth(truthBeat(lane, session, state.isRunning), now);
    }

    push(beat: Beat, now: number): void {
        this.choreography.push(beat, now);
    }

    /** Where the agent's head is, for threads and particles. */
    get head(): Point {
        return { x: this.position.x, y: this.position.y - HEAD_HEIGHT * this.scale };
    }

    /** The ticket key the agent is about to take from the board, if any. */
    get fetching(): string {
        const beat = this.choreography.beat;
        return beat.kind === "fetch" && !this.carried.view.visible ? beat.ticket : "";
    }

    tick(now: number, deltaSeconds: number, isStill: boolean): void {
        const step = this.choreography.update(now, this.steps.length === 0);
        if (step.isNew) {
            this.start(step.beat, step.isSnap || isStill);
        }
        this.runSteps(deltaSeconds, isStill);
        if (this.choreography.beat.kind === "code" || this.choreography.beat.kind === "gates") {
            this.workingSeconds += deltaSeconds;
            this.desk.updateTimer(this.workingSeconds);
        }
        this.bean.tick(deltaSeconds, isStill);
        this.bubble.tick(deltaSeconds);
        this.bubble.view.position.set(this.head.x, this.head.y - 6);
    }

    describe(): string {
        const beat = this.choreography.beat;
        const descriptions: Record<string, string> = {
            closed: "Shop's closed 🌙",
            code: `${beat.ticket}: coding`,
            gates: `${beat.ticket}: running the gates`,
            nap: "Shh… napping 💤",
            off: "Clocked out",
        };
        return descriptions[beat.kind] ?? "Waiting for a ticket ☕";
    }

    say(text: string, tone: BubbleTone = "plain"): void {
        this.bubble.say(text, tone);
    }

    // ------------------------------------------------------------------ beats
    private start(beat: Beat, isSnap: boolean): void {
        this.steps = [];
        if (beat.says) {
            this.say(beat.says, toneOf(beat));
        }
        if (beat.ticket && beat.ticket !== this.resultsTicket) {
            this.results = [];
            this.resultsTicket = beat.ticket;
        }
        if (isSnap) {
            this.snapTo(beat);
            return;
        }
        if (this.isAway && beat.kind !== "off") {
            this.comeIn();
        }
        switch (beat.kind) {
            case "fetch":
                this.fetch(beat.ticket);
                break;
            case "code":
                this.goHome();
                this.actNext("focused", "type");
                this.showWork(
                    beat,
                    beat.attempt > 1 ? `repairing · try ${beat.attempt}` : "coding"
                );
                this.holdDeskNote(beat.ticket);
                break;
            case "gates":
                this.goHome();
                this.actNext("focused", "clipboard");
                this.showWork(beat, "running gates", "warn");
                this.holdDeskNote(beat.ticket);
                break;
            case "pass":
                this.results[Math.max(0, beat.attempt - 1)] = "good";
                this.actNext("proud", "cheer");
                this.showWork(beat, "gates passed", "good");
                this.hooks.burst(this.head);
                break;
            case "fail":
                this.results[Math.max(0, beat.attempt - 1)] = "bad";
                this.actNext("worried", "idle");
                this.bean.wobble();
                this.showWork(beat, beat.says?.replace("…", "") ?? "failed", "bad");
                break;
            case "deliver":
                this.deliver(beat);
                break;
            case "shelve":
                this.shelve(beat.ticket);
                break;
            case "yawn":
                this.actNext("yawn", "stretch");
                this.desk.show({ phase: "usage limit", ticket: beat.ticket, tone: "warn" });
                break;
            case "nap":
                this.nap();
                break;
            case "off":
                this.leave();
                break;
            case "closed":
                this.settle("sleepy", "🌙 closed for the night");
                break;
            default:
                this.settle("happy", "☕ waiting for a ticket");
        }
    }

    private fetch(ticket: string): void {
        const notePlace = this.hooks.room.notePosition(ticket);
        const stand = notePlace ? { x: notePlace.x, y: WALK_Y } : boardStand(1);
        this.deskNote.view.visible = false;
        this.desk.show({ idle: `🚶 getting ${ticket}` });
        this.walk(stand);
        this.then(() => this.act("happy", "stretch"));
        this.steps.push({ kind: "wait", seconds: 0.35 });
        this.then(() => {
            const info = this.hooks.ticketInfo(ticket);
            this.carried.show({ key: ticket, kind: info.kind, summary: info.summary });
            this.carried.view.visible = true;
            this.hooks.room.hideNote(ticket, true);
            this.act("happy", "carry");
        });
        this.walk(this.home);
        this.then(() => {
            this.carried.view.visible = false;
            this.holdDeskNote(ticket);
            this.bean.faceLeft(false);
            this.act("focused", "idle");
        });
    }

    private deliver(beat: Beat): void {
        this.desk.show({ phase: "handing off", ticket: beat.ticket, tone: "good" });
        this.takeNote(beat.ticket);
        this.walk(cubbyStand());
        this.then(() => {
            this.carried.view.visible = false;
            this.bean.faceLeft(false);
            this.act(beat.outbox === "needs" ? "sad" : "happy", "idle");
            if (beat.outbox === "needs") {
                this.hooks.ringBell();
            }
        });
        this.steps.push({ kind: "wait", seconds: 0.4 });
    }

    private shelve(ticket: string): void {
        this.desk.show({ idle: "🚶 away from the desk" });
        this.takeNote(ticket);
        this.walk(boardStand(0));
        this.then(() => {
            this.carried.view.visible = false;
            this.act("yawn", "idle");
        });
    }

    private nap(): void {
        const spot = { x: NAP_SPOT.x - 60 + (this.napIndex % 4) * NAP_SPACING, y: NAP_SPOT.y };
        this.deskNote.view.visible = false;
        this.carried.view.visible = false;
        this.desk.show({ idle: "💤 resting · back soon" });
        this.walk(spot);
        this.then(() => this.act("sleepy", "sleep"));
    }

    private leave(): void {
        this.deskNote.view.visible = false;
        this.desk.show({ idle: "🚪 clocked out" });
        this.walk(DOORWAY);
        this.then(() => {
            this.view.visible = false;
            this.isAway = true;
        });
    }

    private comeIn(): void {
        this.isAway = false;
        this.place(DOORWAY);
        this.view.visible = true;
        this.say("Hi! 👋");
    }

    private settle(mood: Mood, screen: string): void {
        this.deskNote.view.visible = false;
        this.carried.view.visible = false;
        this.goHome();
        this.then(() => this.act(mood, "idle"));
        this.desk.show({ idle: screen });
    }

    /** Jumps straight to where the beat is played, without walking (the queue fell behind). */
    private snapTo(beat: Beat): void {
        this.carried.view.visible = false;
        this.hooks.room.hideNote(beat.ticket, false);
        if (beat.kind === "off") {
            this.view.visible = false;
            this.isAway = true;
            this.desk.show({ idle: "🚪 clocked out" });
            return;
        }
        this.view.visible = true;
        this.isAway = false;
        this.place(this.home);
        this.bean.faceLeft(false);
        if (beat.kind === "nap") {
            this.place({ x: NAP_SPOT.x - 60 + (this.napIndex % 4) * NAP_SPACING, y: NAP_SPOT.y });
            this.act("sleepy", "sleep");
            this.desk.show({ idle: "💤 resting · back soon" });
            return;
        }
        if (beat.kind === "code" || beat.kind === "gates") {
            const isGates = beat.kind === "gates";
            this.act("focused", isGates ? "clipboard" : "type");
            this.showWork(beat, isGates ? "running gates" : "coding", isGates ? "warn" : "plain");
            this.holdDeskNote(beat.ticket);
            return;
        }
        this.deskNote.view.visible = false;
        this.act(beat.kind === "closed" ? "sleepy" : "happy", "idle");
        this.desk.show({
            idle: beat.kind === "closed" ? "🌙 closed for the night" : "☕ waiting for a ticket",
        });
    }

    // ------------------------------------------------------------------ helpers
    private showWork(beat: Beat, phase: string, tone: Tone = "plain"): void {
        const content: ScreenContent = {
            attempt: beat.attempt || this.session.attempt || 1,
            maxAttempts: this.maxAttempts,
            phase,
            results: this.results,
            seconds: this.workingSeconds,
            ticket: beat.ticket,
            tone,
        };
        this.desk.show(content);
    }

    private holdDeskNote(ticket: string): void {
        if (!ticket) {
            return;
        }
        const info = this.hooks.ticketInfo(ticket);
        this.deskNote.show({ key: ticket, kind: info.kind, summary: info.summary });
        this.deskNote.view.visible = true;
    }

    private takeNote(ticket: string): void {
        this.goHome();
        this.then(() => {
            this.deskNote.view.visible = false;
            const info = this.hooks.ticketInfo(ticket);
            this.carried.show({ key: ticket, kind: info.kind, summary: info.summary });
            this.carried.view.visible = true;
            this.act("happy", "carry");
        });
    }

    /** Sets the face and pose once the steps before it (a walk home, say) are done. */
    private actNext(mood: Mood, pose: Pose): void {
        this.then(() => this.act(mood, pose));
    }

    private act(mood: Mood, pose: Pose): void {
        this.bean.setMood(mood);
        this.bean.setPose(pose);
    }

    private then(run: () => void): void {
        this.steps.push({ kind: "do", run });
    }

    private goHome(): void {
        if (this.position.x !== this.home.x || this.position.y !== this.home.y) {
            this.walk(this.home);
            this.then(() => this.bean.faceLeft(false));
        }
    }

    /** Adds the walk to `to` along the walkway, starting from where the last step ends. */
    private walk(to: Point): void {
        const walks = this.steps.filter(step => step.kind === "walk");
        const from = walks.length > 0 ? walks[walks.length - 1].to : this.position;
        for (const point of walkPath(from, to)) {
            this.steps.push({ kind: "walk", to: point });
        }
    }

    private runSteps(deltaSeconds: number, isStill: boolean): void {
        let budget = deltaSeconds;
        while (this.steps.length > 0 && budget > 0) {
            const step = this.steps[0];
            if (step.kind === "do") {
                step.run();
                this.steps.shift();
            } else if (step.kind === "wait") {
                const used = Math.min(budget, step.seconds);
                step.seconds -= used;
                budget -= used;
                if (step.seconds <= 0) {
                    this.steps.shift();
                }
            } else {
                budget = this.walkStep(step.to, budget, isStill);
                if (this.position.x === step.to.x && this.position.y === step.to.y) {
                    this.steps.shift();
                }
            }
        }
    }

    /** Moves toward `to`; returns the seconds left over once it gets there. */
    private walkStep(to: Point, seconds: number, isStill: boolean): number {
        const dx = to.x - this.position.x;
        const dy = to.y - this.position.y;
        const distance = Math.hypot(dx, dy);
        const reach = isStill ? Infinity : WALK_PIXELS_PER_SECOND * seconds;
        if (Math.abs(dx) > 4) {
            this.bean.faceLeft(dx < 0);
        }
        this.bean.setPose(this.carried.view.visible ? "carry" : "walk");
        if (distance <= reach) {
            this.place(to);
            return isStill ? seconds : seconds - distance / WALK_PIXELS_PER_SECOND;
        }
        this.place({
            x: this.position.x + (dx / distance) * reach,
            y: this.position.y + (dy / distance) * reach,
        });
        return 0;
    }

    private place(point: Point): void {
        this.position = { ...point };
        this.view.position.set(point.x, point.y);
        this.view.zIndex = point.y;
    }
}

function toneOf(beat: Beat): BubbleTone {
    if (beat.kind === "pass" || (beat.kind === "deliver" && beat.outbox !== "needs")) {
        return "good";
    }
    if (beat.kind === "fail" || beat.outbox === "needs") {
        return "bad";
    }
    return beat.kind === "yawn" || beat.kind === "shelve" ? "warn" : "plain";
}
