// In the pages of web apps only, among their own scripts and before them: what a page without a window needs, and what
// WebKit tells nobody else. WAY is put in by behind.py: the name of an event nobody else knows; page.js hears it in its
// own world, so nothing of ours can be seen or called here (docs/WEBAPPS.md). All a page could do with it is to say of
// itself what it may say anyway.
(() => {
  const way = "WAY", send = document.dispatchEvent.bind(document), Say = CustomEvent, text = JSON.stringify;
  const tell = (what) => { try { send(new Say(way, { detail: text(what) })); } catch (e) {} };
  // somebody waits for this page to fall quiet: until when each piece is told. (One that begins unseen is being looked at.)
  let watched = document.visibilityState === "hidden" ? 120000 : 0;

  // A message's address, when it says one in a usual way: a tap opens it, also when this page has long gone.
  const Real = globalThis.Notification;
  const address = (o) => {
    const d = o && o.data;
    const found = [o && o.navigate, d];
    if (d && typeof d === "object") found.push(d.url, d.link, d.href, d.navigate, d.targetUrl, d.launchUrl, d.click_action, d.path, d.data && d.data.url);
    for (const one of found) {
      if (typeof one !== "string" || !/^(https?:\/\/|\/)/.test(one)) continue;
      try {
        const url = new URL(one, location.href);
        if (url.origin === location.origin) return url.href.slice(0, 2000);
      } catch (e) {}
    }
    return "";
  };
  if (Real) {
    globalThis.Notification = new Proxy(Real, {
      construct(target, args, by) {
        try {
          const url = address(args[1]);
          if (url) tell(["url", String(args[0]).slice(0, 300), url]);
        } catch (e) {}
        return Reflect.construct(target, args, by === globalThis.Notification ? target : by);
      }
    });
    Object.defineProperty(Real.prototype, "constructor", { value: globalThis.Notification, configurable: true, writable: true });
  }

  // "By its service worker": WebKit would show such a message itself, as the browser's. Without a push service it is the page that sends it.
  const Reg = globalThis.ServiceWorkerRegistration;
  if (Reg && Real && Reg.prototype.showNotification) {
    const shown = Reg.prototype.showNotification;
    Reg.prototype.showNotification = function showNotification(title, o) {
      if (!arguments.length || Real.permission !== "granted") return shown.apply(this, arguments);
      tell(["note", { title: String(title).slice(0, 300), body: String((o && o.body) || "").slice(0, 2000), tag: String((o && o.tag) || "").slice(0, 200), url: address(o) }]);
      return Promise.resolve();
    };
  }

  // Connections: WebKit names them to nobody. How many are open, and while somebody waits, how large what comes is.
  let number = 0;
  const follow = (what, kind) => {
    const id = ++number;
    tell(["open", id, kind]);
    const size = (d) => typeof d === "string" ? d.length : d ? d.size || d.byteLength || 0 : 0;
    what.addEventListener("message", (e) => { if (performance.now() < watched) tell(["piece", id, size(e.data)]); });
    what.addEventListener(kind === "socket" ? "close" : "error", () => tell(["shut", id]));
  };
  for (const [name, kind] of [["WebSocket", "socket"], ["EventSource", "events"]]) {
    const Own = globalThis[name];
    if (!Own) continue;
    globalThis[name] = new Proxy(Own, {
      construct(target, args, by) {
        const made = Reflect.construct(target, args, by === globalThis[name] ? target : by);
        try { follow(made, kind); } catch (e) {}
        return made;
      }
    });
    Object.defineProperty(Own.prototype, "constructor", { value: globalThis[name], configurable: true, writable: true });
  }
  // What a worker does cannot be seen at all: that there is one is told, and its page gets a chat's time.
  for (const name of ["Worker", "SharedWorker"]) {
    const Own = globalThis[name];
    if (Own) globalThis[name] = new Proxy(Own, { construct(target, args, by) { tell(["worker"]); return Reflect.construct(target, args, by === globalThis[name] ? target : by); } });
  }

  // The number on the app's icon: WebKitGTK has no such thing, but an app that was added may say one.
  const badge = (n) => { tell(["badge", n]); return Promise.resolve(); };
  if (!navigator.setAppBadge) {
    Object.defineProperty(Navigator.prototype, "setAppBadge", { configurable: true, writable: true, value: function setAppBadge(n) {
      return badge(arguments.length ? Math.max(0, Math.min(99999, Math.floor(Number(n) || 0))) : 1); } });
    Object.defineProperty(Navigator.prototype, "clearAppBadge", { configurable: true, writable: true, value: function clearAppBadge() { return badge(0); } });
  }

  // A page nobody sees gets no animation frames, and some begin only after one or two (Telegram): the first are given here.
  const real = globalThis.requestAnimationFrame, cancel = globalThis.cancelAnimationFrame;
  let left = 200, last = 1e9;
  const waiting = new Map(), line = new MessageChannel();
  line.port1.onmessage = (e) => { const step = waiting.get(e.data); waiting.delete(e.data); if (step) step(performance.now()); };
  globalThis.requestAnimationFrame = function requestAnimationFrame(step) {
    if (document.visibilityState !== "hidden" || left <= 0 || typeof step !== "function") return real.call(globalThis, step);
    left--;
    waiting.set(++last, step);
    line.port2.postMessage(last);
    return last;
  };
  globalThis.cancelAnimationFrame = function cancelAnimationFrame(n) { if (!waiting.delete(n)) cancel.call(globalThis, n); };

  // It is looked at again after a rest: its connections may be dead without its knowing. This is the browser's own word for that.
  document.addEventListener(way + "-look", (e) => {
    watched = performance.now() + Number(e.detail) * 1000;
    left = Math.max(left, 20);
    if (e.detail > 0) globalThis.dispatchEvent(new Event("online"));
  });
})();
