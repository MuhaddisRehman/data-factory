import { useState, useEffect } from "preact/hooks";

import type { History, EngineAddress } from "../api/types";

import { getView } from "../api/engine-client";

const RUNS_SHOWN = 20;

function money(value: number): string {
    return value ? `$${value.toFixed(2)}` : "–";
}

/** The shop's notebook: each agent's totals and the latest runs, from /api/history. */
export function Notebook({ address, onClose }: { address: EngineAddress; onClose: () => void }) {
    const [history, setHistory] = useState<History | null>(null);
    const [problem, setProblem] = useState("");

    useEffect(() => {
        getView<History>(address, "/api/history")
            .then(setHistory)
            .catch((error: unknown) => setProblem(String(error)));
    }, [address]);

    return (
        <div className="dialog-backdrop">
            <div className="dialog" role="dialog" aria-modal="true" aria-label="Notebook">
                <header className="dialog-head">
                    <h2>Notebook 📓</h2>
                    <button type="button" onClick={onClose}>
                        Close
                    </button>
                </header>
                {problem ? <p className="error">{problem}</p> : null}
                {history ? (
                    <>
                        <table>
                            <caption>Per agent</caption>
                            <thead>
                                <tr>
                                    <th>Agent</th>
                                    <th>Runs</th>
                                    <th>Passed</th>
                                    <th>Usage limits</th>
                                    <th>Cost</th>
                                </tr>
                            </thead>
                            <tbody>
                                {history.lanes.map(lane => (
                                    <tr key={lane.lane}>
                                        <td>{lane.lane}</td>
                                        <td>{lane.runs}</td>
                                        <td>{lane.passed}</td>
                                        <td>{lane.limits}</td>
                                        <td>{money(lane.cost)}</td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                        <table>
                            <caption>Latest runs</caption>
                            <thead>
                                <tr>
                                    <th>Ticket</th>
                                    <th>Agent</th>
                                    <th>Outcome</th>
                                    <th>Attempts</th>
                                    <th>Time</th>
                                </tr>
                            </thead>
                            <tbody>
                                {history.runs.slice(0, RUNS_SHOWN).map(run => (
                                    <tr key={`${run.at}-${run.ticket}-${run.lane}`}>
                                        <td>{run.ticket}</td>
                                        <td>
                                            {run.lane}
                                            {run.session && run.session > 1
                                                ? ` #${run.session}`
                                                : ""}
                                        </td>
                                        <td>{run.outcome}</td>
                                        <td>{run.attempts}</td>
                                        <td>{run.seconds}s</td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    </>
                ) : null}
                {!history && !problem ? <p>Opening the notebook…</p> : null}
            </div>
        </div>
    );
}
