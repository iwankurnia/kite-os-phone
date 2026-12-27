// Before the site's own scripts, in the page, its frames and its workers: a
// notification goes to KiteOS instead of to Brave's own sender, which would
// call itself Brave and take the message away again when it ends. And a page
// that nobody sees gets its first animation frames, or some never begin (the
// end of this file). Everything else is left as it is. KITE is put in by kite-webapp: the name of the way
// out (Runtime.addBinding), which is taken from sight before the site can see it.
(() => {
  const out = globalThis["KITE"];
  if (typeof out !== "function") return;
  delete globalThis["KITE"];
  const tell = (what) => { try { out(JSON.stringify(what)); } catch (e) {} };
  const Real = globalThis.Notification;
  const shown = new Map();              // id -> what getNotifications() gives back
  let number = 0;
  const seed = Math.random().toString(36).slice(2, 10);
  const cut = (v, n) => {               // never half a character at the end
    const s = String(v === undefined || v === null ? "" : v).slice(0, n);
    return s.toWellFormed ? s.toWellFormed() : s;
  };
  const here = () => (globalThis.location && location.href) || "";

  // the address a message leads to, when it says so in one of the usual ways
  const address = (o) => {
    const d = o.data;
    const found = [o.navigate, d];
    if (d && typeof d === "object") {
      const m = d.FCM_MSG || d;
      found.push(d.url, d.link, d.href, d.navigate, d.targetUrl, d.launchUrl, d.click_action, d.path,
                 m.fcmOptions && m.fcmOptions.link, m.notification && m.notification.click_action,
                 d.data && d.data.url, d.notification && d.notification.navigate,
                 d.onActionClick && d.onActionClick.default && d.onActionClick.default.url);
    }
    for (const one of found) {
      if (typeof one !== "string" || !/^(https?:\/\/|\/)/.test(one)) continue;
      try {
        const url = new URL(one, here());
        if (url.origin === location.origin) return url.href.slice(0, 2000);
      } catch (e) {}
    }
    return "";
  };

  // the picture (a face, mostly), read by the site itself, small ones only
  const picture = async (icon) => {
    if (!icon) return "";
    try {
      const url = new URL(icon, here()).href;
      const get = fetch(url).then(async (r) => {
        const b = r.ok ? await r.blob() : null;
        if (!b || b.size > 300000) return "";
        const a = new Uint8Array(await b.arrayBuffer());
        let s = "";
        for (let i = 0; i < a.length; i += 8192) s += String.fromCharCode.apply(null, a.subarray(i, i + 8192));
        return btoa(s);
      });
      return await Promise.race([get, new Promise((done) => setTimeout(done, 1500, ""))]);
    } catch (e) { return ""; }
  };

  const show = async (title, o, id) => {
    const icon = await picture(o.icon || o.image);
    tell({ k: "show", id: id, title: cut(title, 300), body: cut(o.body, 2000), tag: cut(o.tag, 200), url: address(o),
           icon: icon, keep: !!o.requireInteraction });
  };

  const thing = (title, o, id) => {
    const n = new EventTarget();
    if (Real) Object.setPrototypeOf(n, Real.prototype);
    const own = { title: cut(title, 300), body: cut(o.body, 2000), tag: cut(o.tag, 200), icon: cut(o.icon, 2000),
                  image: cut(o.image, 2000), badge: cut(o.badge, 2000), lang: cut(o.lang, 50), dir: o.dir || "auto",
                  data: o.data === undefined ? null : o.data, silent: o.silent === undefined ? null : o.silent,
                  requireInteraction: !!o.requireInteraction, renotify: !!o.renotify, actions: o.actions || [],
                  vibrate: [], timestamp: Number(o.timestamp) || Date.now(), onclick: null, onshow: null, onclose: null, onerror: null };
    for (const k in own) Object.defineProperty(n, k, { value: own[k], writable: k.startsWith("on"), enumerable: true, configurable: true });
    const fire = (type) => {
      const e = new Event(type);
      n.dispatchEvent(e);
      if (typeof n["on" + type] === "function") try { n["on" + type].call(n, e); } catch (err) { setTimeout(() => { throw err; }); }
    };
    Object.defineProperty(n, "close", { value: () => {
      if (!shown.delete(id)) return;
      tell({ k: "close", id: id });
      setTimeout(fire, 0, "close");
    } });
    if (own.tag) for (const [k, v] of shown) if (v.tag === own.tag) shown.delete(k);
    shown.set(id, n);
    if (shown.size > 200) shown.delete(shown.keys().next().value);
    return [n, fire];
  };

  if (Real) {
    globalThis.Notification = new Proxy(Real, {
      construct(_t, args) {
        if (!args.length) throw new TypeError("Failed to construct 'Notification': 1 argument required, but only 0 present.");
        const o = args[1] || {};
        if (Real.permission !== "granted") return new Real(...args);
        const id = seed + "-" + (++number);
        const [n, fire] = thing(args[0], o, id);
        show(args[0], o, id).then(() => fire("show"));
        return n;
      }
    });
    Object.defineProperty(Real.prototype, "constructor", { value: globalThis.Notification, configurable: true, writable: true });
  }
  // the number on the app's icon (unread, mostly)
  for (const kind of ["Navigator", "WorkerNavigator"]) {
    const p = globalThis[kind] && globalThis[kind].prototype;
    if (!p || !p.setAppBadge) continue;
    p.setAppBadge = function setAppBadge(n) {
      tell({ k: "badge", id: "", n: arguments.length ? Math.max(0, Math.min(99999, Math.floor(Number(n) || 0))) : 1 });
      return Promise.resolve();
    };
    p.clearAppBadge = function clearAppBadge() { tell({ k: "badge", id: "", n: 0 }); return Promise.resolve(); };
  }
  const Reg = globalThis.ServiceWorkerRegistration;
  if (Reg && Reg.prototype.showNotification) {
    const real = Reg.prototype.showNotification;
    Reg.prototype.showNotification = function showNotification(title, options) {
      if (!arguments.length || (Real && Real.permission !== "granted")) return real.apply(this, arguments);
      const id = seed + "-" + (++number);
      const o = options || {};
      thing(title, o, id);
      return show(title, o, id);
    };
    Reg.prototype.getNotifications = function getNotifications(filter) {
      const tag = filter && filter.tag;
      return Promise.resolve([...shown.values()].filter((n) => !tag || n.tag === tag));
    };
  }

  // The number of unread ones at the beginning of the title, "(3) Chat" or "Inbox (3) - ..." (rules.count_of): told when
  // there are more, and when there have been fewer for a minute. A title that blinks ("(1) Chat", "Ann wrote") is told once.
  if (typeof document !== "undefined" && globalThis.top === globalThis) {
    let sent = 0, fewer = -1, since = 0, title = null;
    const count = (t) => {
      const m = /^\((\d{1,4})\+?\)/.exec(t) || /^\p{L}+ \((\d{1,4})\+?\)\s*[-\u2013\u2014|\u00b7\u2022]/u.exec(t);
      const n = m ? Number(m[1]) : 0;
      return n >= 1900 && n < 2100 ? 0 : n;
    };
    const say = (n) => { sent = n; fewer = -1; tell({ k: "count", id: "", n: n }); };
    const look = () => {
      const n = count(document.title.trim().slice(0, 80)), now = performance.now();
      if (fewer >= 0 && now - since > 60000) say(fewer);
      if (n > sent) say(n);
      else if (n === sent) fewer = -1;
      else { if (fewer < 0) since = now; fewer = n; }
    };
    const words = new MutationObserver(look);
    const find = () => {
      const t = document.querySelector("head > title");
      if (t === title) return;
      words.disconnect();
      title = t;
      if (t) words.observe(t, { childList: true, characterData: true, subtree: true });
      look();
    };
    const head = new MutationObserver(find);
    const begin = () => {
      if (!document.head) return;
      page.disconnect();
      head.observe(document.head, { childList: true });
      find();                             // (its title may have come with it)
    };
    const page = new MutationObserver(begin);
    page.observe(document, { childList: true, subtree: true });
    begin();
  }

  // A hidden page gets no animation frames at all, and some sites wait for one or two before they do anything: Telegram's
  // second client stood still, without a connection. In a tab they were seen once at the start. So the first frames are
  // given here, without anything being drawn; after that the page rests as every hidden one does.
  const real = globalThis.requestAnimationFrame;
  if (typeof document !== "undefined" && real) {
    let left = 200, number = 1e9;
    const waiting = new Map(), way = new MessageChannel(), cancel = globalThis.cancelAnimationFrame;
    way.port1.onmessage = (e) => {
      const step = waiting.get(e.data);
      waiting.delete(e.data);
      if (step) step(performance.now());
    };
    globalThis.requestAnimationFrame = function requestAnimationFrame(step) {
      if (document.visibilityState !== "hidden" || left <= 0 || typeof step !== "function") return real.call(globalThis, step);
      left--;
      waiting.set(++number, step);
      way.port2.postMessage(number);
      return number;
    };
    globalThis.cancelAnimationFrame = function cancelAnimationFrame(n) {
      if (!waiting.delete(n)) cancel.call(globalThis, n);
    };
  }
})();
