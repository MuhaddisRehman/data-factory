import type { EngineAddress } from "../api/types";

import { model, lastError } from "../state/store";
import { postCommand } from "../api/engine-client";

async function putBack(address: EngineAddress, key: string): Promise<void> {
    lastError.value = "";
    try {
        await postCommand(address, "/api/tickets/retry", { key });
    } catch (error) {
        lastError.value = error instanceof Error ? error.message : String(error);
    }
}

/** Tickets the agents gave up on, each with "Put back on the board", and what waits for review. */
export function NeedsYou({ address }: { address: EngineAddress }) {
    const board = model.value.state?.board ?? [];
    const stuck = board.filter(ticket => ticket.status === "needs_human");
    const review = board.filter(ticket => ticket.status === "review");
    if (stuck.length === 0 && review.length === 0) {
        return null;
    }
    return (
        <section aria-label="Needs you">
            {stuck.length > 0 ? (
                <>
                    <h2 className="side-title">Needs you 🔔</h2>
                    <ul className="ticket-list">
                        {stuck.map(ticket => (
                            <li key={ticket.key}>
                                <span>
                                    <strong>{ticket.key}</strong> {ticket.summary}
                                </span>
                                <button type="button" onClick={() => putBack(address, ticket.key)}>
                                    Put back on the board
                                </button>
                            </li>
                        ))}
                    </ul>
                </>
            ) : null}
            {review.length > 0 ? (
                <>
                    <h2 className="side-title">Ready for review 📬</h2>
                    <ul className="ticket-list">
                        {review.map(ticket => (
                            <li key={ticket.key}>
                                <span>
                                    <strong>{ticket.key}</strong> {ticket.summary}
                                </span>
                            </li>
                        ))}
                    </ul>
                </>
            ) : null}
        </section>
    );
}
