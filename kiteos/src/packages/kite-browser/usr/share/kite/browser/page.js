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
  const every = (what) => Document.prototype.querySelectorAll.call(document, what);       // (a page may have a form of that name)
  const words = (e) => (e.isContentEditable ? e.textContent : e.value) || "";

  // --- a field that was ever one for a password stays one, whatever "show the password" makes of it ---
  const hidden = new WeakSet();
  // (some banks have an ordinary field with dots by its style, so that no browser takes it for one)
  const dotted = (e) => { const how = getComputedStyle(e).webkitTextSecurity; return !!how && how !== "none"; };
  const secret = (e) => { if (e.type === "password" || !hidden.has(e) && dotted(e)) hidden.add(e); return hidden.has(e); };
  const remember = (event) => {
    for (const e of every("input[type=password]")) hidden.add(e);
    const at = event.composedPath()[0];                 // (in a shadow tree the line above does not reach)
    if (at instanceof HTMLInputElement) secret(at);
    if (at instanceof Element && at.getRootNode() instanceof ShadowRoot) for (const e of at.getRootNode().querySelectorAll("input[type=password]")) hidden.add(e);
  };
  for (const kind of ["touchstart", "mousedown", "focusin", "keydown"]) addEventListener(kind, remember, { capture: true, passive: true });

  // --- something of the page is on the screen ---
  if (top && window.PerformanceObserver) {
    new PerformanceObserver((_list, me_) => { me_.disconnect(); say("drawn", true); }).observe({ type: "paint", buffered: true });
  }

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
    for (const e of typed) if (Node.prototype.contains.call(event.target, e)) typed.delete(e);
    tell();
  }, { capture: true, passive: true });
  // A chat empties its field by script when it has sent: look again then.
  addEventListener("keyup", (event) => { if (typed.size && event.key === "Enter") setTimeout(tell, 300); }, { capture: true, passive: true });
  addEventListener("click", () => { if (typed.size) setTimeout(tell, 300); }, { capture: true, passive: true });

  // --- the keyboard came up and the page got shorter: the field stays in sight ---
  addEventListener("resize", () => {
    let e = document.activeElement;
    while (e && e.shadowRoot && e.shadowRoot.activeElement) e = e.shadowRoot.activeElement;
    if (!e || !(editable(e) || e.tagName === "IFRAME")) return;
    requestAnimationFrame(() => {
      const r = e.getBoundingClientRect();
      if (r.bottom > innerHeight - 12 || r.top < 12) e.scrollIntoView({ block: r.height < innerHeight - 24 ? "center" : "nearest", behavior: "instant" });
    });
  }, { passive: true });

  // --- a field for a picture that wants it from the camera ---
  addEventListener("click", (event) => {
    const e = event.composedPath()[0];
    if (e instanceof HTMLInputElement && e.type === "file" && e.hasAttribute("capture")) say("capture", true);
  }, { capture: true, passive: true });

  // --- a finger that stays: the link, the picture or the words under it ---
  let hold = 0, from = null;
  const drop = () => { clearTimeout(hold); hold = 0; };
  const swallow = (event) => { event.preventDefault(); event.stopImmediatePropagation(); };
  const under = (x, y) => {
    const e = document.elementFromPoint(x, y);
    if (!e || editable(e)) return null;
    const link = e.closest("a[href]"), image = e.closest("img, picture, video");
    const media = image && image.tagName === "VIDEO" ? image.currentSrc : "";
    const img = image && image.tagName !== "VIDEO" ? (image.tagName === "IMG" ? image : image.querySelector("img")) : null;
    const found = { link: link ? String(link.href.baseVal || link.href) : "", words: link ? link.textContent.trim().slice(0, 200) : "",
                    image: img ? img.currentSrc || img.src : "", media: media.startsWith("blob:") ? "" : media };
    if (found.link || found.image || found.media) return found;
    const place = document.caretRangeFromPoint && document.caretRangeFromPoint(x, y);
    if (!place || place.startContainer.nodeType !== 3) return null;
    const text = place.startContainer.data, at = place.startOffset;
    const start = text.slice(0, at).search(/[^\s.,;:!?()"'\u201c\u201d]+$/), rest = text.slice(at).search(/[\s.,;:!?()"'\u201c\u201d]|$/);
    const word = text.slice(start < 0 ? at : start, at + rest);
    let block = place.startContainer.parentElement;
    while (block && getComputedStyle(block).display.startsWith("inline")) block = block.parentElement;
    if (!word || !block) return null;
    const range = document.createRange();
    range.setStart(place.startContainer, start < 0 ? at : start);
    range.setEnd(place.startContainer, at + rest);
    getSelection().removeAllRanges();
    getSelection().addRange(range);
    return { word: word.slice(0, 200), block: block.innerText.trim().slice(0, 20000), marked: top && !getSelection().isCollapsed ? "yes" : "" };
  };
  addEventListener("touchstart", (event) => {
    drop();
    if (!event.isTrusted || event.touches.length !== 1) return;
    const { clientX: x, clientY: y } = event.touches[0];
    from = [x, y];
    hold = setTimeout(() => {
      hold = 0;
      const found = under(x, y);
      if (!found) return;
      addEventListener("touchend", swallow, { capture: true, once: true, passive: false });
      say("held", found);
    }, 500);
  }, { capture: true, passive: true });
  addEventListener("touchmove", (event) => {
    if (hold && Math.hypot(event.touches[0].clientX - from[0], event.touches[0].clientY - from[1]) > 10) drop();
  }, { capture: true, passive: true });
  for (const kind of ["touchend", "touchcancel", "scroll"]) addEventListener(kind, drop, { capture: true, passive: true });

  // --- words chosen with two handles: they are drawn by the browser (choose.py), this says where, in parts of the width ---
  let choosing = false, fixed = null, telling = false;
  const seen = () => window.visualViewport || { offsetLeft: 0, offsetTop: 0, scale: 1, width: innerWidth, height: innerHeight };
  const ends = () => {
    const s = getSelection();
    if (!s.rangeCount || s.isCollapsed) return null;
    const range = s.getRangeAt(0), rects = [...range.getClientRects()].filter((r) => r.width > 0);
    if (!rects.length) return null;
    const v = seen(), a = rects[0], z = rects[rects.length - 1];
    const x = (n) => (n - v.offsetLeft) / v.width, y = (n) => (n - v.offsetTop) / v.width;
    return [x(a.left), y(a.top), y(a.bottom), x(z.right), y(z.top), y(z.bottom)];
  };
  const where = () => {
    if (!choosing || telling) return;
    telling = true;
    requestAnimationFrame(() => { telling = false; if (choosing) say("chosen", ends()); });
  };
  if (top) {
    document.addEventListener("selectionchange", where);
    for (const kind of ["scroll", "resize"]) addEventListener(kind, where, { capture: true, passive: true });
  }
  const choose = {
    choose(on) { choosing = on; if (on) where(); else getSelection().removeAllRanges(); },
    // the handle that is taken; the words keep their other end
    take(first) {
      const s = getSelection();
      if (!s.rangeCount) return;
      const r = s.getRangeAt(0);
      fixed = first ? [r.endContainer, r.endOffset] : [r.startContainer, r.startOffset];
    },
    drag(px, py) {
      const v = seen(), x = px * v.width + v.offsetLeft, y = py * v.width + v.offsetTop;
      const edge = 40 / v.scale;
      if (y > v.offsetTop + v.height - edge) scrollBy({ top: 12, behavior: "instant" });
      else if (y < v.offsetTop + edge) scrollBy({ top: -12, behavior: "instant" });
      const place = document.caretRangeFromPoint(x, Math.max(1, Math.min(y, innerHeight - 1)));
      if (!fixed || !place || place.startContainer.nodeType !== 3) return;
      if (place.startContainer === fixed[0] && place.startOffset === fixed[1]) return;       // never nothing
      getSelection().setBaseAndExtent(fixed[0], fixed[1], place.startContainer, place.startOffset);
    },
    scroll(d) { scrollBy({ top: d * seen().width, behavior: "instant" }); },
    paragraph() {
      const s = getSelection();
      if (!s.rangeCount) return;
      let block = s.getRangeAt(0).commonAncestorContainer;
      if (block.nodeType === 3) block = block.parentElement;
      while (block.parentElement && getComputedStyle(block).display.startsWith("inline")) block = block.parentElement;
      s.selectAllChildren(block);
    },
    words() { return getSelection().toString().slice(0, 200000); }
  };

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
  const private_ = (e) => secret(e) || /password|cc-|one-time-code/.test(e.autocomplete || "")
    || /passw|pwd|\bpin\b|\botp\b|cvc|cvv|card.?n|cardno|iban|secret|one.?time/i.test(`${e.name || ""} ${e.id || ""}`);
  const fields = () => [...every("input:not([type=hidden],[type=file],[type=password]), textarea, select")].slice(0, 500);
  globalThis.kite = Object.freeze({
    ...choose, secret, dotted,
    state() {
      return JSON.stringify({
        o: location.protocol + "//" + location.host, x: scrollX, y: scrollY, h: document.documentElement.scrollHeight,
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
