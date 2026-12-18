import { useEffect } from "preact/hooks";

import type { EngineStatus } from "./api/engine-connection";

import { Feed } from "./panels/feed";
import { ShopBar } from "./panels/shop-bar";
import { LaneList } from "./panels/lane-list";
import { NeedsYou } from "./panels/needs-you";
import { SceneHost } from "./panels/scene-host";
import { EventStream } from "./api/event-stream";
import { receive, engineStatus, streamStatus } from "./state/store";
import { watchEngine, isInsideDesktopShell } from "./api/engine-connection";

function describeEngine(status: EngineStatus): string {
    if (status.kind === "failed") {
        return `The engine could not start: ${status.message}`;
    }
    if (status.kind === "restarting") {
        return `The engine stopped; restarting it (try ${status.attempt})…`;
    }
    return "Starting the engine…";
}

export function App() {
    useEffect(() => {
        if (!isInsideDesktopShell()) {
            engineStatus.value = { kind: "failed", message: "open this page in the desktop app" };
            return undefined;
        }
        let stream: EventStream | null = null;
        let stopWatching: (() => void) | null = null;
        watchEngine(status => {
            engineStatus.value = status;
            stream?.close();
            stream = null;
            if (status.kind === "ready") {
                stream = new EventStream(status.address, {
                    onMessage: receive,
                    onStatus: value => {
                        streamStatus.value = value;
                    },
                });
                stream.start();
            }
        }).then(stop => {
            stopWatching = stop;
        });
        return () => {
            stopWatching?.();
            stream?.close();
        };
    }, []);

    const status = engineStatus.value;
    if (status.kind !== "ready") {
        return <main className="waiting">{describeEngine(status)}</main>;
    }
    return (
        <main className="workshop">
            <ShopBar address={status.address} />
            <SceneHost />
            <aside className="side">
                <LaneList address={status.address} />
                <NeedsYou address={status.address} />
                <Feed />
            </aside>
        </main>
    );
}
