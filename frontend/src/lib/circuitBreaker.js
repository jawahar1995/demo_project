// Client-side circuit breaker — stops API spam when backend is down.
// Tracks per-endpoint failure counts, opens circuit after threshold,
// auto-resets after timeout.

interface CircuitState {
  failures: number;
  lastFailure: number;
  open: boolean;
}

const circuits: Record<string, CircuitState> = {};

interface BreakerOptions {
  failureThreshold?: number;
  resetTimeoutMs?: number;
}

export function circuitBreaker(key: string, options: BreakerOptions = {}) {
  const { failureThreshold = 5, resetTimeoutMs = 60_000 } = options;

  if (!circuits[key]) {
    circuits[key] = { failures: 0, lastFailure: 0, open: false };
  }
  const c = circuits[key];

  return {
    isOpen(): boolean {
      if (!c.open) return false;
      if (Date.now() - c.lastFailure > resetTimeoutMs) {
        c.open = false;
        c.failures = 0;
        return false;
      }
      return true;
    },
    recordFailure(): void {
      c.failures++;
      c.lastFailure = Date.now();
      if (c.failures >= failureThreshold) c.open = true;
    },
    recordSuccess(): void {
      c.failures = 0;
      c.open = false;
    },
  };
}
