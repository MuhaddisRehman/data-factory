import type { StreamMessage } from "./types";

/**
 * Turns chunks of an SSE response into messages. Chunks may split a line or a message anywhere,
 * so unfinished text is kept until the rest arrives. Follows the WHATWG event-stream rules that
 * the engine uses: `id`, `event`, `data` (joined with newlines), `retry`, and `:` comments.
 */
export class SseParser {
    private buffer = "";

    private data: string[] = [];

    private event = "";

    private id = "";

    lastEventId = "";

    retryMilliseconds: null | number = null;

    feed(chunk: string): StreamMessage[] {
        this.buffer += chunk;
        const messages: StreamMessage[] = [];
        let lineEnd = this.buffer.search(/\r\n|\r|\n/);
        while (lineEnd !== -1) {
            const separatorLength = this.buffer.startsWith("\r\n", lineEnd) ? 2 : 1;
            const line = this.buffer.slice(0, lineEnd);
            this.buffer = this.buffer.slice(lineEnd + separatorLength);
            const message = this.takeLine(line);
            if (message) {
                messages.push(message);
            }
            lineEnd = this.buffer.search(/\r\n|\r|\n/);
        }
        return messages;
    }

    private takeLine(line: string): null | StreamMessage {
        if (line === "") {
            return this.dispatch();
        }
        if (line.startsWith(":")) {
            return null;
        }
        const colon = line.indexOf(":");
        const field = colon === -1 ? line : line.slice(0, colon);
        let value = colon === -1 ? "" : line.slice(colon + 1);
        if (value.startsWith(" ")) {
            value = value.slice(1);
        }
        if (field === "data") {
            this.data.push(value);
        } else if (field === "event") {
            this.event = value;
        } else if (field === "id" && !value.includes("\0")) {
            this.id = value;
        } else if (field === "retry" && /^\d+$/.test(value)) {
            this.retryMilliseconds = Number(value);
        }
        return null;
    }

    private dispatch(): null | StreamMessage {
        this.lastEventId = this.id || this.lastEventId;
        if (this.data.length === 0) {
            this.event = "";
            return null;
        }
        const message = {
            data: this.data.join("\n"),
            event: this.event || "message",
            id: this.lastEventId,
        };
        this.data = [];
        this.event = "";
        return message;
    }
}
