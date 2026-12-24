// The little of a browser that a module needs just to be imported. Import this first.

const listens = { addEventListener() {}, removeEventListener() {} };
globalThis.document ??= { documentElement: { dataset: {} }, ...listens };
globalThis.window ??= { ...listens };
