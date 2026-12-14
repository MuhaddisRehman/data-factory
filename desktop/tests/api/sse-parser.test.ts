import { it, expect, describe } from "vitest";

import { SseParser } from "../../src/api/sse-parser";

describe("SseParser", () => {
    it("parses a whole message", () => {
        const parser = new SseParser();
        expect(parser.feed('id: 3\nevent: state\ndata: {"a":1}\n\n')).toEqual([
            { data: '{"a":1}', event: "state", id: "3" },
        ]);
    });

    it("keeps a message split across chunks until it is complete", () => {
        const parser = new SseParser();
        expect(parser.feed("event: ev")).toEqual([]);
        expect(parser.feed("ent\ndata: x")).toEqual([]);
        expect(parser.feed("\n\n")).toEqual([{ data: "x", event: "event", id: "" }]);
    });

    it("joins several data lines and accepts CRLF", () => {
        const parser = new SseParser();
        expect(parser.feed("data: one\r\ndata: two\r\n\r\n")[0].data).toBe("one\ntwo");
    });

    it("ignores comments and remembers retry and the last id", () => {
        const parser = new SseParser();
        expect(parser.feed(": keepalive\n\nretry: 1000\n\nid: 9\ndata: y\n\n")).toHaveLength(1);
        expect(parser.retryMilliseconds).toBe(1000);
        expect(parser.lastEventId).toBe("9");
    });

    it("defaults the event name to message", () => {
        expect(new SseParser().feed("data: z\n\n")[0].event).toBe("message");
    });
});
