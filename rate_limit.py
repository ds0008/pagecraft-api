"""Process-local WSGI fixed-window rate limiter."""

import math
import threading
import time


class RateLimit:
    def __init__(
        self,
        app,
        *,
        limit=60,
        window=60,
        enabled=True,
        clock=time.monotonic,
        key=lambda env: env["REMOTE_ADDR"]
    ):
        if type(limit) is not int or limit < 1 or not math.isfinite(window) or window <= 0:
            raise ValueError("limit and window must be positive")
        self.app, self.limit, self.window = app, limit, window
        self.enabled, self.clock, self.key = enabled, clock, key
        self.lock = threading.Lock()
        self.clients = {}
        self.cleanup_at = 0

    def __call__(self, env, start_response):
        if not self.enabled:
            return self.app(env, start_response)
        client = self.key(env)
        with self.lock:
            now = self.clock()
            if now >= self.cleanup_at:
                self.clients = {k: v for k, v in self.clients.items() if v[0] > now}
                self.cleanup_at = now + self.window
            expires, count = self.clients.get(client, (now + self.window, 0))
            if now >= expires:
                expires, count = now + self.window, 0
            if count < self.limit:
                self.clients[client] = (expires, count + 1)
        if count >= self.limit:
            start_response(
                "429 Too Many Requests", [("Retry-After", str(math.ceil(expires - now)))]
            )
            return [b"Too Many Requests"]
        return self.app(env, start_response)
