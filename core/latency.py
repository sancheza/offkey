"""Round-trip latency samples and percentile summary."""

import threading
from typing import Dict, List


class LatencyStats:
    """Thread-safe collection of RTT samples in microseconds."""

    def __init__(self, limit: int = 100000) -> None:
        self._samples: List[int] = []
        self._limit = limit
        self._lock = threading.Lock()
        self.last_us = 0

    def record(self, rtt_us: int) -> None:
        """Add one sample (oldest dropped past the limit)."""
        with self._lock:
            self.last_us = rtt_us
            self._samples.append(rtt_us)
            if len(self._samples) > self._limit:
                del self._samples[0]

    def summary(self) -> Dict[str, float]:
        """Returns count and p50/p95/p99/max in milliseconds (empty if no data)."""
        with self._lock:
            data = sorted(self._samples)
        if not data:
            return {}

        def pct(p: float) -> float:
            index = min(len(data) - 1, int(round(p / 100 * (len(data) - 1))))
            return data[index] / 1000.0

        return {"count": len(data), "p50_ms": pct(50), "p95_ms": pct(95),
                "p99_ms": pct(99), "max_ms": data[-1] / 1000.0}
