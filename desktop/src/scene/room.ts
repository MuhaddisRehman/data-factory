/**
 * The room and everything in it that is not an agent: walls and floor, the board of sticky notes,
 * the window, the done shelf, the door with its OPEN / CLOSED sign, the outbox cubbies with the
 * "needs you" bell, the nap corner, and the lights.
 */

import { Text, Graphics, Container } from "pixi.js";

import type { Point } from "./layout";
import type { Outbox } from "./choreography";
import type { TextStyleFontWeight } from "pixi.js";
import type { Ticket, EngineState } from "../api/types";

import { laneColour } from "./lane-looks";
import {
    DOOR,
    BOARD,
    SHELF,
    WINDOW,
    FLOOR_Y,
    CUBBIES,
    cubbyAt,
    noteSlot,
    NAP_SPOT,
    NOTE_WIDTH,
    NOTES_SHOWN,
    CUBBY_ORDER,
    NOTE_HEIGHT,
    STAGE_WIDTH,
    STAGE_HEIGHT,
    CUBBY_TITLES,
} from "./layout";

export const INK = 0x3b2f3a;
const CLOSED_DARKNESS = 0.55;
const LIGHTS_FADE_PER_SECOND = 1.6;
const FLICKER_SECONDS = 1.1;
const BELL_RING_SECONDS = 1.6;
const SUMMARY_CHARACTERS = 34;
const MINIS_SHOWN = 6;
const FONT = "system-ui, sans-serif";

const NOTE_COLOURS: Record<string, number> = { impl: 0xfff1a8, tests: 0xbfe8ff };
const OUTBOX_STATUS: Record<Outbox, string> = {
    built: "built",
    needs: "needs_human",
    review: "review",
};

export function textStyle(size: number, colour = INK, weight: TextStyleFontWeight = "600") {
    return { fill: colour, fontFamily: FONT, fontSize: size, fontWeight: weight };
}

function shorten(text: string, characters: number): string {
    return text.length > characters ? `${text.slice(0, characters - 1)}…` : text;
}

/** A sticky note: on the board at full size, or small in an agent's hands or on a desk. */
export class StickyNote {
    readonly view = new Container();

    private readonly paper = new Graphics();

    private readonly keyText = new Text({ style: textStyle(17), text: "" });

    private readonly summaryText = new Text({
        style: {
            ...textStyle(13, INK, "500"),
            breakWords: true,
            wordWrap: true,
            wordWrapWidth: NOTE_WIDTH - 20,
        },
        text: "",
    });

    private readonly badge = new Text({ style: textStyle(11, 0x7d6c5f), text: "" });

    key = "";

    constructor() {
        this.keyText.position.set(10, 14);
        this.summaryText.position.set(10, 38);
        this.badge.position.set(10, NOTE_HEIGHT - 20);
        this.view.addChild(this.paper, this.keyText, this.summaryText, this.badge);
        this.view.pivot.set(NOTE_WIDTH / 2, NOTE_HEIGHT / 2);
    }

    show(ticket: Pick<Ticket, "key" | "kind" | "summary"> & Partial<Ticket>): void {
        this.key = ticket.key;
        const isBlocked = Boolean(ticket.blocked && ticket.blocked.length > 0);
        const isUnfinished = Boolean((ticket as { resume_branch?: string }).resume_branch);
        const colour = NOTE_COLOURS[ticket.kind] ?? NOTE_COLOURS.impl;
        const pin = ticket.lane ? laneColour(ticket.lane) : 0xe8665f;
        this.paper
            .clear()
            .roundRect(0, 0, NOTE_WIDTH, NOTE_HEIGHT, 6)
            .fill(colour)
            .stroke({ color: INK, width: 2.5 })
            .circle(NOTE_WIDTH / 2, 6, 7)
            .fill(pin)
            .stroke({ color: INK, width: 2 });
        if (isUnfinished) {
            this.paper
                .rect(0, NOTE_HEIGHT - 26, NOTE_WIDTH, 12)
                .fill({ alpha: 0.85, color: 0xffb057 });
        }
        this.keyText.text = isBlocked ? `🔒 ${ticket.key}` : ticket.key;
        this.summaryText.text = shorten(ticket.summary, SUMMARY_CHARACTERS);
        const kind = ticket.kind === "tests" ? "tests" : "code";
        this.badge.text = isUnfinished ? `${kind} · unfinished` : kind;
        this.view.alpha = isBlocked ? 0.6 : 1;
    }
}

/** The OPEN / CLOSED sign on the door. */
function drawSign(sign: Graphics, label: Text, isOpen: boolean): void {
    sign.clear()
        .roundRect(-60, 0, 120, 44, 8)
        .fill(isOpen ? 0x6fcf8e : 0xe8665f)
        .stroke({ color: INK, width: 3 });
    label.text = isOpen ? "OPEN" : "CLOSED";
}

export class Room {
    /** Under the agents: walls, floor, furniture on the wall. */
    readonly back = new Container();

    /** Over the agents: the darkness when the shop is closed, and lamp glows. */
    readonly lights = new Container();

    private readonly notes: StickyNote[] = [];

    private readonly boardCount = new Text({ style: textStyle(20), text: "" });

    private readonly cubbyCounts = new Map<Outbox, Text>();

    private readonly cubbyMinis = new Map<Outbox, Container>();

    private readonly doneCount = new Text({ style: textStyle(18), text: "" });

    private readonly doneStack = new Graphics();

    private readonly sign = new Graphics();

    private readonly signLabel = new Text({ style: textStyle(22, 0xffffff, "800"), text: "" });

    private readonly windowPane = new Graphics();

    private readonly napSign = new Container();

    private readonly napText = new Text({ style: textStyle(18), text: "" });

    private readonly bell = new Container();

    private readonly darkness = new Graphics();

    private readonly glows = new Container();

    private isOpen = false;

    private darknessTarget = CLOSED_DARKNESS;

    private flickerLeft = 0;

    private bellLeft = 0;

    private clock = 0;

    /** The board slot each note on the board sits in, by ticket key. */
    readonly noteSlots = new Map<string, number>();

    constructor() {
        this.drawWallsAndFloor();
        this.drawBoard();
        this.drawWindow();
        this.drawShelf();
        this.drawDoor();
        this.drawCubbies();
        this.drawNapCorner();
        this.darkness.rect(0, 0, STAGE_WIDTH, STAGE_HEIGHT).fill(0x0b0b1a);
        this.darkness.alpha = CLOSED_DARKNESS;
        this.lights.addChild(this.darkness, this.glows);
        this.glows.blendMode = "add";
        this.updateWindow();
    }

    /** Lamp glows over each desk; they show when the shop is open. */
    setLamps(points: Point[], scale = 1): void {
        this.glows.removeChildren().forEach(child => child.destroy());
        for (const point of points) {
            // a soft warm pool on the desk top, as if from the desk lamp
            this.glows.addChild(
                new Graphics()
                    .ellipse(point.x - 40 * scale, point.y - 4, 120 * scale, 34 * scale)
                    .fill({ alpha: 0.1, color: 0xffd27a })
                    .ellipse(point.x - 60 * scale, point.y - 6, 60 * scale, 18 * scale)
                    .fill({ alpha: 0.12, color: 0xffe3a3 })
            );
        }
    }

    show(state: EngineState): void {
        this.showBoard(state.board, [], new Map());
        this.showCubbies(state.board);
        if (state.isRunning !== this.isOpen) {
            this.isOpen = state.isRunning;
            this.darknessTarget = this.isOpen ? 0 : CLOSED_DARKNESS;
            this.flickerLeft = this.isOpen ? FLICKER_SECONDS : 0;
            drawSign(this.sign, this.signLabel, this.isOpen);
            this.updateWindow();
        }
        const resting = state.lanes.filter(lane => lane.state === "resting");
        this.napSign.visible = resting.length > 0;
        this.napText.text = resting
            .map(lane => `${lane.name} back in ${Math.ceil(lane.restSeconds / 60)} min`)
            .join("\n");
    }

    ringBell(): void {
        this.bellLeft = BELL_RING_SECONDS;
    }

    /** Where the note for `key` sits on the board, if it is there. */
    notePosition(key: string): Point | null {
        const slot = this.noteSlots.get(key);
        if (slot === undefined) {
            return null;
        }
        const corner = noteSlot(slot);
        return { x: corner.x + NOTE_WIDTH / 2, y: corner.y + NOTE_HEIGHT / 2 };
    }

    /** Hides a note while an agent carries it, so the board does not show it twice. */
    hideNote(key: string, isHidden: boolean): void {
        for (const note of this.notes) {
            if (note.key === key) {
                note.view.visible = !isHidden;
            }
        }
    }

    tick(deltaSeconds: number, isStill: boolean): void {
        this.clock += deltaSeconds;
        const step = LIGHTS_FADE_PER_SECOND * deltaSeconds;
        const alpha = this.darkness.alpha;
        this.darkness.alpha =
            alpha < this.darknessTarget
                ? Math.min(this.darknessTarget, alpha + step)
                : Math.max(this.darknessTarget, alpha - step);
        if (this.flickerLeft > 0 && !isStill) {
            this.flickerLeft -= deltaSeconds;
            this.darkness.alpha = Math.random() < 0.3 ? CLOSED_DARKNESS * 0.6 : 0;
        }
        this.glows.alpha = 1 - this.darkness.alpha / CLOSED_DARKNESS;
        if (this.bellLeft > 0) {
            this.bellLeft = Math.max(0, this.bellLeft - deltaSeconds);
            this.bell.rotation = isStill ? 0 : Math.sin(this.clock * 30) * 0.35 * this.bellLeft;
        }
    }

    // ------------------------------------------------------------------ dynamic parts
    /**
     * The to-do notes, plus `kept`: notes an agent is on its way to fetch, which stay pinned until
     * it takes them although the state already moved them on.
     */
    showBoard(
        board: Ticket[],
        kept: string[],
        known: Map<string, { kind: string; summary: string }>
    ): void {
        const todo = board.filter(ticket => ticket.status === "todo");
        const extra = kept
            .filter(key => !todo.some(ticket => ticket.key === key) && known.has(key))
            .map(key => ({ key, status: "todo", difficulty: "", ...known.get(key) }) as Ticket);
        const shown = [...extra, ...todo].slice(0, NOTES_SHOWN);
        while (this.notes.length < shown.length) {
            const note = new StickyNote();
            this.notes.push(note);
            this.back.addChild(note.view);
        }
        this.noteSlots.clear();
        this.notes.forEach((note, index) => {
            const ticket = shown[index];
            note.view.visible = Boolean(ticket);
            if (!ticket) {
                return;
            }
            note.show(ticket);
            const corner = noteSlot(index);
            note.view.position.set(corner.x + NOTE_WIDTH / 2, corner.y + NOTE_HEIGHT / 2);
            note.view.rotation = (((index * 37) % 7) - 3) * 0.01;
            this.noteSlots.set(ticket.key, index);
        });
        const more = todo.length - shown.length;
        this.boardCount.text = more > 0 ? `To do · ${todo.length} (+${more} more)` : "To do";
        if (todo.length === 0) {
            this.boardCount.text = "To do · all clear ✨";
        }
    }

    private showCubbies(board: Ticket[]): void {
        for (const outbox of CUBBY_ORDER) {
            const tickets = board.filter(ticket => ticket.status === OUTBOX_STATUS[outbox]);
            const count = this.cubbyCounts.get(outbox);
            if (count) {
                count.text = String(tickets.length);
            }
            const minis = this.cubbyMinis.get(outbox);
            if (minis) {
                minis.removeChildren().forEach(child => child.destroy({ children: true }));
                tickets.slice(0, MINIS_SHOWN).forEach((ticket, index) => {
                    const mini = new Container();
                    const colour = NOTE_COLOURS[ticket.kind] ?? NOTE_COLOURS.impl;
                    mini.addChild(
                        new Graphics()
                            .roundRect(0, 0, 56, 26, 4)
                            .fill(colour)
                            .stroke({ color: INK, width: 1.5 }),
                        Object.assign(new Text({ style: textStyle(11), text: ticket.key }), {
                            x: 5,
                            y: 6,
                        })
                    );
                    mini.position.set((index % 3) * 60, Math.floor(index / 3) * 30);
                    minis.addChild(mini);
                });
            }
        }
        const done = board.filter(ticket => ticket.status === "done");
        this.doneCount.text = `Done · ${done.length}`;
        this.doneStack.clear();
        done.slice(0, 12).forEach((_, index) => {
            this.doneStack
                .roundRect(SHELF.x + 12 + index * 17, SHELF.y - 34, 14, 34, 3)
                .fill([0xfff1a8, 0xbfe8ff, 0xffc7d9, 0xc9f0c0][index % 4])
                .stroke({ color: INK, width: 1.5 });
        });
    }

    private updateWindow(): void {
        const { height, width, x, y } = WINDOW;
        this.windowPane
            .clear()
            .roundRect(x, y, width, height, 10)
            .fill(this.isOpen ? 0xbfe3f7 : 0x24305e)
            .stroke({ color: INK, width: 4 });
        if (this.isOpen) {
            this.windowPane.circle(x + 170, y + 50, 26).fill(0xffe07a);
            this.windowPane.ellipse(x + 70, y + 130, 50, 18).fill(0xffffff);
        } else {
            this.windowPane.circle(x + 160, y + 55, 22).fill(0xfff6c8);
            this.windowPane.circle(x + 150, y + 50, 20).fill(0x24305e);
            for (const [starX, starY] of [
                [40, 40],
                [90, 90],
                [60, 150],
                [190, 140],
            ]) {
                this.windowPane.circle(x + starX, y + starY, 2.5).fill(0xfff6c8);
            }
        }
        this.windowPane
            .moveTo(x + width / 2, y)
            .lineTo(x + width / 2, y + height)
            .moveTo(x, y + height / 2)
            .lineTo(x + width, y + height / 2)
            .stroke({ color: INK, width: 4 });
    }

    // ------------------------------------------------------------------ static parts
    private drawWallsAndFloor(): void {
        const art = new Graphics()
            .rect(0, 0, STAGE_WIDTH, FLOOR_Y)
            .fill(0xf3e3cf)
            .rect(0, FLOOR_Y - 18, STAGE_WIDTH, 18)
            .fill(0xd9b98f)
            .rect(0, FLOOR_Y, STAGE_WIDTH, STAGE_HEIGHT - FLOOR_Y)
            .fill(0xe2c49b);
        for (let x = 0; x < STAGE_WIDTH; x += 160) {
            art.moveTo(x, FLOOR_Y).lineTo(x - 60, STAGE_HEIGHT);
        }
        art.stroke({ alpha: 0.25, color: 0xb8925f, width: 2 });
        this.back.addChild(art);
    }

    private drawBoard(): void {
        const { height, width, x, y } = BOARD;
        this.back.addChild(
            new Graphics()
                .roundRect(x - 10, y - 10, width + 20, height + 20, 14)
                .fill(0xa87b54)
                .stroke({ color: INK, width: 4 })
                .roundRect(x, y, width, height, 8)
                .fill(0xd6a774)
        );
        this.boardCount.position.set(x + 16, y + 14);
        this.back.addChild(this.boardCount);
    }

    private drawWindow(): void {
        this.back.addChild(this.windowPane);
    }

    private drawShelf(): void {
        this.back.addChild(
            new Graphics()
                .roundRect(SHELF.x, SHELF.y, SHELF.width, 14, 4)
                .fill(0xa87b54)
                .stroke({ color: INK, width: 3 }),
            this.doneStack
        );
        this.doneCount.position.set(SHELF.x + 6, SHELF.y + 22);
        this.back.addChild(this.doneCount);
    }

    private drawDoor(): void {
        const { height, width, x, y } = DOOR;
        this.back.addChild(
            new Graphics()
                .roundRect(x, y, width, height, 10)
                .fill(0xb07a4f)
                .stroke({ color: INK, width: 4 })
                .circle(x + width - 24, y + height / 2 + 10, 7)
                .fill(0xffd25e)
                .stroke({ color: INK, width: 2 })
        );
        const hanger = new Container();
        hanger.position.set(x + width / 2, y + 40);
        this.signLabel.anchor.set(0.5);
        this.signLabel.position.set(0, 22);
        hanger.addChild(this.sign, this.signLabel);
        drawSign(this.sign, this.signLabel, false);
        this.back.addChild(hanger);
    }

    private drawCubbies(): void {
        for (const outbox of CUBBY_ORDER) {
            const corner = cubbyAt(outbox);
            const box = new Graphics()
                .roundRect(corner.x, corner.y, CUBBIES.width, CUBBIES.height, 10)
                .fill(outbox === "needs" ? 0xffd9d2 : 0xf9edd9)
                .stroke({ color: INK, width: 3 });
            const title = new Text({ style: textStyle(18), text: CUBBY_TITLES[outbox] });
            title.position.set(corner.x + 12, corner.y + 8);
            const count = new Text({ style: textStyle(22, INK, "800"), text: "0" });
            count.anchor.set(1, 0);
            count.position.set(corner.x + CUBBIES.width - 12, corner.y + 6);
            const minis = new Container();
            minis.position.set(corner.x + 12, corner.y + 44);
            this.cubbyCounts.set(outbox, count);
            this.cubbyMinis.set(outbox, minis);
            this.back.addChild(box, title, count, minis);
        }
        const needs = cubbyAt("needs");
        const bell = new Graphics()
            .roundRect(-22, 18, 44, 8, 4)
            .fill(0x8a5a34)
            .stroke({ color: INK, width: 2.5 })
            .moveTo(-16, 18)
            .bezierCurveTo(-16, -10, 16, -10, 16, 18)
            .closePath()
            .fill(0xffd25e)
            .stroke({ color: INK, width: 2.5 })
            .circle(0, -10, 4)
            .fill(0xffd25e)
            .stroke({ color: INK, width: 2 });
        this.bell.addChild(bell);
        this.bell.pivot.set(0, -12);
        this.bell.position.set(needs.x - 30, needs.y + 30);
        this.back.addChild(this.bell);
    }

    private drawNapCorner(): void {
        const rug = new Graphics()
            .ellipse(NAP_SPOT.x, NAP_SPOT.y, 130, 40)
            .fill(0xb8d8a8)
            .stroke({ color: INK, width: 3 })
            .ellipse(NAP_SPOT.x - 40, NAP_SPOT.y - 6, 40, 16)
            .fill(0xfff3dc)
            .stroke({ color: INK, width: 2.5 });
        const plaque = new Graphics()
            .roundRect(0, 0, 230, 60, 10)
            .fill(0xfff3dc)
            .stroke({ color: INK, width: 3 });
        this.napText.position.set(12, 8);
        this.napSign.addChild(plaque, this.napText);
        this.napSign.position.set(NAP_SPOT.x - 115, NAP_SPOT.y - 230);
        this.napSign.visible = false;
        this.back.addChild(rug, this.napSign);
    }
}
