import type { Lane, Session } from "../api/types";

import { ticketKey } from "./engine-state";

/** "codex#2" -> "codex 2"; a lane's only session is just the lane's name. */
export function sessionName(lane: Lane, session: Session): string {
    return lane.sessions.length > 1 ? `${lane.name} ${session.slot}` : lane.name;
}

/**
 * One session in words, for screen readers and the plain view:
 * "codex 2, running gates on DEMO-5, attempt 2 of 2".
 */
export function describeSession(
    lane: Lane,
    session: Session,
    maxAttempts: number,
    isRunning: boolean
): string {
    const name = sessionName(lane, session);
    if (!lane.isEnabled) {
        return `${name}, clocked out`;
    }
    if (session.ticket) {
        const key = ticketKey(session.ticket);
        const attempt = session.attempt ? `, attempt ${session.attempt} of ${maxAttempts}` : "";
        if (session.phase === "gates") {
            return `${name}, running gates on ${key}${attempt}`;
        }
        if (session.phase === "coding") {
            return `${name}, coding ${key}${attempt}`;
        }
        return `${name}, starting ${key}`;
    }
    if (lane.state === "resting") {
        return `${name}, resting, back in ${Math.max(1, Math.ceil(lane.restSeconds / 60))} min`;
    }
    if (lane.state === "drafting") {
        return `${name}, drafting a ticket`;
    }
    return isRunning ? `${name}, waiting for a ticket` : `${name}, shop closed`;
}
