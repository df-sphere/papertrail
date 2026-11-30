// Loading/creation should fail visibly rather than leave the dialog locked.
// A timed-out write may still finish on the server; callers retain its request ID.
export class StagingTimeout extends Error {}

export function stagingRequest<T>(operation: (signal: AbortSignal) => Promise<T>, timeoutMs = 20000, signal?: AbortSignal): Promise<T> {
  return new Promise((resolve, reject) => {
    const controller = new AbortController();
    if (signal?.aborted) { reject(new DOMException("Loading cancelled", "AbortError")); return; }
    function cancelled() {
      clearTimeout(timer);
      signal?.removeEventListener("abort", cancelled);
      reject(new DOMException("Loading cancelled", "AbortError"));
      controller.abort();
    }
    const timer = setTimeout(() => {
      signal?.removeEventListener("abort", cancelled);
      reject(new StagingTimeout("The staging request is taking too long. Check your connection and retry. If a proposal was saved, retrying the same creation opens it without creating a duplicate."));
      controller.abort();
    }, timeoutMs);
    signal?.addEventListener("abort", cancelled, {once: true});
    const cleanup = () => { clearTimeout(timer); signal?.removeEventListener("abort", cancelled); };
    Promise.resolve().then(() => {
      if (controller.signal.aborted) throw new DOMException("Loading cancelled", "AbortError");
      return operation(controller.signal);
    }).then(
      value => { cleanup(); resolve(value); },
      error => { cleanup(); reject(error); },
    );
  });
}

// Read-only callers may recover one stalled connection. Writes deliberately use
// stagingRequest directly and retain their explicit idempotent retry workflow.
export async function stagingRead<T>(operation: (signal: AbortSignal) => Promise<T>, {
  signal, onRetry, label = "proposal list", timeoutMs = 20000,
}: {signal?: AbortSignal; onRetry?: () => void; label?: string; timeoutMs?: number} = {}): Promise<T> {
  for (let attempt = 0; ; attempt++) {
    try { return await stagingRequest(operation, timeoutMs, signal); }
    catch (error) {
      if (signal?.aborted || (error as Error).name === "AbortError") throw error;
      const status = (error as {status?: number}).status;
      const transient = error instanceof StagingTimeout || error instanceof TypeError || [502, 503, 504].includes(status || 0);
      if (!transient) throw error;
      if (attempt === 1) throw new Error(`The ${label} could not be loaded after retrying. Check your connection to Papertrail, then retry loading. Your saved work is unchanged.`);
      onRetry?.();
    }
  }
}
