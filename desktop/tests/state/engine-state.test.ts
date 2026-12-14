import { it, expect, describe } from "vitest";

import { EMPTY_MODEL, applyMessage, FEED_LINES_KEPT } from "../../src/state/engine-state";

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
        expect(next.feed).toEqual(["first"]);
    });

    it("keeps the feed when a state arrives without a log", () => {
        const withFeed = applyMessage(EMPTY_MODEL, message("state", STATE));
        const { log: _log, ...withoutLog } = STATE;
        expect(applyMessage(withFeed, message("state", withoutLog)).feed).toEqual(["first"]);
    });

    it("adds each event line to the feed and caps it", () => {
        let next = EMPTY_MODEL;
        for (let index = 0; index < FEED_LINES_KEPT + 5; index += 1) {
            next = applyMessage(next, message("event", { line: `line ${index}` }));
        }
        expect(next.feed).toHaveLength(FEED_LINES_KEPT);
        expect(next.feed.at(-1)).toBe(`line ${FEED_LINES_KEPT + 4}`);
    });

    it("gives a lane without sessions one session doing its ticket", () => {
        const lane = applyMessage(EMPTY_MODEL, message("state", STATE)).state?.lanes[0];
        expect(lane?.account).toBe("claude");
        expect(lane?.sessions).toEqual([{ label: "claude", slot: 1, ticket: "DEMO-1: x" }]);
    });

    it("keeps the engine's sessions", () => {
        const sessions = [
            { label: "claude#1", slot: 1, ticket: "DEMO-1: x" },
            { label: "claude#2", slot: 2, ticket: "" },
        ];
        const withSessions = { ...STATE, lanes: [{ ...STATE.lanes[0], account: "max", sessions }] };
        const lane = applyMessage(EMPTY_MODEL, message("state", withSessions)).state?.lanes[0];
        expect(lane?.account).toBe("max");
        expect(lane?.sessions).toEqual(sessions);
    });

    it("ignores events it does not know", () => {
        expect(applyMessage(EMPTY_MODEL, message("chat", {}))).toBe(EMPTY_MODEL);
    });
});
