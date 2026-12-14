import type { Lane, EngineAddress } from "../api/types";

import { model, lastError } from "../state/store";
import { postCommand } from "../api/engine-client";
import { describeSession } from "../state/describe";
import { cssColour, laneColour } from "../scene/lane-looks";

function summary(lane: Lane): string {
    const busy = lane.sessions.filter(session => session.ticket).length;
    if (!lane.isEnabled) {
        return "clocked out";
    }
    if (lane.state === "resting") {
        return `resting, back in ${Math.max(1, Math.ceil(lane.restSeconds / 60))} min`;
    }
    if (lane.sessions.length > 1) {
        return `${busy} of ${lane.sessions.length} sessions working`;
    }
    return busy ? "working" : lane.state;
}

async function setClockedIn(address: EngineAddress, lane: Lane): Promise<void> {
    lastError.value = "";
    try {
        await postCommand(address, "/api/lanes/enabled", {
            is_enabled: !lane.isEnabled,
            name: lane.name,
        });
    } catch (error) {
        lastError.value = error instanceof Error ? error.message : String(error);
    }
}

/**
 * Every agent and session in words, with the clock-in switch. Also the canvas's accessible mirror:
 * screen readers hear changes here, and it is the whole workshop when WebGL is missing.
 */
export function LaneList({ address }: { address: EngineAddress }) {
    const state = model.value.state;
    const lanes = state?.lanes ?? [];
    const isRunning = Boolean(state?.isRunning);
    return (
        <section aria-label="Agents">
            <h2 className="side-title">Agents</h2>
            <ul className="lane-list">
                {lanes.map(lane => (
                    <li key={lane.name} className={`lane lane-${lane.state}`}>
                        <div className="lane-head">
                            <span
                                className="swatch"
                                style={{ background: cssColour(laneColour(lane.name)) }}
                            />
                            <strong>{lane.name}</strong>
                            <span className="lane-summary">{summary(lane)}</span>
                            <button
                                className="clock"
                                type="button"
                                disabled={isRunning}
                                title={isRunning ? "Close the shop to change who works" : ""}
                                onClick={() => setClockedIn(address, lane)}
                            >
                                {lane.isEnabled ? "Clock out" : "Clock in"}
                            </button>
                        </div>
                        <ul className="sessions" aria-live="polite">
                            {lane.sessions.map(session => (
                                <li key={session.label}>
                                    {describeSession(
                                        lane,
                                        session,
                                        state?.maxAttempts ?? 2,
                                        isRunning
                                    )}
                                </li>
                            ))}
                        </ul>
                    </li>
                ))}
            </ul>
        </section>
    );
}
