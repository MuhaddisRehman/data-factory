import { it, expect, describe } from "vitest";

import type { Lane, Session } from "../../src/api/types";

import { describeSession } from "../../src/state/describe";

function session(extra: Partial<Session> = {}): Session {
    return {
        attempt: 0,
        label: "codex#2",
        phase: "",
        slot: 2,
        ticket: "",
        workingSeconds: 0,
        ...extra,
    };
}

function lane(extra: Partial<Lane> = {}): Lane {
    return {
        account: "codex",
        isEnabled: true,
        name: "codex",
        restSeconds: 0,
        sessions: [session({ label: "codex#1", slot: 1 }), session()],
        state: "waiting",
        takes: [],
        ticket: "",
        ...extra,
    };
}

describe("describeSession", () => {
    it("says what a working session does, with its attempt", () => {
        const working = session({ attempt: 2, phase: "gates", ticket: "DEMO-5: Count" });
        expect(describeSession(lane(), working, 2, true)).toBe(
            "codex 2, running gates on DEMO-5, attempt 2 of 2"
        );
        const coding = session({ attempt: 1, phase: "coding", ticket: "DEMO-5: Count" });
        expect(describeSession(lane(), coding, 2, true)).toBe(
            "codex 2, coding DEMO-5, attempt 1 of 2"
        );
    });

    it("names a lane's only session after the lane", () => {
        const only = lane({ sessions: [session({ label: "codex", slot: 1 })] });
        expect(describeSession(only, only.sessions[0], 2, true)).toBe(
            "codex, waiting for a ticket"
        );
    });

    it("says when a session rests, is clocked out, or the shop is closed", () => {
        const resting = lane({ restSeconds: 125, state: "resting" });
        expect(describeSession(resting, session(), 2, true)).toBe(
            "codex 2, resting, back in 3 min"
        );
        expect(describeSession(lane({ isEnabled: false }), session(), 2, true)).toBe(
            "codex 2, clocked out"
        );
        expect(describeSession(lane(), session(), 2, false)).toBe("codex 2, shop closed");
    });
});
