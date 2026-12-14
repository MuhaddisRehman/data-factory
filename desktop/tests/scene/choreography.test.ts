import { it, expect, describe } from "vitest";

import type { Lane, Session, EngineEvent } from "../../src/api/types";

import {
    truthBeat,
    SETTLE_MS,
    MIN_BEAT_MS,
    Choreography,
    beatForEvent,
    SNAP_AFTER_MS,
} from "../../src/scene/choreography";

function event(kind: EngineEvent["kind"], extra: Partial<EngineEvent> = {}): EngineEvent {
    return { kind, lane: "claude", slot: 1, text: "", time: "", who: "claude", ...extra };
}

const IDLE = { attempt: 0, kind: "idle", ticket: "" } as const;

function session(extra: Partial<Session> = {}): Session {
    return {
        attempt: 0,
        label: "claude",
        phase: "",
        slot: 1,
        ticket: "",
        workingSeconds: 0,
        ...extra,
    };
}

function lane(extra: Partial<Lane> = {}): Lane {
    return {
        account: "claude",
        isEnabled: true,
        name: "claude",
        restSeconds: 0,
        sessions: [session()],
        state: "waiting",
        takes: [],
        ticket: "",
        ...extra,
    };
}

describe("beatForEvent", () => {
    it("turns a ticket's life into beats", () => {
        const kinds = [
            event("claimed", { ticket: "DEMO-5" }),
            event("coding", { attempt: 1, ticket: "DEMO-5" }),
            event("gates", { attempt: 1, ticket: "DEMO-5" }),
            event("failed", { attempt: 1, ticket: "DEMO-5", why: "test" }),
            event("passed", { attempt: 2, ticket: "DEMO-5" }),
            event("review", { ticket: "DEMO-5" }),
        ].map(item => beatForEvent(item)?.kind);
        expect(kinds).toEqual(["fetch", "code", "gates", "fail", "pass", "deliver"]);
    });

    it("sends each outcome to its own cubby", () => {
        expect(beatForEvent(event("built", { ticket: "A-1" }))?.outbox).toBe("built");
        expect(beatForEvent(event("needs_human", { ticket: "A-1" }))?.outbox).toBe("needs");
        expect(beatForEvent(event("review", { ticket: "A-1" }))?.outbox).toBe("review");
    });

    it("says which gate failed", () => {
        expect(beatForEvent(event("failed", { why: "smoke" }))?.says).toBe("smoke failed…");
    });

    it("shows nothing for lines that are only text", () => {
        expect(beatForEvent(event("note"))).toBeNull();
        expect(beatForEvent(event("routed"))).toBeNull();
    });
});

describe("truthBeat", () => {
    it("follows the session's ticket and phase", () => {
        const working = session({ attempt: 2, phase: "gates", ticket: "DEMO-5: Count" });
        expect(truthBeat(lane(), working, true)).toMatchObject({
            attempt: 2,
            kind: "gates",
            ticket: "DEMO-5",
        });
        expect(truthBeat(lane(), session({ ticket: "DEMO-5: Count" }), true).kind).toBe("code");
    });

    it("naps while the account rests, dozes when closed, leaves when clocked out", () => {
        expect(truthBeat(lane({ state: "resting" }), session(), true).kind).toBe("nap");
        expect(truthBeat(lane({ state: "stopped" }), session(), false).kind).toBe("closed");
        expect(truthBeat(lane(), session(), true).kind).toBe("idle");
        expect(truthBeat(lane({ isEnabled: false }), session(), true).kind).toBe("off");
    });
});

describe("Choreography", () => {
    it("plays beats in order, each for at least its minimum", () => {
        const choreography = new Choreography(IDLE, 0);
        choreography.push({ attempt: 0, kind: "fetch", ticket: "A-1" }, 0);
        choreography.push({ attempt: 1, kind: "code", ticket: "A-1" }, 0);
        expect(choreography.update(0)).toMatchObject({ beat: { kind: "fetch" }, isNew: true });
        expect(choreography.update(10).isNew).toBe(false);
        expect(choreography.update(MIN_BEAT_MS.fetch - 1).beat.kind).toBe("fetch");
        expect(choreography.update(MIN_BEAT_MS.fetch).beat.kind).toBe("code");
    });

    it("waits for the agent to finish walking", () => {
        const choreography = new Choreography(IDLE, 0);
        choreography.push({ attempt: 0, kind: "fetch", ticket: "A-1" }, 0);
        choreography.push({ attempt: 1, kind: "code", ticket: "A-1" }, 0);
        choreography.update(0);
        expect(choreography.update(MIN_BEAT_MS.fetch + 500, false).beat.kind).toBe("fetch");
        expect(choreography.update(MIN_BEAT_MS.fetch + 600, true).beat.kind).toBe("code");
    });

    it("snaps to the truth when it falls too far behind", () => {
        const choreography = new Choreography(IDLE, 0);
        choreography.setTruth({ attempt: 1, kind: "gates", ticket: "A-1" }, 0);
        choreography.push({ attempt: 0, kind: "fetch", ticket: "A-1" }, 0);
        choreography.update(0);
        choreography.push({ attempt: 1, kind: "code", ticket: "A-1" }, 100);
        const step = choreography.update(SNAP_AFTER_MS + 101, false);
        expect(step).toMatchObject({ beat: { kind: "gates" }, isNew: true, isSnap: true });
        expect(choreography.pending).toBe(0);
    });

    it("settles into the truth after a beat that ends on its own", () => {
        const choreography = new Choreography(IDLE, 0);
        choreography.push({ attempt: 0, kind: "deliver", outbox: "review", ticket: "A-1" }, 0);
        choreography.update(0);
        expect(choreography.update(MIN_BEAT_MS.deliver).beat.kind).toBe("idle");
    });

    it("lets the state settle before it leaves a steady beat", () => {
        const choreography = new Choreography(IDLE, 0);
        choreography.update(0);
        choreography.setTruth({ attempt: 1, kind: "code", ticket: "A-1" }, 100);
        expect(choreography.update(100 + SETTLE_MS - 1).beat.kind).toBe("idle");
        expect(choreography.update(100 + SETTLE_MS).beat.kind).toBe("code");
    });
});
