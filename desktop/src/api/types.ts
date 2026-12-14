/** What the engine sends. Mirrors tools/factory/app_ui/controller.py. */

export type LaneStateName = "drafting" | "off" | "resting" | "stopped" | "waiting" | "working";

export interface Lane {
    name: string;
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
}

export interface EngineState {
    isRunning: boolean;
    project: string;
    lanes: Lane[];
    board: Ticket[];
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
