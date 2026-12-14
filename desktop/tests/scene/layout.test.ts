import { it, expect, describe } from "vitest";

import {
    WALK_Y,
    walkPath,
    SEAT_WIDTH,
    seatLayout,
    DESKS_LEFT,
    DESKS_RIGHT,
} from "../../src/scene/layout";

describe("seatLayout", () => {
    it("centres a few desks at full size", () => {
        const { scale, seats } = seatLayout(2);
        expect(scale).toBe(1);
        expect(seats[1].x - seats[0].x).toBe(SEAT_WIDTH);
        expect((seats[0].x + seats[1].x) / 2).toBe((DESKS_LEFT + DESKS_RIGHT) / 2);
    });

    it("shrinks many desks so they all fit", () => {
        const { scale, seats } = seatLayout(10);
        expect(scale).toBeLessThan(1);
        expect(seats[0].x).toBeGreaterThanOrEqual(DESKS_LEFT);
        expect(seats[9].x).toBeLessThanOrEqual(DESKS_RIGHT);
    });

    it("has no seats for no sessions", () => {
        expect(seatLayout(0).seats).toEqual([]);
    });
});

describe("walkPath", () => {
    it("goes up to the walkway, along it, and down", () => {
        expect(walkPath({ x: 400, y: 720 }, { x: 900, y: 720 })).toEqual([
            { x: 400, y: WALK_Y },
            { x: 900, y: WALK_Y },
            { x: 900, y: 720 },
        ]);
    });

    it("walks straight along the walkway when both ends are on it", () => {
        expect(walkPath({ x: 400, y: WALK_Y }, { x: 100, y: WALK_Y })).toEqual([
            { x: 100, y: WALK_Y },
        ]);
    });
});
