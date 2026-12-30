// Bound caller latency and outstanding work for optional dependencies. A timed
// out operation still owns its slot until it settles: a hung dependency cannot
// create an unbounded queue of background promises. This does not cancel I/O.
export function createOptionalDependencyGate(timeoutMs) {
  if (!Number.isInteger(timeoutMs) || timeoutMs < 1 || timeoutMs > 10000) {
    throw new Error("invalid optional dependency timeout");
  }
  let busy = false;
  return async function run(task) {
    if (busy) return { ok: false };
    busy = true;
    const operation = Promise.resolve().then(task).then(
      value => ({ ok: true, value }),
      () => ({ ok: false }),
    ).finally(() => { busy = false; });
    let timer;
    const timeout = new Promise(resolve => { timer = setTimeout(() => resolve({ ok: false }), timeoutMs); });
    try {
      return await Promise.race([operation, timeout]);
    } finally {
      clearTimeout(timer);
    }
  };
}
