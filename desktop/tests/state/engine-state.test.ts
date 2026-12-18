import { it, expect, describe } from "vitest";

import { eventOf, EMPTY_MODEL, applyMessage, FEED_LINES_KEPT } from "../../src/state/engine-state";

const STATE = {
    board: [],
    is_running: true,
    lanes: [
        {
            is_enabled: true,
            name: "claude",
            rest_seconds: 0,
            state: "working",
            takes: [],
            ticket: "DEMO-1: x",
        },
    ],
    log: ["first"],
    project: "demo",
};

function message(event: string, data: unknown) {
    return { data: JSON.stringify(data), event, id: "1" };
}

describe("applyMessage", () => {
    it("turns the engine's state into the app's names", () => {
        const next = applyMessage(EMPTY_MODEL, message("state", STATE));
        expect(next.state?.isRunning).toBe(true);
        expect(next.state?.lanes[0]).toMatchObject({
            isEnabled: true,
            name: "claude",
            state: "working",
        });
        expect(next.feed).toEqual([{ line: "first" }]);
    });

    it("keeps the feed when a state arrives without a log", () => {
        const withFeed = applyMessage(EMPTY_MODEL, message("state", STATE));
        const { log: _log, ...withoutLog } = STATE;
        expect(applyMessage(withFeed, message("state", withoutLog)).feed).toEqual([
            { line: "first" },
        ]);
    });

    it("adds each event line to the feed and caps it", () => {
        let next = EMPTY_MODEL;
        for (let index = 0; index < FEED_LINES_KEPT + 5; index += 1) {
            next = applyMessage(next, message("event", { line: `line ${index}` }));
        }
        expect(next.feed).toHaveLength(FEED_LINES_KEPT);
        expect(next.feed.at(-1)?.line).toBe(`line ${FEED_LINES_KEPT + 4}`);
    });

    it("gives a lane without sessions one session doing its ticket", () => {
        const lane = applyMessage(EMPTY_MODEL, message("state", STATE)).state?.lanes[0];
        expect(lane?.account).toBe("claude");
        expect(lane?.sessions).toEqual([
            {
                attempt: 0,
                label: "claude",
                phase: "starting",
                slot: 1,
                ticket: "DEMO-1: x",
                workingSeconds: 0,
            },
        ]);
    });

    it("keeps the engine's sessions", () => {
        const sessions = [
            {
                attempt: 2,
                label: "claude#1",
                phase: "gates",
                slot: 1,
                ticket: "DEMO-1: x",
                working_seconds: 42,
            },
            { label: "claude#2", slot: 2, ticket: "" },
        ];
        const withSessions = { ...STATE, lanes: [{ ...STATE.lanes[0], account: "max", sessions }] };
        const lane = applyMessage(EMPTY_MODEL, message("state", withSessions)).state?.lanes[0];
        expect(lane?.account).toBe("max");
        expect(lane?.sessions[0]).toMatchObject({ attempt: 2, phase: "gates", workingSeconds: 42 });
        expect(lane?.sessions[1]).toMatchObject({ label: "claude#2", phase: "", ticket: "" });
    });

    it("keeps the engine's parsed event with its line", () => {
        const parsed = { kind: "coding", lane: "claude", slot: 1, ticket: "DEMO-1", who: "claude" };
        const next = applyMessage(EMPTY_MODEL, message("event", { line: "x", parsed }));
        expect(next.feed).toEqual([{ event: parsed, line: "x" }]);
        expect(eventOf(message("event", { line: "x", parsed }))).toEqual(parsed);
        expect(eventOf(message("state", STATE))).toBeUndefined();
    });

    it("reads the shop's attempt limit", () => {
        const next = applyMessage(EMPTY_MODEL, message("state", { ...STATE, max_attempts: 3 }));
        expect(next.state?.maxAttempts).toBe(3);
        expect(applyMessage(EMPTY_MODEL, message("state", STATE)).state?.maxAttempts).toBe(2);
    });

    it("ignores events it does not know", () => {
        expect(applyMessage(EMPTY_MODEL, message("chat", {}))).toBe(EMPTY_MODEL);
    });
});
