/**
 * Short-lived things: speech bubbles, bursts of hearts and stars, and the handoff thread that
 * links an agent who left unfinished work to the one who continues it.
 */

import { Text, Graphics, Container } from "pixi.js";

import type { Point } from "./layout";

import { INK, textStyle } from "./room";

const BUBBLE_SECONDS = 2.8;
const BUBBLE_FADE_SECONDS = 0.3;
const BUBBLE_MAX_WIDTH = 260;
const PARTICLE_SECONDS = 1.4;
const GRAVITY = 260;
const THREAD_SECONDS = 4;
const THREAD_FADE_SECONDS = 0.6;
const THREAD_LIFT = 150;
const THREAD_DOTS = 28;
const PARTICLE_COLOURS = [0xff6b8b, 0xffd25e, 0x8ec8ff, 0x9fd8a4, 0xc6aaf6];
export const TONE_COLOURS = { bad: 0xffd9d2, good: 0xd8f5dd, plain: 0xffffff, warn: 0xfff0c9 };

export type BubbleTone = keyof typeof TONE_COLOURS;

/** A speech bubble over an agent's head. */
export class Bubble {
    readonly view = new Container();

    private readonly back = new Graphics();

    private readonly label = new Text({
        style: { ...textStyle(18), wordWrap: true, wordWrapWidth: BUBBLE_MAX_WIDTH },
        text: "",
    });

    private left = 0;

    constructor() {
        this.view.addChild(this.back, this.label);
        this.view.visible = false;
    }

    say(text: string, tone: BubbleTone = "plain"): void {
        this.label.text = text;
        const width = this.label.width + 28;
        const height = this.label.height + 18;
        this.label.position.set(-width / 2 + 14, -height - 14 + 9);
        this.back
            .clear()
            .roundRect(-width / 2, -height - 14, width, height, 14)
            .fill(TONE_COLOURS[tone])
            .stroke({ color: INK, width: 2.5 })
            .poly([-10, -15, 10, -15, 0, -2])
            .fill(TONE_COLOURS[tone])
            .stroke({ color: INK, width: 2.5 });
        this.left = BUBBLE_SECONDS;
        this.view.visible = true;
        this.view.alpha = 1;
    }

    tick(deltaSeconds: number): void {
        if (this.left <= 0) {
            return;
        }
        this.left -= deltaSeconds;
        this.view.alpha = Math.min(1, Math.max(0, this.left / BUBBLE_FADE_SECONDS));
        this.view.visible = this.left > 0;
    }
}

interface Particle {
    view: Graphics;
    velocityX: number;
    velocityY: number;
    spin: number;
    left: number;
}

/** Hearts and stars that pop up and fall, when gates pass. */
export class Particles {
    readonly view = new Container();

    private readonly live: Particle[] = [];

    burst(at: Point, count = 10): void {
        for (let index = 0; index < count; index += 1) {
            const colour = PARTICLE_COLOURS[index % PARTICLE_COLOURS.length];
            const view = new Graphics();
            if (index % 2 === 0) {
                view.star(0, 0, 5, 11, 5).fill(colour).stroke({ color: INK, width: 1.5 });
            } else {
                view.circle(-4, -2, 5)
                    .circle(4, -2, 5)
                    .poly([-9, 0, 9, 0, 0, 10])
                    .fill(colour)
                    .stroke({ color: INK, width: 1 });
            }
            view.position.set(at.x, at.y);
            this.view.addChild(view);
            const angle = -Math.PI / 2 + (Math.random() - 0.5) * 2.2;
            const speed = 160 + Math.random() * 140;
            this.live.push({
                left: PARTICLE_SECONDS + Math.random() * 0.4,
                spin: (Math.random() - 0.5) * 8,
                velocityX: Math.cos(angle) * speed,
                velocityY: Math.sin(angle) * speed,
                view,
            });
        }
    }

    tick(deltaSeconds: number): void {
        for (let index = this.live.length - 1; index >= 0; index -= 1) {
            const particle = this.live[index];
            particle.left -= deltaSeconds;
            if (particle.left <= 0) {
                particle.view.destroy();
                this.live.splice(index, 1);
            } else {
                particle.velocityY += GRAVITY * deltaSeconds;
                particle.view.x += particle.velocityX * deltaSeconds;
                particle.view.y += particle.velocityY * deltaSeconds;
                particle.view.rotation += particle.spin * deltaSeconds;
                particle.view.alpha = Math.min(1, particle.left / 0.4);
            }
        }
    }
}

/** A dotted amber thread with a tag, from one agent to another; both ends follow the agents. */
export class Thread {
    readonly view = new Container();

    private readonly line = new Graphics();

    private readonly tag = new Container();

    private readonly tagText = new Text({ style: textStyle(16), text: "" });

    private readonly tagBack = new Graphics();

    private left = 0;

    constructor() {
        this.tag.addChild(this.tagBack, this.tagText);
        this.view.addChild(this.line, this.tag);
        this.view.visible = false;
    }

    start(text: string): void {
        this.tagText.text = text;
        const width = this.tagText.width + 20;
        this.tagBack
            .clear()
            .roundRect(-width / 2, -16, width, 32, 16)
            .fill(0xfff0c9)
            .stroke({ color: 0xe8a33d, width: 2.5 });
        this.tagText.position.set(-width / 2 + 10, -11);
        this.left = THREAD_SECONDS + THREAD_FADE_SECONDS;
        this.view.visible = true;
    }

    /** Redraws between the two ends; call every frame while it shows. */
    tick(deltaSeconds: number, from: Point, to: Point): void {
        if (this.left <= 0) {
            return;
        }
        this.left -= deltaSeconds;
        this.view.visible = this.left > 0;
        this.view.alpha = Math.min(1, this.left / THREAD_FADE_SECONDS);
        const apex = { x: (from.x + to.x) / 2, y: Math.min(from.y, to.y) - THREAD_LIFT };
        this.line.clear();
        for (let index = 0; index <= THREAD_DOTS; index += 1) {
            const step = index / THREAD_DOTS;
            const rest = 1 - step;
            const x = rest * rest * from.x + 2 * rest * step * apex.x + step * step * to.x;
            const y = rest * rest * from.y + 2 * rest * step * apex.y + step * step * to.y;
            this.line.circle(x, y, 3.5);
        }
        this.line.fill(0xe8a33d);
        this.tag.position.set(apex.x, (apex.y + (from.y + to.y) / 2) / 2 - 20);
    }
}
