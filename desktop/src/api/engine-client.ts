import type { EngineAddress } from "./types";

const TOKEN_HEADER = "X-DF-Token";

export function engineUrl(address: EngineAddress, path: string): string {
    return `http://127.0.0.1:${address.port}${path}`;
}

export function authHeaders(address: EngineAddress): Record<string, string> {
    return { [TOKEN_HEADER]: address.token };
}

/** A command to the engine. Throws with the engine's own message when it refuses. */
export async function postCommand(
    address: EngineAddress,
    path: string,
    body: Record<string, unknown> = {}
): Promise<unknown> {
    const response = await fetch(engineUrl(address, path), {
        body: JSON.stringify(body),
        headers: { ...authHeaders(address), "Content-Type": "application/json" },
        method: "POST",
    });
    const reply = (await response.json()) as { error?: string; result?: unknown };
    if (!response.ok || reply.error) {
        throw new Error(reply.error ?? `The engine answered ${response.status}`);
    }
    return reply.result;
}

/** A read-only view from the engine, such as /api/history. */
export async function getView<T>(address: EngineAddress, path: string): Promise<T> {
    const response = await fetch(engineUrl(address, path), { headers: authHeaders(address) });
    const reply = (await response.json()) as T & { error?: string };
    if (!response.ok || reply.error) {
        throw new Error(reply.error ?? `The engine answered ${response.status}`);
    }
    return reply;
}
