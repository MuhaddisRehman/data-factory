import { useState } from "preact/hooks";

import type { EngineAddress } from "../api/types";

import { Notebook } from "./notebook";
import { TicketDialog } from "./ticket-dialog";
import { postCommand } from "../api/engine-client";
import { model, lastError, streamStatus } from "../state/store";

const STATUS_TEXT = {
    closed: "Not connected",
    connecting: "Connecting…",
    open: "Live",
    reconnecting: "Reconnecting…",
};

type Dialog = "" | "notebook" | "ticket";

/** The top bar: project, connection, new sticky note, notebook, and the open/close lever. */
export function ShopBar({ address }: { address: EngineAddress }) {
    const state = model.value.state;
    const isOpen = Boolean(state?.isRunning);
    const [dialog, setDialog] = useState<Dialog>("");

    const toggle = async () => {
        lastError.value = "";
        try {
            await postCommand(address, isOpen ? "/api/stop" : "/api/start");
        } catch (error) {
            lastError.value = error instanceof Error ? error.message : String(error);
        }
    };

    return (
        <header className="shop-bar">
            <strong className="brand">Workshop</strong>
            <span className="project">{state?.project ?? ""}</span>
            <span className={`connection connection-${streamStatus.value}`}>
                {STATUS_TEXT[streamStatus.value]}
            </span>
            {lastError.value ? (
                <span className="error" role="alert">
                    {lastError.value}
                </span>
            ) : null}
            <span className="bar-actions">
                <button type="button" disabled={!state} onClick={() => setDialog("ticket")}>
                    New sticky note
                </button>
                <button type="button" disabled={!state} onClick={() => setDialog("notebook")}>
                    Notebook
                </button>
                <button
                    className="lever"
                    type="button"
                    aria-pressed={isOpen}
                    onClick={toggle}
                    disabled={!state}
                >
                    {isOpen ? "Close the shop" : "Open the shop"}
                </button>
            </span>
            {dialog === "ticket" ? (
                <TicketDialog address={address} onClose={() => setDialog("")} />
            ) : null}
            {dialog === "notebook" ? (
                <Notebook address={address} onClose={() => setDialog("")} />
            ) : null}
        </header>
    );
}
