"""Reparte avisos y estado a los móviles conectados por SSE."""
import json
import queue
import threading


class Hub:
    def __init__(self):
        self._lock = threading.Lock()
        self._clients = set()

    def subscribe(self):
        q = queue.Queue(maxsize=1000)
        with self._lock:
            self._clients.add(q)
        return q

    def unsubscribe(self, q):
        with self._lock:
            self._clients.discard(q)

    @property
    def count(self):
        with self._lock:
            return len(self._clients)

    def publish(self, kind, data, event_id=None):
        msg = format_sse(kind, data, event_id)
        with self._lock:
            clients = list(self._clients)
        for q in clients:
            try:
                q.put_nowait(msg)
            except queue.Full:
                pass  # cliente atascado: se reconectará y recuperará con ?after=


def format_sse(kind, data, event_id=None):
    out = []
    if event_id is not None:
        out.append("id: %s" % event_id)
    out.append("event: %s" % kind)
    for line in json.dumps(data, ensure_ascii=False, separators=(",", ":")).splitlines() or [""]:
        out.append("data: " + line)
    return ("\n".join(out) + "\n\n").encode("utf-8")
