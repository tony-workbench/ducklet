// The few choices this browser keeps (sounds, reactions, the demo's friend). Private mode may refuse: then they
// last as long as the page.

export function recall(key, store = () => localStorage) {
  try {
    return store().getItem(key) || '';
  } catch {
    return '';
  }
}

export function keep(key, value, store = () => localStorage) {
  try {
    store().setItem(key, value);
  } catch {
    /* private mode */
  }
}
