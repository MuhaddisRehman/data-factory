/**
 * Where everything stands in the room, in stage units (the stage is 1600 x 1000 and is scaled to
 * fit the window). Pure, so the seat maths is tested without Pixi.
 *
 * Back wall, left to right: the board of sticky notes, the window, the done shelf, the door, the
 * outbox cubbies. Agents walk along the walkway in front of the wall and behind the row of desks,
 * so nobody walks through furniture; the nap corner is front left, past the end of the desks.
 */

import type { Outbox } from "./choreography";

export interface Point {
    x: number;
    y: number;
}

export const STAGE_WIDTH = 1600;
export const STAGE_HEIGHT = 1000;
export const FLOOR_Y = 560;
export const WALK_Y = 600;
export const DESK_Y = 720; // the desk top; a seated agent's feet are just behind it
export const SEAT_WIDTH = 262; // a desk is 240 wide; the rest is the gap
export const DESKS_LEFT = 290;
export const DESKS_RIGHT = 1320;

export const BOARD = { height: 360, width: 470, x: 50, y: 80 };
export const BOARD_COLUMNS = 3;
export const BOARD_ROWS = 2;
export const NOTE_WIDTH = 132;
export const NOTE_HEIGHT = 118;
export const WINDOW = { height: 200, width: 220, x: 580, y: 100 };
export const SHELF = { width: 230, x: 850, y: 300 };
export const DOOR = { height: 270, width: 140, x: 1130, y: 290 };
export const CUBBIES = { height: 140, width: 200, x: 1370, y: 90 };
export const CUBBY_ORDER: readonly Outbox[] = ["review", "built", "needs"];
export const CUBBY_TITLES: Record<Outbox, string> = {
    built: "Built",
    needs: "Needs you",
    review: "Review",
};
export const NAP_SPOT: Point = { x: 150, y: 900 };
export const DOORWAY: Point = { x: DOOR.x + DOOR.width / 2, y: WALK_Y };

export interface SeatLayout {
    /** Centre of each desk, in seat order. */
    seats: Point[];
    /** How much smaller than full size desks and agents are drawn, so every seat fits. */
    scale: number;
}

/** Seats for `count` sessions in one row between DESKS_LEFT and DESKS_RIGHT, shrunk if needed. */
export function seatLayout(count: number): SeatLayout {
    if (count <= 0) {
        return { scale: 1, seats: [] };
    }
    const room = DESKS_RIGHT - DESKS_LEFT;
    const width = Math.min(SEAT_WIDTH, room / count);
    const left = DESKS_LEFT + (room - width * count) / 2;
    const seats = Array.from({ length: count }, (_, index) => ({
        x: left + width * (index + 0.5),
        y: DESK_Y,
    }));
    return { scale: width / SEAT_WIDTH, seats };
}

/** The top-left corner of a sticky note slot on the board (row by row). */
export function noteSlot(index: number): Point {
    const column = index % BOARD_COLUMNS;
    const row = Math.floor(index / BOARD_COLUMNS);
    const gapX = (BOARD.width - BOARD_COLUMNS * NOTE_WIDTH) / (BOARD_COLUMNS + 1);
    return {
        x: BOARD.x + gapX + column * (NOTE_WIDTH + gapX),
        y: BOARD.y + 58 + row * (NOTE_HEIGHT + 24),
    };
}

export const NOTES_SHOWN = BOARD_COLUMNS * BOARD_ROWS;

/** Where an agent stands to reach a board slot. */
export function boardStand(index: number): Point {
    return { x: noteSlot(index).x + NOTE_WIDTH / 2, y: WALK_Y };
}

/** The top-left corner of an outbox cubby. */
export function cubbyAt(outbox: Outbox): Point {
    const index = CUBBY_ORDER.indexOf(outbox);
    return { x: CUBBIES.x, y: CUBBIES.y + index * (CUBBIES.height + 12) };
}

/** Where an agent stands to drop work into a cubby. */
export function cubbyStand(): Point {
    return { x: CUBBIES.x - 40, y: WALK_Y };
}

/**
 * The way from one point to another: up to the walkway, along it, then down. A trip that starts
 * and ends on the walkway is one straight line.
 */
export function walkPath(from: Point, to: Point): Point[] {
    const path: Point[] = [];
    if (Math.abs(from.y - WALK_Y) > 2) {
        path.push({ x: from.x, y: WALK_Y });
    }
    path.push({ x: to.x, y: WALK_Y });
    if (Math.abs(to.y - WALK_Y) > 2) {
        path.push(to);
    }
    return path;
}
