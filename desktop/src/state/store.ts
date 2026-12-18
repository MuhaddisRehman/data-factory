import { signal } from "@preact/signals";

import type { StreamStatus } from "../api/event-stream";
import type { EngineStatus } from "../api/engine-connection";
import type { EngineEvent, StreamMessage } from "../api/types";

import { eventOf, EMPTY_MODEL, applyMessage } from "./engine-state";

export const model = signal(EMPTY_MODEL);
export const streamStatus = signal<StreamStatus>("closed");
export const engineStatus = signal<EngineStatus>({ kind: "starting" });
export const lastError = signal("");

type EventListener = (event: EngineEvent) => void;

const eventListeners = new Set<EventListener>();

/** Calls `listener` with every parsed engine event from now on. Returns a function that stops. */
export function onEngineEvent(listener: EventListener): () => void {
    eventListeners.add(listener);
    return () => eventListeners.delete(listener);
}

export function receive(message: StreamMessage): void {
    model.value = applyMessage(model.value, message);
    const event = eventOf(message);
    if (event) {
        for (const listener of eventListeners) {
            listener(event);
        }
    }
}
