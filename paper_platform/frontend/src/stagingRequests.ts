// Loading/creation should fail visibly rather than leave the dialog locked.
// A timed-out write may still finish on the server; callers retain its request ID.
export function stagingRequest<T>(operation: (signal: AbortSignal) => Promise<T>, timeoutMs = 20000): Promise<T> {
  return new Promise((resolve, reject) => {
    const controller = new AbortController();
    const timer = setTimeout(() => {
      reject(new Error("The staging request is taking too long. Check your connection and retry. If a proposal was saved, retrying the same creation opens it without creating a duplicate."));
      controller.abort();
    }, timeoutMs);
    Promise.resolve().then(() => operation(controller.signal)).then(
      value => { clearTimeout(timer); resolve(value); },
      error => { clearTimeout(timer); reject(error); },
    );
  });
}
