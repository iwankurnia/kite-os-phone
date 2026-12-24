// Runs beside every page in a world of its own ("kite"): it sees the page's
// elements, the page sees nothing of it, and only this world has the way to
// the browser. Whatever it reports is about comfort only, never about trust:
// a page that lies to it can at most keep its own tab from being let go.
(function () {
  "use strict";
  if (globalThis.kite) return;
  const top = window === window.top;
  const me = Math.random().toString(36).slice(2);       // this frame: each has its own fields
  const say = (kind, value) => {
    try { webkit.messageHandlers.kite.postMessage(JSON.stringify([kind, value, me])); } catch (e) { /* going away */ }
  };
  const editable = (e) => e instanceof Element && (e.isContentEditable || e.matches("textarea, input:not([type=button],[type=submit],[type=reset],[type=image],[type=hidden],[type=file],[type=range],[type=color],[type=checkbox],[type=radio])"));
  const words = (e) => (e.isContentEditable ? e.textContent : e.value) || "";

  // --- text that is typed and not sent ---
  let unsent = false;
  const typed = new Set();
  const tell = () => {
    for (const e of typed) if (!e.isConnected || words(e).trim() === "") typed.delete(e);
    const now = typed.size > 0;
    if (now !== unsent) say("unsent", unsent = now);
  };
  addEventListener("input", (event) => {
    if (!event.isTrusted) return;
    const e = event.composedPath()[0];
    if (!editable(e)) return;
    if (words(e).trim() === "") typed.delete(e); else typed.add(e);
    tell();
  }, { capture: true, passive: true });
  addEventListener("submit", (event) => {
    for (const e of typed) if (event.target.contains(e)) typed.delete(e);
    tell();
  }, { capture: true, passive: true });
  // A chat empties its field by script when it has sent: look again then.
  addEventListener("keyup", (event) => { if (typed.size && event.key === "Enter") setTimeout(tell, 300); }, { capture: true, passive: true });
  addEventListener("click", () => { if (typed.size) setTimeout(tell, 300); }, { capture: true, passive: true });

  // --- the bars give way while one reads on ---
  if (top) {
    let last = scrollY, turn = scrollY, shown = true, waiting = false;
    const look = () => {
      waiting = false;
      const now = Math.max(0, scrollY), end = document.documentElement.scrollHeight - innerHeight;
      if ((now > last) !== (last > turn)) turn = last;
      last = now;
      let want = shown;
      if (now < 40 || now > end - 8) want = true;
      else if (now - turn > 48) want = false;
      else if (turn - now > 24) want = true;
      if (want !== shown) say("bars", shown = want);
    };
    addEventListener("scroll", () => { if (!waiting) { waiting = true; requestAnimationFrame(look); } }, { passive: true });
  }

  // --- how the tab was left, for when it loads again ---
  const private_ = (e) => e.type === "password" || /password|cc-|one-time-code/.test(e.autocomplete || "");
  const fields = () => [...document.querySelectorAll("input:not([type=hidden],[type=file],[type=password]), textarea, select")].slice(0, 500);
  globalThis.kite = Object.freeze({
    state() {
      return JSON.stringify({
        x: scrollX, y: scrollY, h: document.documentElement.scrollHeight,
        f: fields().map((e, n) => [n, e.name || e.id || "", e.type, private_(e) ? null
          : e.type === "checkbox" || e.type === "radio" ? e.checked : e.value])
          .filter(([n, , type, v]) => v !== null && v !== "" && v !== false).slice(0, 200)
      });
    },
    restore(text) {
      const was = JSON.parse(text);
      const fill = () => { const all = fields(); for (const [n, name, type, value] of was.f || []) {
        const e = all[n];
        if (!e || (e.name || e.id || "") !== name || e.type !== type) continue;
        if (typeof value === "boolean") e.checked = value;
        else if (!e.value || e.value === e.defaultValue) e.value = value;
      } };
      if (document.readyState === "loading") addEventListener("DOMContentLoaded", fill, { once: true }); else fill();
      // The page may grow while pictures arrive: until it is long enough, or somebody touches it.
      let tries = 0, stop = false;
      const end = () => { stop = true; };
      for (const kind of ["touchstart", "wheel", "keydown"]) addEventListener(kind, end, { once: true, passive: true });
      const there = () => requestAnimationFrame(() => requestAnimationFrame(() => say("there", true)));
      const go = () => {
        if (stop) return there();
        if (document.body) scrollTo({ left: was.x, top: was.y, behavior: "instant" });
        if (document.body && Math.abs(scrollY - was.y) <= 2) return there();
        if (++tries < 80) setTimeout(go, 100); else there();
      };
      go();
    }
  });
})();
