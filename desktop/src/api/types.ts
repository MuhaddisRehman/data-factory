/** What the engine sends. Mirrors tools/factory/app_ui/controller.py. */

export type LaneStateName = "drafting" | "off" | "resting" | "stopped" | "waiting" | "working";

/** What a session is doing with its ticket: "" when it has none. */
export type SessionPhase = "" | "coding" | "gates" | "starting";

/** One running copy of a lane's CLI. */
export interface Session {
    slot: number;
    label: string;
    ticket: string;
    phase: SessionPhase;
    attempt: number;
    workingSeconds: number;
}

export interface Lane {
    name: string;
    account: string;
    sessions: Session[];
    isEnabled: boolean;
    takes: string[];
    state: LaneStateName;
    ticket: string;
    restSeconds: number;
}

export interface Ticket {
    key: string;
    summary: string;
    status: string;
    kind: string;
    difficulty: string;
    blocked?: string[];
    lane?: string;
    claimed_lane?: string;
}

export interface EngineState {
    isRunning: boolean;
    project: string;
    lanes: Lane[];
    board: Ticket[];
    maxAttempts: number;
    templates: string[];
}

/** The kinds of log line the engine recognises (tools/factory/app_ui/events.py). */
export type EngineEventKind =
    | "approved"
    | "built"
    | "claimed"
    | "coding"
    | "created"
    | "drafting"
    | "error"
    | "failed"
    | "gates"
    | "limit"
    | "unavailable"
    | "needs_human"
    | "no_changes"
    | "note"
    | "passed"
    | "put_back"
    | "released"
    | "resumed"
    | "review"
    | "routed"
    | "saved"
    | "shop_closing"
    | "shop_open"
    | "shop_stopped"
    | "stopping"
    | "worktree_failed";

/** One log line, parsed by the engine. `who` is a session label such as "claude#2". */
export interface EngineEvent {
    kind: EngineEventKind;
    who: string;
    lane: string;
    slot: number;
    time: string;
    text: string;
    ticket?: string;
    attempt?: number;
    why?: string;
    source?: string;
}

/** A line in the storybook: the text, and the event when the engine parsed it. */
export interface FeedEntry {
    line: string;
    event?: EngineEvent;
}

/** One row of /api/history's latest runs. */
export interface RunRecord {
    at: string;
    lane: string;
    session?: number;
    ticket: string;
    kind: string;
    attempts: number;
    outcome: string;
    seconds: number;
    cost_usd?: number | null;
}

export interface LaneTotals {
    lane: string;
    runs: number;
    passed: number;
    limits: number;
    cost: number;
}

export interface History {
    lanes: LaneTotals[];
    runs: RunRecord[];
}

/** The New ticket form, as /api/tickets/add takes it and a draft fills it. */
export interface TicketForm {
    template?: string;
    summary: string;
    kind: string;
    difficulty: string;
    files: string[];
    acceptance: string[];
    with_tests: boolean;
    test_files: string[];
}

export interface DraftStatus {
    state: "done" | "failed" | "working";
    message: string;
    ticket?: TicketForm;
}

/** One parsed Server-Sent Event. */
export interface StreamMessage {
    id: string;
    event: string;
    data: string;
}

/** Where the engine is listening, as the desktop shell reports it. */
export interface EngineAddress {
    port: number;
    token: string;
}
