import type { Lane } from "../api/types";

import { model } from "../state/store";
import { cssColour, laneColour } from "../scene/lane-looks";

function describe(lane: Lane): string {
    const busy = lane.sessions.filter(session => session.ticket).length;
    if (lane.state === "resting") {
        return `resting, back in ${Math.ceil(lane.restSeconds / 60)} min`;
    }
    if (lane.sessions.length > 1) {
        return `${busy} of ${lane.sessions.length} sessions working`;
    }
    return lane.state === "working" ? `working on ${lane.ticket}` : lane.state;
}

/**
 * Every lane as text. Also the canvas's accessible mirror: screen readers hear changes here, and
 * it is the whole workshop view when WebGL is missing.
 */
export function LaneList() {
    const lanes = model.value.state?.lanes ?? [];
    return (
        <ul className="lane-list" aria-live="polite" aria-label="Agents">
            {lanes.map(lane => (
                <li key={lane.name} className={`lane lane-${lane.state}`}>
                    <div className="lane-head">
                        <span
                            className="swatch"
                            style={{ background: cssColour(laneColour(lane.name)) }}
                        />
                        <strong>{lane.name}</strong>
                        <span>{describe(lane)}</span>
                    </div>
                    {lane.sessions.length > 1 ? (
                        <ul className="sessions">
                            {lane.sessions.map(session => (
                                <li key={session.label}>
                                    #{session.slot} {session.ticket || "free"}
                                </li>
                            ))}
                        </ul>
                    ) : null}
                </li>
            ))}
        </ul>
    );
}
