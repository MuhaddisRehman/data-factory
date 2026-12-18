import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";

import type { EngineAddress } from "./types";

/** What the desktop shell says about the engine (see src-tauri/src/engine.rs). */
export type EngineStatus =
    | { kind: "failed"; message: string }
    | { kind: "ready"; address: EngineAddress }
    | { kind: "restarting"; attempt: number }
    | { kind: "starting" };

export const ENGINE_STATUS_EVENT = "engine-status";

export function isInsideDesktopShell(): boolean {
    return "__TAURI_INTERNALS__" in window;
}

/** The current status now, then every change. Returns a function that stops listening. */
export async function watchEngine(onStatus: (status: EngineStatus) => void): Promise<() => void> {
    const stopListening = await listen<EngineStatus>(ENGINE_STATUS_EVENT, event =>
        onStatus(event.payload)
    );
    onStatus(await invoke<EngineStatus>("engine_status"));
    return stopListening;
}
