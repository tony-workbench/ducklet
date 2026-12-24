// A file that did not load is asked for once more, without a word. This runs before everything else and stands alone:
// it must work when the page's own scripts are what is missing. A screen's own files are asked for again in app.js.

(() => {
  const AGAIN_MS = 500;
  const later = (work) => setTimeout(work, AGAIN_MS);
  const isReload = () => performance.getEntriesByType('navigation')[0]?.type === 'reload';

  /** Loads the page once more. Some browsers remember a script that failed for as long as the page lives. */
  window.reloadOnce = () => {
    if (isReload()) return false;
    window.dispatchEvent(new Event('reload-once')); // the recorded demo keeps its place
    window.location.reload();
    return true;
  };

  const asked = new WeakSet();
  const missed = (event) => {
    const el = event.target;
    if (!(el instanceof Element) || asked.has(el)) return;
    asked.add(el);
    if (el.matches('script')) later(window.reloadOnce);
    else if (el.matches('img')) {
      later(() => {
        el.src = el.getAttribute('src');
      });
    } else if (el.matches('link[rel=stylesheet]:not([data-sheet])')) {
      later(() => {
        const again = el.cloneNode();
        asked.add(again);
        el.replaceWith(again);
      });
    }
  };
  window.addEventListener('error', missed, true);
})();
