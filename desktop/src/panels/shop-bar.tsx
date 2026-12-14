import type { EngineAddress } from "../api/types";

import { postCommand } from "../api/engine-client";
import { model, lastError, streamStatus } from "../state/store";

const STATUS_TEXT = {
    closed: "Not connected",
    connecting: "Connecting…",
    open: "Live",
    reconnecting: "Reconnecting…",
};

/** The top bar: project, connection, and the open/close lever. */
export function ShopBar({ address }: { address: EngineAddress }) {
    const state = model.value.state;
    const isOpen = Boolean(state?.isRunning);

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
            <button className="lever" type="button" onClick={toggle} disabled={!state}>
                {isOpen ? "Close the shop" : "Open the shop"}
            </button>
            {lastError.value ? (
                <span className="error" role="alert">
                    {lastError.value}
                </span>
            ) : null}
        </header>
    );
}
