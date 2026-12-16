import { it, vi, expect, describe } from "vitest";

import type { AgentHooks } from "../../src/scene/agent";
import type { Lane, Session, EngineEvent, EngineState } from "../../src/api/types";

import { Agent } from "../../src/scene/agent";
import { seatLayout } from "../../src/scene/layout";
import { MAX_HURRY, beatForEvent } from "../../src/scene/choreography";

/* eslint-disable class-methods-use-this -- the fakes do nothing on purpose */
// The art needs a browser; these tests are about where the agent is and what it shows.
const { FakeArt } = vi.hoisted(() => {
    class FakeView {
        visible = true;

        zIndex = 0;

        rotation = 0;

        children: unknown[] = [];

        position = {
            x: 0,
            y: 0,
            set(x: number, y: number) {
                this.x = x;
                this.y = y;
            },
        };

        scale = { set: () => undefined };

        addChild(...children: unknown[]) {
            this.children.push(...children);
        }
    }
    class Fake {
        view = new FakeView();

        pose = "";

        shown: { idle?: string; phase?: string } = {};

        show(content: { idle?: string; phase?: string }) {
            this.shown = content;
        }

        setPose(pose: string) {
            this.pose = pose;
        }

        placeAt() {}

        say() {}

        setLamp() {}

        setMood() {}

        setName() {}

        tick() {}

        updateTimer() {}

        faceLeft() {}

        wobble() {}
    }
    return { FakeArt: Object.assign(Fake, { View: FakeView }) };
});
vi.mock("pixi.js", () => ({ Container: FakeArt.View }));
vi.mock("../../src/scene/bean", () => ({ Bean: FakeArt }));
vi.mock("../../src/scene/desk", () => ({ Desk: FakeArt }));
vi.mock("../../src/scene/effects", () => ({ Bubble: FakeArt }));
vi.mock("../../src/scene/room", () => ({ StickyNote: FakeArt }));

const FRAME_MS = 16;
const WALK_PIXELS_PER_SECOND = 300;
const LONGEST_STEP = (WALK_PIXELS_PER_SECOND * MAX_HURRY * FRAME_MS) / 1000 + 0.01;

const HOOKS = {
    burst: () => undefined,
    ringBell: () => undefined,
    room: { hideNote: () => undefined, notePosition: () => null },
    ticketInfo: () => ({ kind: "impl", summary: "" }),
} as unknown as AgentHooks;

type Moment = [at: number, kind: EngineEvent["kind"] | "", session: Partial<Session>];

/** One ticket as the engine reports it: each event, and the session's state from then on. */
function ticketStory(start: number, ticket: string): Moment[] {
    const working = { attempt: 1, ticket };
    return [
        [start, "claimed", { phase: "starting", ticket }],
        [start + 300, "coding", { ...working, phase: "coding" }],
        [start + 6300, "gates", { ...working, phase: "gates" }],
        [start + 7300, "passed", { ...working, phase: "gates" }],
        [start + 7600, "review", {}],
    ];
}

function play(story: Moment[], until: number, isStill = false) {
    const session = (extra: Partial<Session>): Session => ({
        attempt: 0,
        label: "claude",
        phase: "",
        slot: 1,
        ticket: "",
        workingSeconds: 0,
        ...extra,
    });
    const lane: Lane = {
        account: "claude",
        isEnabled: true,
        name: "claude",
        restSeconds: 0,
        sessions: [session({})],
        state: "waiting",
        takes: [],
        ticket: "",
    };
    const state = { isRunning: true, maxAttempts: 2 } as EngineState;
    const agent = new Agent(lane, session({}), HOOKS, 0);
    const { scale, seats } = seatLayout(4);
    agent.seat(seats[3], scale, 0, true);
    const home = { x: agent.view.position.x, y: agent.view.position.y };
    const moments = [...story];
    const frames = [];
    for (let now = 0; now <= until; now += FRAME_MS) {
        while (moments.length > 0 && moments[0][0] <= now) {
            const [, kind, extra] = moments.shift()!;
            agent.update(lane, session(extra), state, now);
            const beat = beatForEvent({
                attempt: 1,
                kind: kind || "note",
                lane: "claude",
                slot: 1,
                text: "",
                ticket: extra.ticket ?? "A-1",
                time: "",
                who: "claude",
            });
            if (beat) {
                agent.push(beat, now);
            }
        }
        const { x, y } = agent.view.position;
        agent.tick(now, FRAME_MS / 1000, isStill);
        const art = agent as unknown as {
            bean: InstanceType<typeof FakeArt>;
            desk: InstanceType<typeof FakeArt>;
        };
        const position = agent.view.position;
        frames.push({
            isAtHome: position.x === home.x && position.y === home.y,
            moved: Math.hypot(position.x - x, position.y - y),
            pose: art.bean.pose,
            screen: art.desk.shown.phase ?? art.desk.shown.idle ?? "",
        });
    }
    return frames;
}

describe("Agent", () => {
    const story = [0, 8000, 16000, 24000, 32000].flatMap((start, index) =>
        ticketStory(start, `A-${index + 1}`)
    );

    it("never jumps, even when tickets come faster than it can walk", () => {
        const frames = play(story, 60000);
        expect(Math.max(...frames.map(frame => frame.moved))).toBeLessThanOrEqual(LONGEST_STEP);
        expect(frames.at(-1)).toMatchObject({ isAtHome: true, screen: "☕ waiting for a ticket" });
    });

    it("only works, and only says so, at its desk", () => {
        const away = play(story, 60000).filter(frame => !frame.isAtHome);
        expect(away.length).toBeGreaterThan(0);
        expect(away.filter(frame => ["cheer", "clipboard", "type"].includes(frame.pose))).toEqual(
            []
        );
        expect(
            away.filter(frame => ["coding", "gates passed", "running gates"].includes(frame.screen))
        ).toEqual([]);
    });

    it("shows every step of one ticket in order", () => {
        const screens = play(ticketStory(0, "A-1"), 20000).map(frame => frame.screen);
        expect(screens.filter((screen, index) => screen !== screens[index - 1])).toEqual([
            "🚶 getting A-1",
            "📝 reading A-1",
            "coding",
            "running gates",
            "gates passed",
            "handing off",
            "☕ waiting for a ticket",
        ]);
    });

    it("shows the cheer and the handoff with reduced motion too", () => {
        const screens = play(ticketStory(0, "A-1"), 20000, true).map(frame => frame.screen);
        expect(screens).toContain("gates passed");
        expect(screens).toContain("handing off");
    });
});
