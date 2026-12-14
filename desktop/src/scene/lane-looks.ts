/** Each lane's look, from the approved web preview (tools/factory/app_ui/web/workshop/sprites.js). */
const LANE_COLOURS: Record<string, number> = {
    antigravity: 0xf7d06c,
    claude: 0xf6a98a,
    codex: 0x8ec8ff,
    gemini: 0xc6aaf6,
};

const LANE_ACCESSORIES: Record<string, string> = {
    antigravity: "propeller",
    claude: "star",
    codex: "cap",
    gemini: "sparkles",
};

const FALLBACK_COLOURS = [0x9be3b5, 0xf4b6d2, 0xb8d8a8, 0xf2c38b];
const FALLBACK_ACCESSORIES = ["leaf", "bow", "beanie"];

/** The known tool in a lane's name ("sim-claude" and "claude-2" are claude), if any. */
function knownTool(name: string): string | undefined {
    return Object.keys(LANE_COLOURS).find(tool => name.split(/[^a-z]+/).includes(tool));
}

function hashName(name: string): number {
    let hash = 0;
    for (const character of name) {
        hash = (hash * 31 + character.charCodeAt(0)) >>> 0;
    }
    return hash;
}

/** A lane's body colour; unknown lanes get a stable colour from their name. */
export function laneColour(name: string): number {
    const tool = knownTool(name);
    return tool ? LANE_COLOURS[tool] : FALLBACK_COLOURS[hashName(name) % FALLBACK_COLOURS.length];
}

/** The little thing on a lane's head: claude's star, codex's cap, and so on. */
export function accessoryOf(name: string): string {
    const tool = knownTool(name);
    if (tool) {
        return LANE_ACCESSORIES[tool];
    }
    return FALLBACK_ACCESSORIES[hashName(name) % FALLBACK_ACCESSORIES.length];
}

export function cssColour(colour: number): string {
    return `#${colour.toString(16).padStart(6, "0")}`;
}
