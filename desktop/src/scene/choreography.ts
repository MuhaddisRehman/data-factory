/**
 * What each agent acts out, and when. Pure (no Pixi), so it is tested on its own.
 *
 * Engine events become beats ("fetch DEMO-5 from the board", "run the gates", "cheer"). Each agent
 * plays its beats in order, each for at least its minimum length, so a burst of events still reads
 * as a little story. The engine's state is the truth: when the queue is empty the agent settles
 * into what the state says. An agent that falls behind hurries, then skips beats that no longer
 * matter; it never jumps while someone is watching. Only when no frame was drawn for a while (a
 * hidden window) does it go straight to the truth.
 */

import type { Lane, Session, EngineEvent } from "../api/types";

import { ticketKey } from "../state/engine-state";

export type BeatKind =
    | "closed" // shop closed, dozing at the desk
    | "code" // typing at the desk
    | "deliver" // walking the ticket to an outbox cubby
    | "fail" // a gate failed: worried wobble
    | "fetch" // walking to the board, taking the note, sitting down
    | "gates" // running the gates with a clipboard
    | "idle" // at the desk, waiting for a ticket
    | "nap" // resting in the nap corner after a usage limit
    | "off" // clocked out: not in the room
    | "pass" // gates passed: cheer
    | "prepare" // at the desk with the note, while the engine sets up the ticket's worktree
    | "shelve" // putting unfinished work back on the board
    | "yawn"; // just hit a usage limit

export type Outbox = "built" | "needs" | "review";

export interface Beat {
    kind: BeatKind;
    ticket: string;
    attempt: number;
    outbox?: Outbox;
    /** Shown in a speech bubble when the beat starts. */
    says?: string;
}

/** No frame for this long means nobody was watching: go straight to the truth. */
export const SNAP_AFTER_GAP_MS = 2000;
/** An agent this far behind starts to hurry, up to MAX_HURRY times its normal pace. */
export const HURRY_AFTER_MS = 1500;
export const MAX_HURRY = 2.5;
const HURRY_RAMP_MS = 3000; // each this much further behind adds one to the pace
/** An agent this far behind skips the beats that later ones replace. */
export const SKIP_AFTER_MS = 6000;
/** How long the state must disagree with a steady beat before the agent follows the state. */
export const SETTLE_MS = 600;

export const MIN_BEAT_MS: Record<BeatKind, number> = {
    closed: 0,
    code: 1200,
    deliver: 2400,
    fail: 1400,
    fetch: 2400,
    gates: 1500,
    idle: 0,
    nap: 0,
    off: 0,
    pass: 1400,
    prepare: 0,
    shelve: 2400,
    yawn: 1600,
};

/** Beats an agent stays in until something changes; the rest end on their own. */
const STEADY: ReadonlySet<BeatKind> = new Set([
    "closed",
    "code",
    "gates",
    "idle",
    "nap",
    "off",
    "prepare",
]);

/** Beats after which the session is done with its ticket, whatever a late state still says. */
const LAST_OF_TICKET: ReadonlySet<BeatKind> = new Set(["deliver", "pass", "shelve", "yawn"]);

export function isSteady(beat: Beat): boolean {
    return STEADY.has(beat.kind);
}

export function sameBeat(left: Beat, right: Beat): boolean {
    return (
        left.kind === right.kind && left.ticket === right.ticket && left.attempt === right.attempt
    );
}

function beat(kind: BeatKind, ticket = "", attempt = 0, extra: Partial<Beat> = {}): Beat {
    return { attempt, kind, ticket, ...extra };
}

/** The beat an engine event starts for the session that logged it, or null if it shows nothing. */
export function beatForEvent(event: EngineEvent): Beat | null {
    const ticket = event.ticket ?? "";
    const attempt = event.attempt ?? 0;
    switch (event.kind) {
        case "claimed":
            return beat("fetch", ticket, 0, { says: `Ooh, ${ticket}!` });
        case "coding":
            return beat("code", ticket, attempt, attempt > 1 ? { says: "One more try 💪" } : {});
        case "gates":
            return beat("gates", ticket, attempt);
        case "passed":
            return beat("pass", ticket, attempt, { says: "All green! 💚" });
        case "failed":
            return beat("fail", ticket, attempt, {
                says: event.why ? `${event.why} failed…` : "Gates failed…",
            });
        case "no_changes":
            return beat("fail", ticket, attempt, { says: "Hmm, nothing changed…" });
        case "review":
            return beat("deliver", ticket, 0, { outbox: "review", says: "Ready for you 📬" });
        case "built":
            return beat("deliver", ticket, 0, { outbox: "built", says: "Built! Tests next 🧪" });
        case "needs_human":
            return beat("deliver", ticket, 0, { outbox: "needs", says: "I need a human 🙏" });
        case "limit":
            return beat("yawn", ticket, 0, { says: "Out of juice… 🥱" });
        case "stopping":
            return beat("yawn", ticket, 0, { says: "My account needs a rest 🥱" });
        case "saved":
            return beat("shelve", ticket, 0, { says: "Saved my work for a friend 🤝" });
        default:
            return null;
    }
}

/** What the engine's state says a session is doing right now. */
export function truthBeat(lane: Lane, session: Session, isRunning: boolean): Beat {
    if (!lane.isEnabled) {
        return beat("off");
    }
    if (session.ticket) {
        const ticket = ticketKey(session.ticket);
        if (session.phase === "starting") {
            return beat("prepare", ticket);
        }
        return beat(session.phase === "gates" ? "gates" : "code", ticket, session.attempt);
    }
    if (lane.state === "resting") {
        return beat("nap");
    }
    return beat(isRunning ? "idle" : "closed");
}

export interface Step {
    beat: Beat;
    /** True on the first update after the beat changed. */
    isNew: boolean;
    /** True when nobody was watching and the queue was dropped: place the agent, do not walk. */
    isSnap: boolean;
}

interface Queued {
    beat: Beat;
    at: number;
}

/** One agent's beats. Feed it events and the state's truth; call `update` every frame. */
export class Choreography {
    private readonly queue: Queued[] = [];

    private current: Beat;

    private startedAt: number;

    private truth: Beat;

    private truthChangedAt: number;

    private isFresh = true;

    private isSnapped = true;

    private updatedAt: number;

    constructor(initial: Beat, now: number) {
        this.updatedAt = now;
        this.current = initial;
        this.truth = initial;
        this.startedAt = now;
        this.truthChangedAt = now;
    }

    get beat(): Beat {
        return this.current;
    }

    get pending(): number {
        return this.queue.length;
    }

    /** Tickets the agent is fetching or will fetch; their notes must stay on the board. */
    get fetches(): string[] {
        return [this.current, ...this.queue.map(item => item.beat)]
            .filter(item => item.kind === "fetch")
            .map(item => item.ticket);
    }

    /** How much faster than normal the agent should move and act: 1 unless it is behind. */
    hurry(now: number): number {
        const behind = this.queue.length > 0 ? now - this.queue[0].at : 0;
        return Math.min(MAX_HURRY, 1 + Math.max(0, behind - HURRY_AFTER_MS) / HURRY_RAMP_MS);
    }

    push(next: Beat, now: number): void {
        this.queue.push({ at: now, beat: next });
    }

    setTruth(next: Beat, now: number): void {
        if (!sameBeat(next, this.truth)) {
            this.truthChangedAt = now;
        }
        this.truth = next;
    }

    /**
     * The beat to show now. `isAgentFree` is false while the agent is still walking or carrying
     * something out, so a beat is never cut off halfway.
     */
    update(now: number, isAgentFree = true): Step {
        const gap = now - this.updatedAt;
        this.updatedAt = now;
        if (gap > SNAP_AFTER_GAP_MS) {
            this.queue.length = 0;
            this.play(this.truth, now, true);
        } else if (this.hasPlayedEnough(now) && isAgentFree) {
            this.skipStale(now);
            const next = this.queue.shift();
            if (next) {
                this.play(next.beat, now, false);
            } else if (this.shouldFollowTruth(now)) {
                this.play(this.truth, now, false);
            }
        }
        const step = { beat: this.current, isNew: this.isFresh, isSnap: this.isSnapped };
        this.isFresh = false;
        this.isSnapped = false;
        return step;
    }

    private hasPlayedEnough(now: number): boolean {
        return now - this.startedAt >= MIN_BEAT_MS[this.current.kind] / this.hurry(now);
    }

    /** Far behind: go on to the newest ticket, and skip work that is already over. */
    private skipStale(now: number): void {
        if (this.queue.length === 0 || now - this.queue[0].at <= SKIP_AFTER_MS) {
            return;
        }
        const newest = this.queue.map(item => item.beat.kind).lastIndexOf("fetch");
        const recent = this.queue.slice(Math.max(0, newest));
        const kept = recent.filter(
            (item, index) => index === recent.length - 1 || !isSteady(item.beat)
        );
        this.queue.splice(0, this.queue.length, ...kept);
    }

    /** True when the state has not caught up with what the agent already acted out. */
    private isTruthBehind(): boolean {
        const { current, truth } = this;
        if (!truth.ticket) {
            return false;
        }
        if (truth.ticket !== current.ticket) {
            // a ticket being set up is shown once its "claimed" event sends the agent to fetch it
            return truth.kind === "prepare";
        }
        if (LAST_OF_TICKET.has(current.kind)) {
            return true;
        }
        return current.kind === "fail" && truth.attempt <= current.attempt;
    }

    private shouldFollowTruth(now: number): boolean {
        if (sameBeat(this.current, this.truth) || this.isTruthBehind()) {
            return false;
        }
        // A beat that ends on its own hands over at once; a steady one waits for the state to
        // settle, because a state can arrive a moment before the event that explains it.
        return !isSteady(this.current) || now - this.truthChangedAt >= SETTLE_MS;
    }

    private play(next: Beat, now: number, isSnap: boolean): void {
        this.current = next;
        this.startedAt = now;
        this.isFresh = true;
        this.isSnapped = isSnap;
    }
}
