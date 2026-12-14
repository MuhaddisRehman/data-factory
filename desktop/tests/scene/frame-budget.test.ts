import { it, expect, describe } from "vitest";

import { laneColour } from "../../src/scene/lane-looks";
import { FrameBudget, SAMPLE_FRAMES } from "../../src/scene/frame-budget";

function feed(budget: FrameBudget, milliseconds: number): boolean[] {
    return Array.from({ length: SAMPLE_FRAMES + 10 }, () => budget.add(milliseconds));
}

describe("FrameBudget", () => {
    it("asks for low power once when frames are slow", () => {
        expect(feed(new FrameBudget(), 40).filter(Boolean)).toHaveLength(1);
    });

    it("stays at full power when frames are fast", () => {
        expect(feed(new FrameBudget(), 16).some(Boolean)).toBe(false);
    });
});

describe("laneColour", () => {
    it("uses the preview's colour for known lanes and a stable one for others", () => {
        expect(laneColour("claude")).toBe(0xf6a98a);
        expect(laneColour("sim-codex")).toBe(laneColour("codex"));
        expect(laneColour("my-local-model")).toBe(laneColour("my-local-model"));
    });
});
