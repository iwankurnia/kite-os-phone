// Hides links and pictures by the beginning of their address or words, from the lists: thousands of them, which
// the engine would ask about one by one. In our own world of the page, only while Shields are up. LISTS is put in
// by filters.py: {href|title|alt: {whole: [...], starts: [...]}}, small letters, no beginning inside another.
(function (lists) {
  "use strict";
  const kinds = Object.entries(lists).map(([name, l]) => [name, new Set(l.whole), l.starts.sort()]);
  const begins = (starts, words) => {
    let low = 0, high = starts.length;
    while (low < high) { const mid = (low + high) >> 1; if (starts[mid] <= words) low = mid + 1; else high = mid; }
    return low > 0 && words.startsWith(starts[low - 1]);
  };
  const look = (e) => {
    for (const [name, whole, starts] of kinds) {
      const words = e.getAttribute(name);
      if (!words) continue;
      const small = words.toLowerCase();
      if (whole.has(small) || begins(starts, small)) { e.style.setProperty("display", "none", "important"); return; }
    }
  };
  let waiting = [], timer = 0;
  const go = () => {
    timer = 0;
    const now = waiting;
    waiting = [];
    for (const e of now) {
      if (!e.isConnected) continue;
      if (e.matches("a, img")) look(e);
      for (const inner of e.querySelectorAll("a, img")) look(inner);
    }
  };
  new MutationObserver((changes) => {
    for (const change of changes) for (const e of change.addedNodes) if (e.nodeType === 1) waiting.push(e);
    if (waiting.length && !timer) timer = setTimeout(go, 100);
  }).observe(document, { childList: true, subtree: true });
})(LISTS);
