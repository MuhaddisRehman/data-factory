import type { EngineAddress, StreamMessage } from "./types";

import { SseParser } from "./sse-parser";
import { engineUrl, authHeaders } from "./engine-client";

export type StreamStatus = "closed" | "connecting" | "open" | "reconnecting";

export interface StreamHandlers {
    onMessage: (message: StreamMessage) => void;
    onStatus: (status: StreamStatus) => void;
}

const FIRST_RETRY_MILLISECONDS = 500;
const LONGEST_RETRY_MILLISECONDS = 10_000;

/** How long to wait before reconnect attempt `attempt` (0-based): doubling, with a ceiling. */
export function retryDelay(attempt: number, serverHint: null | number): number {
    const base = serverHint ?? FIRST_RETRY_MILLISECONDS;
    return Math.min(base * 2 ** attempt, LONGEST_RETRY_MILLISECONDS);
}

/**
 * Reads /api/events with fetch, not EventSource: EventSource cannot send the token header, and a
 * token in the address would end up in logs. Reconnects with Last-Event-ID until `close()`, and
 * stops for good when the engine says `bye` (it is shutting down).
 */
export class EventStream {
    private controller: AbortController | null = null;

    private isClosed = false;

    private lastEventId = "";

    constructor(
        private readonly address: EngineAddress,
        private readonly handlers: StreamHandlers
    ) {}

    start(): void {
        this.run().catch(() => this.handlers.onStatus("closed"));
    }

    close(): void {
        this.isClosed = true;
        this.controller?.abort();
        this.handlers.onStatus("closed");
    }

    private async run(): Promise<void> {
        let attempt = 0;
        let serverHint: null | number = null;
        while (!this.isClosed) {
            this.handlers.onStatus(attempt === 0 ? "connecting" : "reconnecting");
            const parser = new SseParser();
            let isEngineGone = false;
            try {
                isEngineGone = await this.readOnce(parser, () => {
                    attempt = 0;
                });
            } catch {
                // network error or abort: fall through to the retry below
            }
            serverHint = parser.retryMilliseconds ?? serverHint;
            if (isEngineGone || this.isClosed) {
                break;
            }
            await new Promise(resolve => {
                setTimeout(resolve, retryDelay(attempt, serverHint));
            });
            attempt += 1;
        }
        this.handlers.onStatus("closed");
    }

    /** One connection. Returns true when the engine ended it with `bye`. */
    private async readOnce(parser: SseParser, onOpen: () => void): Promise<boolean> {
        this.controller = new AbortController();
        const headers: Record<string, string> = { ...authHeaders(this.address) };
        if (this.lastEventId) {
            headers["Last-Event-ID"] = this.lastEventId;
        }
        const response = await fetch(engineUrl(this.address, "/api/events"), {
            headers,
            signal: this.controller.signal,
        });
        if (!response.ok || !response.body) {
            throw new Error(`event stream refused: ${response.status}`);
        }
        this.handlers.onStatus("open");
        onOpen();
        const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
        for (;;) {
            const { done, value } = await reader.read();
            if (done) {
                return false;
            }
            for (const message of parser.feed(value)) {
                this.lastEventId = message.id || this.lastEventId;
                if (message.event === "bye") {
                    return true;
                }
                this.handlers.onMessage(message);
            }
        }
    }
}
