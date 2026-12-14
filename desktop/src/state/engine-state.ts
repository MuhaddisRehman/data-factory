import type { Lane, Ticket, EngineState, LaneStateName, StreamMessage } from "../api/types";

export const FEED_LINES_KEPT = 200;

export interface WorkshopModel {
    state: EngineState | null;
    feed: string[];
}

export const EMPTY_MODEL: WorkshopModel = { feed: [], state: null };

interface RawLane {
    name: string;
    is_enabled: boolean;
    takes?: string[];
    state: LaneStateName;
    ticket?: string;
    rest_seconds?: number;
}

interface RawState {
    is_running: boolean;
    project: string;
    lanes?: RawLane[];
    board?: Ticket[];
    log?: string[];
}

function toLane(raw: RawLane): Lane {
    return {
        isEnabled: raw.is_enabled,
        name: raw.name,
        restSeconds: raw.rest_seconds ?? 0,
        state: raw.state,
        takes: raw.takes ?? [],
        ticket: raw.ticket ?? "",
    };
}

export function toEngineState(raw: RawState): EngineState {
    return {
        board: raw.board ?? [],
        isRunning: raw.is_running,
        lanes: (raw.lanes ?? []).map(toLane),
        project: raw.project,
    };
}

function keepLast(lines: string[]): string[] {
    return lines.length > FEED_LINES_KEPT ? lines.slice(-FEED_LINES_KEPT) : lines;
}

/** The model after one stream message. Pure, so it is tested without an engine. */
export function applyMessage(model: WorkshopModel, message: StreamMessage): WorkshopModel {
    if (message.event === "state") {
        const raw = JSON.parse(message.data) as RawState;
        const feed = raw.log ? keepLast(raw.log) : model.feed;
        return { feed, state: toEngineState(raw) };
    }
    if (message.event === "event") {
        const { line } = JSON.parse(message.data) as { line: string };
        return { ...model, feed: keepLast([...model.feed, line]) };
    }
    return model;
}
