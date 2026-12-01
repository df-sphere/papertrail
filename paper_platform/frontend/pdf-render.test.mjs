import assert from "node:assert/strict";
import test from "node:test";
import { renderPdfPage } from "./src/pdfRender.ts";

function deferred() {
  let resolve, reject;
  const promise = new Promise((yes, no) => {
    resolve = yes;
    reject = no;
  });
  return { promise, resolve, reject };
}
const tick = () => new Promise((resolve) => setImmediate(resolve));
function fixture({ gray = true, ratio = 2 } = {}) {
  const loaded = deferred(),
    rendered = deferred();
  const calls = [],
    buffer = { width: 0, height: 0 };
  const canvas = {
    width: 9,
    height: 7,
    getContext: () => ({
      drawImage: (...args) =>
        calls.push(["copy", buffer.width, buffer.height, ...args]),
    }),
  };
  let renderOptions;
  const source = {
    getViewport: ({ scale }) => ({ width: 100 * scale, height: 200 * scale }),
    render: (options) => {
      renderOptions = options;
      return {
        promise: rendered.promise,
        cancel: () => calls.push(["cancel"]),
      };
    },
  };
  const dispose = renderPdfPage({
    doc: { getPage: () => loaded.promise },
    page: 1,
    canvas,
    zoom: 1,
    ratio,
    gray,
    ready: () => calls.push(["ready"]),
    failed: (error) => calls.push(["error", error.message]),
    createCanvas: () => buffer,
  });
  return {
    loaded,
    rendered,
    source,
    calls,
    canvas,
    buffer,
    dispose,
    options: () => renderOptions,
  };
}

test("only completed gray PDF pixels reach the visible canvas", async () => {
  const f = fixture();
  f.loaded.resolve(f.source);
  await tick();
  assert.equal(f.options().canvas, f.buffer);
  assert.deepEqual(f.options().pageColors, {
    background: "#303438",
    foreground: "#edf0f2",
  });
  assert.deepEqual(f.options().transform, [2, 0, 0, 2, 0, 0]);
  assert.equal(f.canvas.width, 9);
  assert.deepEqual(f.calls, []);
  const dimensions = [f.buffer.width, f.buffer.height];
  f.rendered.resolve();
  await tick();
  assert.deepEqual(
    f.calls.map((c) => c[0]),
    ["copy", "ready"],
  );
  assert.deepEqual([f.canvas.width, f.canvas.height], dimensions);
  assert.equal(f.buffer.width, 0);
  f.dispose();
  assert.deepEqual(f.calls.map((c) => c[0]), ["copy", "ready"],
    "Unmounting a completed page must not cancel an already released PDF.js canvas");
});

test("original/light colors do not receive gray conversion", async () => {
  const f = fixture({ gray: false, ratio: 1 });
  f.loaded.resolve(f.source);
  await tick();
  assert.equal(f.options().pageColors, undefined);
  assert.equal(f.options().transform, undefined);
  f.rendered.resolve();
  await tick();
  assert.equal(f.calls.at(-1)[0], "ready");
});

test("superseded page loads never start rendering", async () => {
  const f = fixture();
  f.dispose();
  f.loaded.resolve(f.source);
  await tick();
  assert.equal(f.options(), undefined);
  assert.deepEqual(f.calls, []);
});

test("cancelled renders cannot replace newer PDF pixels or report readiness", async () => {
  const f = fixture();
  f.loaded.resolve(f.source);
  await tick();
  f.dispose();
  f.rendered.resolve();
  await tick();
  assert.deepEqual(f.calls, [["cancel"]]);
  assert.equal(f.canvas.width, 9);
  assert.equal(f.buffer.width, 0);
});

test("render failures leave the visible canvas untouched and release the buffer", async () => {
  const f = fixture();
  f.loaded.resolve(f.source);
  await tick();
  f.rendered.reject(new Error("Failed PDF"));
  await tick();
  assert.deepEqual(f.calls, [["error", "Failed PDF"]]);
  assert.equal(f.canvas.width, 9);
  assert.equal(f.buffer.width, 0);
});
