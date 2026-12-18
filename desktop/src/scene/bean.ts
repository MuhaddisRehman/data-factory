/**
 * The bean agent, drawn from the approved preview rig (tools/factory/app_ui/web/workshop/sprites.js)
 * with Pixi's SVG reader. One rig serves every lane: the body colour and the accessory come from
 * the lane. A mood picks which face parts show; a pose moves the arms and props.
 *
 * Every art detail lives here, behind `Bean`, so a different art style replaces this file only.
 */

import { Text, Graphics, Container } from "pixi.js";

import { laneColour, accessoryOf } from "./lane-looks";

export type Mood = "focused" | "happy" | "proud" | "sad" | "sleepy" | "worried" | "yawn";
export type Pose = "carry" | "cheer" | "clipboard" | "idle" | "sleep" | "stretch" | "type" | "walk";

const INK = "#3b2f3a";
/** The rig's feet touch this point of its SVG coordinates. */
const FOOT_X = 50;
const FOOT_Y = 112;
const BLINK_EVERY_SECONDS = 4.2;
const BLINK_SECONDS = 0.12;
const DEGREES = Math.PI / 180;

function hex(colour: number): string {
    return `#${colour.toString(16).padStart(6, "0")}`;
}

/** The colour a little darker, for the feet. */
function shade(colour: number): string {
    const channel = (shift: number) => Math.round(((colour >> shift) & 0xff) * 0.8);
    return hex((channel(16) << 16) | (channel(8) << 8) | channel(0));
}

function svg(body: string): Graphics {
    return new Graphics().svg(`<svg xmlns="http://www.w3.org/2000/svg">${body}</svg>`);
}

const LINE = `fill="none" stroke="${INK}" stroke-width="3.6" stroke-linecap="round"`;
const THIN = `fill="none" stroke="${INK}" stroke-width="3" stroke-linecap="round"`;
const OUTLINE = (fill: string, width = 2.5) =>
    `fill="${fill}" stroke="${INK}" stroke-width="${width}" stroke-linejoin="round"`;

const ACCESSORIES: Record<string, string> = {
    beanie: `<path ${OUTLINE("#ff7b7b")} d="M20 27 C18 -2 82 -2 80 27 Q50 21 20 27Z"/>
        <path ${OUTLINE("#fff3dc")} d="M19 22 Q50 15 81 22 L81 29 Q50 23 19 29Z"/>
        <circle ${OUTLINE("#fff3dc")} cx="50" cy="-2" r="7"/>`,
    bow: `<path ${OUTLINE("#ff9fbf")} d="M50 12 L32 2 Q28 14 32 22 Z"/>
        <path ${OUTLINE("#ff9fbf")} d="M50 12 L68 2 Q72 14 68 22 Z"/>
        <circle ${OUTLINE("#ff7aa5")} cx="50" cy="12" r="5"/>`,
    cap: `<path ${OUTLINE("#4f7fd6")} d="M22 25 C22 2 78 2 78 25 Q50 19 22 25Z"/>
        <path ${OUTLINE("#34589e")} d="M70 22 Q92 18 99 27 Q84 31 70 27Z"/>
        <circle ${OUTLINE("#34589e")} cx="50" cy="5" r="3.5"/>`,
    leaf: `<path ${THIN} d="M50 8 Q50 -2 54 -8"/>
        <path ${OUTLINE("#8fd19e")} d="M54 -8 C62 -22 82 -20 84 -14 C78 -4 62 -2 54 -8Z"/>`,
    propeller: `<path ${THIN} d="M50 8 L50 -6"/>
        <ellipse ${OUTLINE("#ff7b7b")} cx="36" cy="-8" rx="14" ry="4"/>
        <ellipse ${OUTLINE("#5fd0c4")} cx="64" cy="-8" rx="14" ry="4"/>
        <circle ${OUTLINE("#ffd25e")} cx="50" cy="-8" r="4"/>`,
    sparkles: `<path ${OUTLINE("#fff3a8", 2.2)} d="M24 -16 Q25.8 -7.8 34 -6 Q25.8 -4.2 24 4 Q22.2 -4.2 14 -6 Q22.2 -7.8 24 -16Z"/>
        <path ${OUTLINE("#fff3a8", 2.2)} d="M79 -21 Q80.3 -15.3 86 -14 Q80.3 -12.7 79 -7 Q77.7 -12.7 72 -14 Q77.7 -15.3 79 -21Z"/>`,
    star: `<path ${THIN} d="M50 8 Q46 -4 51 -13"/>
        <path ${OUTLINE("#ffd25e")} d="M51 -32 L54.2 -25.4 L61.5 -24.4 L56.2 -19.3 L57.5 -12.1 L51 -15.5 L44.5 -12.1 L45.8 -19.3 L40.5 -24.4 L47.8 -25.4 Z"/>`,
};

/** Face parts by name; a mood shows some of them. */
const FACE: Record<string, string> = {
    blush: `<ellipse fill="#ff8fa3" fill-opacity="0.55" cx="24" cy="66" rx="7" ry="4"/>
        <ellipse fill="#ff8fa3" fill-opacity="0.55" cx="76" cy="66" rx="7" ry="4"/>`,
    browsFocused: `<path ${THIN} d="M28 41 L42 44"/><path ${THIN} d="M72 41 L58 44"/>`,
    browsWorried: `<path ${THIN} d="M27 44 Q34 42 42 37"/><path ${THIN} d="M73 44 Q66 42 58 37"/>`,
    eyesClosed: `<path ${LINE} d="M28 53 Q35 60 42 53"/><path ${LINE} d="M58 53 Q65 60 72 53"/>`,
    eyesFocused: `<path fill="${INK}" d="M27.5 53 Q27.5 60.5 35 60.5 Q42.5 60.5 42.5 53 Z"/>
        <path fill="${INK}" d="M57.5 53 Q57.5 60.5 65 60.5 Q72.5 60.5 72.5 53 Z"/>`,
    eyesHappy: `<path ${LINE} d="M28 57 Q35 46 42 57"/><path ${LINE} d="M58 57 Q65 46 72 57"/>`,
    frown: `<path ${LINE} d="M43 72 Q50 65 57 72"/>`,
    grin: `<path fill="${INK}" d="M40 65 Q50 81 60 65 Z"/><ellipse fill="#ff7b93" cx="50" cy="73" rx="5" ry="3"/>`,
    mouthFlat: `<path ${LINE} d="M45 69 L55 69"/>`,
    mouthO: `<ellipse fill="${INK}" cx="50" cy="70" rx="3.5" ry="4"/>`,
    smile: `<path ${LINE} d="M43 67 Q50 74 57 67"/>`,
    sweat: `<path fill="#a8dcff" stroke="${INK}" stroke-width="2" d="M86 24 C86 24 79 33 79 38 Q79 45 86 45 Q93 45 93 38 C93 33 86 24 86 24Z"/>`,
    tear: `<path fill="#a8dcff" stroke="${INK}" stroke-width="2" d="M33 63 C33 63 29 69 29 72 Q29 76 33 76 Q37 76 37 72 C37 69 33 63 33 63Z"/>`,
    wobble: `<path ${LINE} d="M41 70 Q43.25 67 45.5 70 Q47.75 73 50 70 Q52.25 67 54.5 70 Q56.75 73 59 70"/>`,
    yawn: `<ellipse fill="${INK}" cx="50" cy="71" rx="6" ry="8"/>`,
};

const MOOD_PARTS: Record<Mood, string[]> = {
    focused: ["eyesFocused", "browsFocused", "mouthFlat"],
    happy: ["eyesOpen", "blush", "smile"],
    proud: ["eyesHappy", "blush", "grin"],
    sad: ["eyesOpen", "browsWorried", "frown", "tear"],
    sleepy: ["eyesClosed", "blush", "mouthO"],
    worried: ["eyesOpen", "browsWorried", "wobble", "sweat"],
    yawn: ["eyesClosed", "blush", "yawn"],
};

const EYES_OPEN = `<circle fill="${INK}" cx="35" cy="54" r="7.5"/><circle fill="${INK}" cx="65" cy="54" r="7.5"/>
    <circle fill="#fff" cx="37.6" cy="51" r="2.7"/><circle fill="#fff" cx="67.6" cy="51" r="2.7"/>
    <circle fill="#fff" cx="33" cy="57" r="1.2"/><circle fill="#fff" cx="63" cy="57" r="1.2"/>`;

const CLIPBOARD = `<rect ${OUTLINE("#c58a55")} x="28" y="62" width="44" height="46" rx="5"/>
    <rect fill="#fff" stroke="${INK}" stroke-width="1.5" x="33" y="69" width="34" height="34" rx="2"/>
    <rect fill="#9aa0b0" stroke="${INK}" stroke-width="2" x="41" y="58" width="18" height="8" rx="3"/>
    <path stroke="#c9c3cf" stroke-width="3" stroke-linecap="round" d="M38 77 H62 M38 87 H62 M38 97 H62"/>`;

/** Each pose's arm placement: [x, y, degrees] for the left arm; the right arm mirrors it. */
const ARMS: Record<Pose, [number, number, number]> = {
    carry: [16, -10, -40],
    cheer: [-4, -30, -150],
    clipboard: [18, 6, -20],
    idle: [0, 0, 0],
    sleep: [0, 0, 0],
    stretch: [-2, -26, -160],
    type: [14, -2, -35],
    walk: [0, 0, 0],
};

const ZZZ_STYLE = {
    fill: INK,
    fontFamily: "system-ui, sans-serif",
    fontSize: 22,
    fontWeight: "700",
} as const;

export class Bean {
    readonly view = new Container();

    private readonly squash = new Container();

    private readonly flip = new Container();

    private readonly parts = new Map<string, Graphics>();

    private readonly armLeft: Graphics;

    private readonly armRight: Graphics;

    private readonly clipboard = svg(CLIPBOARD);

    private readonly zzz = new Text({ style: ZZZ_STYLE, text: "z Z" });

    private mood: Mood = "happy";

    private pose: Pose = "idle";

    private clock = Math.random() * 10;

    private wobbleLeft = 0;

    constructor(lane: string) {
        const body = laneColour(lane);
        const flesh = hex(body);
        this.view.addChild(
            svg(`<ellipse fill="${INK}" fill-opacity="0.18" cx="50" cy="113" rx="30" ry="6"/>`)
        );
        this.view.addChild(this.squash);
        this.squash.addChild(this.flip);
        this.squash.pivot.set(FOOT_X, FOOT_Y);
        this.flip.pivot.set(FOOT_X, 0);
        this.flip.x = FOOT_X;
        this.squash.position.set(FOOT_X, FOOT_Y);
        this.view.pivot.set(FOOT_X, FOOT_Y);

        const feet = `<ellipse ${OUTLINE(shade(body), 3)} cx="35" cy="107" rx="12" ry="7"/>
            <ellipse ${OUTLINE(shade(body), 3)} cx="65" cy="107" rx="12" ry="7"/>`;
        const bean = `<path ${OUTLINE(flesh, 3)} d="M50 6 C80 6 92 36 91 66 C90 96 74 110 50 110 C26 110 10 96 9 66 C8 36 20 6 50 6Z"/>
            <ellipse fill="#fff" fill-opacity="0.3" cx="50" cy="84" rx="25" ry="19"/>
            <ellipse fill="#fff" fill-opacity="0.65" cx="30" cy="27" rx="10" ry="5.5"/>`;
        this.flip.addChild(svg(feet), svg(bean), svg(ACCESSORIES[accessoryOf(lane)] ?? ""));
        this.parts.set("eyesOpen", svg(EYES_OPEN));
        for (const [name, art] of Object.entries(FACE)) {
            this.parts.set(name, svg(art));
        }
        for (const [name, part] of this.parts) {
            if (name === "eyesOpen") {
                part.pivot.set(50, 54);
                part.position.set(50, 54);
            }
            this.flip.addChild(part);
        }
        this.flip.addChild(this.clipboard);
        this.armLeft = svg(`<ellipse ${OUTLINE(flesh, 3)} cx="11" cy="74" rx="8" ry="12"/>`);
        this.armRight = svg(`<ellipse ${OUTLINE(flesh, 3)} cx="89" cy="74" rx="8" ry="12"/>`);
        this.armLeft.pivot.set(11, 65.6);
        this.armRight.pivot.set(89, 65.6);
        this.flip.addChild(this.armLeft, this.armRight);
        this.zzz.position.set(78, -10);
        this.view.addChild(this.zzz);
        this.setMood("happy");
        this.setPose("idle");
    }

    setMood(mood: Mood): void {
        this.mood = mood;
        const shown = new Set(MOOD_PARTS[mood]);
        for (const [name, part] of this.parts) {
            part.visible = shown.has(name);
        }
    }

    setPose(pose: Pose): void {
        this.pose = pose;
        this.clipboard.visible = pose === "clipboard";
        this.zzz.visible = pose === "sleep";
    }

    get currentMood(): Mood {
        return this.mood;
    }

    faceLeft(isLeft: boolean): void {
        this.flip.scale.x = isLeft ? -1 : 1;
    }

    wobble(): void {
        this.wobbleLeft = 0.9;
    }

    /** Moves the face, arms and body for this frame. `isStill` skips the motion (reduced motion). */
    tick(deltaSeconds: number, isStill: boolean): void {
        this.clock += deltaSeconds;
        const time = this.clock;
        const [armX, armY, degrees] = ARMS[this.pose];
        let swing = 0;
        let hop = 0;
        let stretchY = 1;
        let tilt = 0;
        if (!isStill) {
            if (this.pose === "walk") {
                swing = Math.sin(time * 18) * 22;
                hop = Math.abs(Math.sin(time * 9)) * 7;
            } else if (this.pose === "type") {
                swing = Math.sin(time * 26) * 10;
            } else if (this.pose === "cheer") {
                hop = Math.abs(Math.sin(time * 6)) * 12;
            } else if (this.pose === "sleep") {
                stretchY = 1 + Math.sin(time * 1.4) * 0.03;
            } else {
                stretchY = 1 + Math.sin(time * 2) * 0.012;
            }
            if (this.wobbleLeft > 0) {
                this.wobbleLeft = Math.max(0, this.wobbleLeft - deltaSeconds);
                tilt = Math.sin(this.wobbleLeft * 28) * 8;
            }
        }
        if (this.pose === "sleep") {
            tilt -= 14;
        }
        this.armLeft.position.set(11 + armX, 65.6 + armY);
        this.armRight.position.set(89 - armX, 65.6 + armY);
        this.armLeft.rotation = (degrees + swing) * DEGREES;
        this.armRight.rotation = (-degrees + (this.pose === "walk" ? swing : -swing)) * DEGREES;
        this.squash.y = FOOT_Y - hop;
        this.squash.scale.set(1 / Math.sqrt(stretchY), stretchY);
        this.squash.rotation = tilt * DEGREES;
        const isBlinking = !isStill && time % BLINK_EVERY_SECONDS < BLINK_SECONDS;
        this.parts.get("eyesOpen")?.scale.set(1, isBlinking ? 0.1 : 1);
        this.zzz.alpha = 0.5 + Math.sin(time * 2) * 0.4;
    }
}
