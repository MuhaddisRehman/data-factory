/** Body colours from the approved web preview (tools/factory/app_ui/web/workshop/sprites.js). */
const LANE_COLOURS: Record<string, number> = {
    antigravity: 0xf7d06c,
    claude: 0xf6a98a,
    codex: 0x8ec8ff,
    gemini: 0xc6aaf6,
};

const FALLBACK_COLOURS = [0x9be3b5, 0xf4b6d2, 0xb8d8a8, 0xf2c38b];

/** A lane's body colour; unknown lanes get a stable colour from their name. */
export function laneColour(name: string): number {
    if (LANE_COLOURS[name] !== undefined) {
        return LANE_COLOURS[name];
    }
    let hash = 0;
    for (const character of name) {
        hash = (hash * 31 + character.charCodeAt(0)) >>> 0;
    }
    return FALLBACK_COLOURS[hash % FALLBACK_COLOURS.length];
}

export function cssColour(colour: number): string {
    return `#${colour.toString(16).padStart(6, "0")}`;
}
