// A process shutdown deadline, not a guarantee that in-flight work is saved.
// Dependencies are injected so the race between completion and timeout is testable.
export function createBoundedShutdown({drain, force, finish, timeoutMs = 15000,
  setTimer = setTimeout, clearTimer = clearTimeout}) {
  if (typeof drain !== 'function' || typeof force !== 'function' || typeof finish !== 'function' ||
      !Number.isSafeInteger(timeoutMs) || timeoutMs < 1 || timeoutMs > 60000 ||
      typeof setTimer !== 'function' || typeof clearTimer !== 'function') {
    throw new Error('invalid shutdown coordinator configuration');
  }
  let started = false, completed = false;
  function begin(signal) {
    if (started) return false;
    started = true;
    const timer = setTimer(() => {
      if (completed) return;
      completed = true;
      try { force(); } catch { /* bounded shutdown must still finish */ }
      finish(1);
    }, timeoutMs);
    Promise.resolve().then(() => completed ? undefined : drain(signal)).then(
      () => {
        if (completed) return;
        completed = true;
        clearTimer(timer);
        finish(0);
      },
      () => {
        if (completed) return;
        completed = true;
        clearTimer(timer);
        finish(1);
      },
    );
    return true;
  }
  return {begin};
}
