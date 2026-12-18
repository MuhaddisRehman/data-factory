"""Server-Sent Events for the desktop app: one stream instead of polling /api/state every second.

A watcher thread compares the controller's state with what it last sent and publishes:
- `state`: the whole state (without the log) whenever it changes;
- `event`: one new log line, with the same line parsed by `events.parse_event`.

Every subscriber has its own queue. A new subscriber first gets the current state, then the log
lines it missed if it says where it stopped (the SSE `Last-Event-ID` header). `close()` sends every
subscriber a closing marker, so each stream ends with a `bye` event instead of being cut off.
"""

from __future__ import annotations

import collections
import json
import queue
import threading
from dataclasses import dataclass
from typing import Any, Protocol

from .events import parse_event

WATCH_INTERVAL_SECONDS = 0.25
REPLAY_EVENTS_KEPT = 400
SUBSCRIBER_QUEUE_SIZE = 1000
CLOSED = object()  # put on a subscriber's queue when the hub closes


class StateSource(Protocol):
    log_count: int

    def state(self) -> dict[str, Any]: ...


@dataclass(frozen=True)
class Message:
    event_id: int
    kind: str
    data: Any

    def encode(self) -> bytes:
        """One SSE frame. `data` is one line of JSON, so it never needs splitting."""
        payload = json.dumps(self.data, default=str, separators=(",", ":"))
        return f"id: {self.event_id}\nevent: {self.kind}\ndata: {payload}\n\n".encode()


class Subscription:
    def __init__(self) -> None:
        self.items: queue.Queue[Any] = queue.Queue(maxsize=SUBSCRIBER_QUEUE_SIZE)
        self.is_overflowed = False

    def put(self, item: Any) -> None:
        try:
            self.items.put_nowait(item)
        except queue.Full:  # a stalled reader; the stream closes and the client reconnects
            self.is_overflowed = True

    def get(self, timeout: float) -> Any:
        """The next item, or None if nothing arrived within `timeout` seconds."""
        try:
            return self.items.get(timeout=timeout)
        except queue.Empty:
            return None


def split_state(full_state: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """The state without its log, and the log lines."""
    state = {key: value for key, value in full_state.items() if key != "log"}
    return state, list(full_state.get("log") or [])


class EventHub:
    def __init__(self, source: StateSource, watch_interval: float = WATCH_INTERVAL_SECONDS) -> None:
        self.source = source
        self.watch_interval = watch_interval
        self.subscriptions: set[Subscription] = set()
        self.recent: collections.deque[Message] = collections.deque(maxlen=REPLAY_EVENTS_KEPT)
        self.next_id = 1
        self.last_state_json = ""
        self.last_state: dict[str, Any] = {}
        self.log_seen = 0
        self.is_closed = False
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._watcher: threading.Thread | None = None

    # ------------------------------------------------------------------ publishing
    def publish(self, kind: str, data: Any) -> Message:
        with self._lock:
            message = Message(self.next_id, kind, data)
            self.next_id += 1
            if kind != "state":  # a reconnecting client gets the current state anyway
                self.recent.append(message)
            for subscription in self.subscriptions:
                subscription.put(message)
            return message

    def poll(self) -> None:
        """Publishes what changed since the last call. The watcher thread calls this."""
        count_before = self.source.log_count
        state, log_lines = split_state(self.source.state())
        state_json = json.dumps(state, default=str, sort_keys=True)
        if state_json != self.last_state_json:
            self.last_state_json = state_json
            self.last_state = state
            self.publish("state", state)
        total = self.source.log_count
        if total != count_before:  # a line arrived mid-read; take the log on the next tick
            return
        new_count = min(total - self.log_seen, len(log_lines))
        for line in log_lines[len(log_lines) - new_count :] if new_count > 0 else []:
            self.publish("event", {"line": line, "parsed": parse_event(line)})
        self.log_seen = total

    def _watch(self) -> None:
        while not self._stop.wait(self.watch_interval):
            try:
                self.poll()
            except Exception as exc:  # one bad read must not end the stream for everyone
                self.publish("error", {"message": str(exc)})

    # ------------------------------------------------------------------ subscribing
    def subscribe(self, last_event_id: int | None = None) -> Subscription:
        with self._lock:
            if self._watcher is None and not self.is_closed:
                self.log_seen = self.source.log_count  # older lines come with the first state
                self._watcher = threading.Thread(target=self._watch, daemon=True, name="events")
                self._watcher.start()
        if not self.last_state_json:
            self.poll()
        subscription = Subscription()
        with self._lock:
            if self.is_closed:
                subscription.put(CLOSED)
                return subscription
            first = Message(self.next_id - 1, "state", self._first_state())
            subscription.put(first)
            if last_event_id is not None:
                for message in self.recent:
                    if message.event_id > last_event_id:
                        subscription.put(message)
            self.subscriptions.add(subscription)
        return subscription

    def _first_state(self) -> dict[str, Any]:
        """The state plus its log, so a new page can show recent lines straight away."""
        _, log_lines = split_state(self.source.state())
        return {**self.last_state, "log": log_lines}

    def unsubscribe(self, subscription: Subscription) -> None:
        with self._lock:
            self.subscriptions.discard(subscription)

    def close(self) -> None:
        """Ends every stream with a closing marker and stops the watcher."""
        with self._lock:
            self.is_closed = True
            for subscription in self.subscriptions:
                subscription.put(CLOSED)
            self.subscriptions.clear()
        self._stop.set()
