import { signal } from "@preact/signals";

import type { StreamMessage } from "../api/types";
import type { StreamStatus } from "../api/event-stream";
import type { EngineStatus } from "../api/engine-connection";

import { EMPTY_MODEL, applyMessage } from "./engine-state";

export const model = signal(EMPTY_MODEL);
export const streamStatus = signal<StreamStatus>("closed");
export const engineStatus = signal<EngineStatus>({ kind: "starting" });
export const lastError = signal("");

export function receive(message: StreamMessage): void {
    model.value = applyMessage(model.value, message);
}
