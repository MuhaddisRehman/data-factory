import { it, expect, describe } from "vitest";

import { retryDelay } from "../../src/api/event-stream";

describe("retryDelay", () => {
    it("doubles from the server's hint", () => {
        expect([0, 1, 2].map(attempt => retryDelay(attempt, 1000))).toEqual([1000, 2000, 4000]);
    });

    it("never waits longer than ten seconds", () => {
        expect(retryDelay(20, 1000)).toBe(10_000);
    });

    it("starts at half a second without a hint", () => {
        expect(retryDelay(0, null)).toBe(500);
    });
});
