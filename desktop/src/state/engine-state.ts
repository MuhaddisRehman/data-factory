import type {
    Lane,
    Ticket,
    Session,
    FeedEntry,
    EngineEvent,
    EngineState,
    SessionPhase,
    LaneStateName,
    StreamMessage,
} from "../api/types";

export const FEED_LINES_KEPT = 200;
export const DEFAULT_MAX_ATTEMPTS = 2;

export interface WorkshopModel {
    state: EngineState | null;
    feed: FeedEntry[];
}

export const EMPTY_MODEL: WorkshopModel = { feed: [], state: null };

interface RawSession {
    slot: number;
    label: string;
    ticket?: string;
    phase?: SessionPhase;
    attempt?: number;
    working_seconds?: number;
}

interface RawLane {
    name: string;
    account?: string;
    sessions?: RawSession[];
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
    max_attempts?: number;
    templates?: string[];
}

function toSession(raw: RawSession): Session {
    return {
        attempt: raw.attempt ?? 0,
        label: raw.label,
        phase: raw.phase ?? (raw.ticket ? "starting" : ""),
        slot: raw.slot,
        ticket: raw.ticket ?? "",
        workingSeconds: raw.working_seconds ?? 0,
    };
}

/** A lane's sessions; an engine without them reports one session doing the lane's ticket. */
function toSessions(raw: RawLane): Session[] {
    if (raw.sessions && raw.sessions.length > 0) {
        return raw.sessions.map(toSession);
    }
    return [toSession({ label: raw.name, slot: 1, ticket: raw.ticket ?? "" })];
}

function toLane(raw: RawLane): Lane {
    return {
        account: raw.account ?? raw.name,
        sessions: toSessions(raw),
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
        maxAttempts: raw.max_attempts ?? DEFAULT_MAX_ATTEMPTS,
        project: raw.project,
        templates: raw.templates ?? [],
    };
}

/** The key at the front of a session's ticket text: "DEMO-5: Count…" -> "DEMO-5". */
export function ticketKey(ticketText: string): string {
    return ticketText.split(":", 1)[0].trim();
}

function keepLast(entries: FeedEntry[]): FeedEntry[] {
    return entries.length > FEED_LINES_KEPT ? entries.slice(-FEED_LINES_KEPT) : entries;
}

/** The event a stream message carries, if it is a parsed log line. */
export function eventOf(message: StreamMessage): EngineEvent | undefined {
    if (message.event !== "event") {
        return undefined;
    }
    return (JSON.parse(message.data) as { parsed?: EngineEvent }).parsed;
}

/** The model after one stream message. Pure, so it is tested without an engine. */
export function applyMessage(model: WorkshopModel, message: StreamMessage): WorkshopModel {
    if (message.event === "state") {
        const raw = JSON.parse(message.data) as RawState;
        const feed = raw.log ? keepLast(raw.log.map(line => ({ line }))) : model.feed;
        return { feed, state: toEngineState(raw) };
    }
    if (message.event === "event") {
        const { line, parsed } = JSON.parse(message.data) as { line: string; parsed?: EngineEvent };
        return { ...model, feed: keepLast([...model.feed, { event: parsed, line }]) };
    }
    return model;
}
