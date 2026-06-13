/**
 * Tiny cross-component event bus.
 * Used for:
 *  - projects:changed  — fired when a project is created/deleted/renamed so
 *                        the sidebar reloads without a prop-drilling chain.
 *  - favorites:changed — fired when the favorites set is mutated.
 */
const listeners = new Map();

export function on(event, cb) {
  if (!listeners.has(event)) listeners.set(event, new Set());
  listeners.get(event).add(cb);
  return () => listeners.get(event)?.delete(cb);
}

export function emit(event, payload) {
  (listeners.get(event) || []).forEach((cb) => {
    try {
      cb(payload);
    } catch {
      /* ignore */
    }
  });
}
