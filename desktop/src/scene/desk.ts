/**
 * A session's desk: lamp, laptop, mug, and the status screen on its front panel that says what the
 * session is doing (ticket, phase, time on the ticket, attempts used).
 */

import { Text, Graphics, Container } from "pixi.js";

import type { Point } from "./layout";

import { INK, textStyle } from "./room";

const DESK_ART = `<svg xmlns="http://www.w3.org/2000/svg">
  <ellipse fill="#8a5a34" stroke="#3b2f3a" stroke-width="2.5" cx="30" cy="72" rx="16" ry="5"/>
  <path fill="none" stroke="#3b2f3a" stroke-width="4" stroke-linecap="round" d="M30 70 L22 38 L44 20"/>
  <path fill="#ff9f7a" stroke="#3b2f3a" stroke-width="2.5" stroke-linejoin="round" d="M38 12 L62 24 L52 36 Z"/>
  <path fill="#9aa7bd" stroke="#3b2f3a" stroke-width="2.5" stroke-linejoin="round" d="M176 22 L222 14 L226 66 L180 70 Z"/>
  <circle fill="#ffd25e" cx="201" cy="41" r="7"/>
  <path fill="#c9d1de" stroke="#3b2f3a" stroke-width="2.5" stroke-linejoin="round" d="M158 70 L230 64 L236 72 L162 78 Z"/>
  <path fill="#ffffff" stroke="#3b2f3a" stroke-width="2.5" d="M70 52 h18 v18 q0 4 -4 4 h-10 q-4 0 -4 -4 Z"/>
  <path fill="none" stroke="#3b2f3a" stroke-width="2.5" d="M88 56 q8 0 8 7 q0 7 -8 7"/>
  <path fill="#c58a55" stroke="#3b2f3a" stroke-width="3" stroke-linejoin="round" d="M4 74 H236 L232 92 H8 Z"/>
  <rect fill="#a87b54" stroke="#3b2f3a" stroke-width="3" x="10" y="92" width="220" height="100" rx="6"/>
  <rect fill="#8a5a34" stroke="#3b2f3a" stroke-width="2.5" x="14" y="186" width="16" height="12" rx="3"/>
  <rect fill="#8a5a34" stroke="#3b2f3a" stroke-width="2.5" x="210" y="186" width="16" height="12" rx="3"/>
</svg>`;
const DESK_TOP_Y = 74; // the desk top in DESK_ART
const SEATED_LAYER = 200;
const KEY_FONT_SIZE = 17;
const IDLE_FONT_SIZE = 14;
const SCREEN = { height: 78, width: 188, x: 26, y: 100 };
const TONES = { bad: 0xff8f8f, good: 0x8fe3a5, plain: 0xe8f1ff, warn: 0xffd27a } as const;

export type Tone = keyof typeof TONES;

export interface ScreenContent {
    /** One-line message for a desk with no ticket ("waiting for a ticket"). */
    idle?: string;
    ticket?: string;
    phase?: string;
    tone?: Tone;
    seconds?: number;
    attempt?: number;
    maxAttempts?: number;
    results?: ("bad" | "good")[];
}

export function clockText(totalSeconds: number): string {
    const seconds = Math.max(0, Math.round(totalSeconds));
    return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
}

export class Desk {
    /** Drawn in front of the seated agent. */
    readonly view = new Container();

    private readonly screen = new Graphics();

    private readonly lineOne = new Text({ style: textStyle(17, TONES.plain, "700"), text: "" });

    private readonly timer = new Text({ style: textStyle(15, TONES.plain, "500"), text: "" });

    private readonly lineTwo = new Text({ style: textStyle(16, TONES.plain, "600"), text: "" });

    private readonly dots = new Graphics();

    private readonly bulb = new Graphics();

    private readonly nameTag = new Text({ style: textStyle(18, INK, "700"), text: "" });

    private content: ScreenContent = {};

    constructor() {
        const art = new Graphics().svg(DESK_ART);
        this.view.addChild(art, this.bulb, this.screen, this.lineOne, this.timer);
        this.view.addChild(this.lineTwo, this.dots, this.nameTag);
        this.view.pivot.set(120, DESK_TOP_Y);
        this.lineOne.position.set(SCREEN.x + 10, SCREEN.y + 6);
        this.timer.anchor.set(1, 0);
        this.timer.position.set(SCREEN.x + SCREEN.width - 10, SCREEN.y + 8);
        this.lineTwo.position.set(SCREEN.x + 10, SCREEN.y + 30);
        this.dots.position.set(SCREEN.x + 10, SCREEN.y + 62);
        this.nameTag.anchor.set(0.5, 0);
        this.nameTag.position.set(120, 204);
        this.screen.roundRect(SCREEN.x, SCREEN.y, SCREEN.width, SCREEN.height, 8).fill(0x2c2f45);
        this.screen.stroke({ color: INK, width: 2.5 });
    }

    placeAt(seat: Point, scale: number): void {
        this.view.position.set(seat.x, seat.y);
        this.view.scale.set(scale);
        this.view.zIndex = seat.y + SEATED_LAYER; // in front of its seated agent
    }

    setName(name: string): void {
        this.nameTag.text = name;
    }

    setLamp(isOn: boolean): void {
        this.bulb
            .clear()
            .ellipse(54, 32, 6, 4)
            .fill(isOn ? 0xfff3a8 : 0x6b6b6b);
    }

    show(content: ScreenContent): void {
        this.content = content;
        if (content.idle !== undefined) {
            this.lineOne.text = content.idle;
            this.lineOne.style.fill = TONES.plain;
            this.lineOne.style.fontSize = IDLE_FONT_SIZE;
            this.timer.text = "";
            this.lineTwo.text = "";
            this.dots.clear();
            return;
        }
        this.lineOne.text = content.ticket ?? "";
        this.lineOne.style.fontSize = KEY_FONT_SIZE;
        this.lineTwo.text = content.phase ?? "";
        this.lineTwo.style.fill = TONES[content.tone ?? "plain"];
        this.updateTimer(content.seconds ?? 0);
        this.dots.clear();
        const total = Math.max(content.maxAttempts ?? 2, content.attempt ?? 0);
        for (let index = 0; index < total; index += 1) {
            const result = content.results?.[index];
            let colour = 0x4a4e6a;
            if (result) {
                colour = result === "good" ? TONES.good : TONES.bad;
            } else if (index + 1 === content.attempt) {
                colour = TONES.warn;
            }
            this.dots.circle(index * 20 + 6, 6, 6).fill(colour);
        }
    }

    /** The screen's timer, ticking between engine updates. */
    updateTimer(seconds: number): void {
        if (this.content.idle === undefined) {
            this.timer.text = `⏱ ${clockText(seconds)}`;
        }
    }
}
