import { model } from "../state/store";
import { cssColour, laneColour } from "../scene/lane-looks";

function describe(state: string, ticket: string, restSeconds: number): string {
    if (state === "working") {
        return `working on ${ticket}`;
    }
    if (state === "resting") {
        return `resting, back in ${Math.ceil(restSeconds / 60)} min`;
    }
    return state;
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
                    <span
                        className="swatch"
                        style={{ background: cssColour(laneColour(lane.name)) }}
                    />
                    <strong>{lane.name}</strong>
                    <span>{describe(lane.state, lane.ticket, lane.restSeconds)}</span>
                </li>
            ))}
        </ul>
    );
}
