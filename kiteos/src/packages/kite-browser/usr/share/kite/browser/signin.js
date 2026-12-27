// Saved passwords, the part beside a page (docs/BROWSER.md, "Passwords"). In every frame, in the browser's own world:
// it sees the page's fields, the page sees nothing of it. It tells the browser which kind of field a finger has gone
// into and what was sent with a sign-in; the browser answers this very frame, and only after a tap on one of its own
// buttons. Nothing it says is believed about WHERE it is: the browser knows that from WebKit.
//
// Elements are shared with the page, so nothing of them is trusted either: only events a person has caused count, and
// a form's own parts are asked for past what the page has named ("elements", "action" may be fields of it).
(function () {
  "use strict";
  if (globalThis.kiteSignin || !globalThis.kite) return;
  const handler = webkit.messageHandlers.kitesignin;
  if (!handler) return;
  const own = (kind, name) => Object.getOwnPropertyDescriptor(kind.prototype, name);
  const elementsOf = own(HTMLFormElement, "elements").get, setValue = own(HTMLInputElement, "value").set;
  const actionOf = own(HTMLFormElement, "action").get, attribute = Element.prototype.getAttribute;
  // (a form gives its fields' names precedence over everything a node can do: a field called "parentElement" would lead in a circle)
  const parentOf = own(Node, "parentElement").get, rootOf = Node.prototype.getRootNode, holds = Node.prototype.contains;
  const closest = Element.prototype.closest, boxOf = Element.prototype.getBoundingClientRect;
  const wide = own(Element, "clientWidth").get, high = own(Element, "clientHeight").get;
  // (and so does the page itself: a form called "createTreeWalker" stands before document.createTreeWalker)
  const kind = (root) => (root === document ? Document : root instanceof ShadowRoot ? ShadowRoot : Element).prototype;
  const part = (root, name) => { const how = Object.getOwnPropertyDescriptor(kind(root), name); return how && how.get ? how.get.call(root) : null; };
  const me = Math.random().toString(36).slice(2);  // this frame
  const chain = () => { try { return [...location.ancestorOrigins]; } catch (e) { return ["?"]; } };
  const say = (kind, more) => handler.postMessage(JSON.stringify({ kind, origin: self.origin, chain: chain(), ...more }));
  const tell = (kind, more) => { say(kind, more).catch(() => {}); };

  // --- fields ---
  const text = (e) => ["text", "email", "tel", ""].includes(e.type);
  const words = (e) => `${attribute.call(e, "name") || ""} ${attribute.call(e, "id") || ""} ${attribute.call(e, "placeholder") || ""} ${attribute.call(e, "aria-label") || ""}`.slice(0, 600);
  const says = (e) => (attribute.call(e, "autocomplete") || "").toLowerCase().split(/\s+/);
  const NOT = /otp|one.?time|2fa|mfa|captcha|cvc|cvv|csc|card|iban|verif|token|sms/i;
  const NAME = /user|login|log.?in|sign.?in|e.?mail|account|member|nick|phone|mobile|ident|\bid\b|pengguna|akun|surel|nama/i;
  const OTHER = /search|query|coupon|promo|city|street|address|zip|postal|first.?name|last.?name|full.?name|comment|subject|message|newsletter|subscri/i;
  const NEW = /sign.?up|regist|create|join|enrol|daftar|buat/i;
  const input = (e) => e instanceof HTMLInputElement;
  const secret = (e) => input(e) && kite.secret(e) && !says(e).some((w) => w === "one-time-code" || w.startsWith("cc-")) && !NOT.test(words(e));

  // Seen by a person: laid out, large enough to be a field, not see-through, not cut away, inside what can be scrolled to.
  // What cannot be noticed from here: something drawn over it that lets fingers through.
  const above = (e) => { const root = rootOf.call(e); return parentOf.call(e) || (root instanceof ShadowRoot ? root.host : null); };
  const visible = (e) => {
    if (!e.isConnected || !e.checkVisibility({ opacityProperty: true, visibilityProperty: true, contentVisibilityAuto: true })) return false;
    const r = e.getBoundingClientRect();
    if (r.width < 24 || r.height < 10 || r.right + scrollX < 8 || r.bottom + scrollY < 8) return false;
    const x = r.left + r.width / 2, y = r.top + r.height / 2, here = x > 0 && y > 0 && x < innerWidth && y < innerHeight;
    let clear = 1;
    for (let up = e; up; up = above(up)) {
      const style = getComputedStyle(up), faint = /opacity\(([\d.]+)(%?)\)/.exec(style.filter || "");
      clear *= parseFloat(style.opacity) * (faint ? parseFloat(faint[1]) / (faint[2] ? 100 : 1) : 1);
      if (clear < 0.2 || (up !== e && style.overflow !== "visible" && (wide.call(up) < 8 || high.call(up) < 8) && wide.call(up) + high.call(up) > 0)) return false;
      if (up !== part(document, "body") && up !== part(document, "documentElement") && (style.maskImage || style.webkitMaskImage || "none") !== "none") return false;
      // cut to a shape: on the screen the look at its middle tells; elsewhere only a shape that takes nothing away will do
      if (!here && !/^(none|inset\((0(px|%)? ?)+( ?round [^()]*)?\))$/.test(style.clipPath || "none")) return false;
      if (/rect\(0(?:px)?,? ?0(?:px)?,? ?0/.test(style.clip)) return false;
    }
    // What lies over its middle: itself, or something small that belongs to it (an icon, its label)
    if (here) {
      const root = rootOf.call(e), over = kind(root).elementFromPoint.call(root, x, y);
      if (over && over !== e && !holds.call(e, over)) {
        if (holds.call(over, e)) return getComputedStyle(e).pointerEvents === "none";       // (it is not there: cut away, or behind)
        const label = closest.call(over, "label"), box = boxOf.call(over);
        if (!(label && holds.call(label, e)) && box.width * box.height > 1.5 * r.width * r.height) return false;
      }
    }
    return true;
  };

  // Every field of the page, the open shadow trees too, in the order of the page
  const all = (root = document, found = [], budget = { left: 20000 }) => {
    const walker = Document.prototype.createTreeWalker.call(document, root, NodeFilter.SHOW_ELEMENT);
    for (let e = walker.nextNode(); e && budget.left-- > 0 && found.length < 400; e = walker.nextNode()) {
      if (input(e)) found.push(e);
      if (e.shadowRoot) all(e.shadowRoot, found, budget);
    }
    return found;
  };
  const together = (field) => {
    const form = field.form;                       // (an input's own: a page cannot rename it)
    if (form) return [...elementsOf.call(form)].filter(input);
    const loose = all().filter((e) => !e.form);
    if (!loose.includes(field)) return [field];
    // the nearest part of the page that has a password in it, when there is one
    for (let up = parentOf.call(field); up && up !== part(document, "body"); up = parentOf.call(up)) {
      const inside = loose.filter((e) => holds.call(up, e));
      if (inside.some(secret)) return inside;
    }
    return loose;
  };

  // What the fields around FIELD are for: { name, secrets: [now], fresh: [new and again], role }
  const read = (field, seen = visible) => {
    const near = together(field), form = field.form;
    const usable = near.filter((e) => !e.disabled && seen(e));
    const secrets = usable.filter((e) => secret(e) && !e.readOnly);
    const labelled = (word) => secrets.filter((e) => says(e).includes(word));
    let fresh = labelled("new-password"), now = labelled("current-password");
    const rest = secrets.filter((e) => !fresh.includes(e) && !now.includes(e));
    if (!fresh.length && !now.length) {
      const page = form ? `${attribute.call(form, "id") || ""} ${attribute.call(form, "name") || ""} ${attribute.call(form, "class") || ""} ${String(actionOf.call(form)).slice(0, 300).replace(/^\w+:\/\/[^/]*/, "")} ${location.pathname}` : location.pathname;
      if (rest.length >= 3) [now, fresh] = [rest.slice(0, 1), rest.slice(1, 3)];
      else if (rest.length === 2) fresh = rest;
      else if (rest.length === 1 && NEW.test(page) && !/sign.?in|log.?in|masuk/i.test(page)) fresh = rest;
      else now = rest;
    } else if (fresh.length) fresh = [...fresh, ...rest.filter((e) => near.indexOf(e) > near.indexOf(fresh[0]))];
    else fresh = rest.filter((e) => near.indexOf(e) > near.indexOf(now[0]));
    const texts = usable.filter((e) => text(e) && !kite.secret(e) && !says(e).some((w) => w === "one-time-code" || w.startsWith("cc-")) && !OTHER.test(words(e)) && !NOT.test(words(e)));
    const first = near.indexOf(secrets[0]);
    const before = first < 0 ? texts : texts.filter((e) => near.indexOf(e) < first);
    let name = texts.find((e) => says(e).includes("username")) || texts.find((e) => e.type === "email" || says(e).includes("email"))
      || before.filter((e) => NAME.test(words(e))).pop() || (first < 0 ? null : before.pop()) || null;
    const role = fresh.length ? (now.length ? "change" : "new") : now.length ? "login" : name ? "name" : "";
    return { near, name, now, fresh, role };
  };
  // A page's first step asks only for a name; a field for a newsletter looks much the same: a few fields at most, no other matter
  const alone = (field, found) => says(field).includes("username") || says(field).includes("webauthn")
    || (NAME.test(words(field)) || field.type === "email") && found.near.filter((e) => text(e) && visible(e)).length <= 2
      && !/subscri|newsletter|contact|comment/i.test(field.form ? `${attribute.call(field.form, "id")} ${attribute.call(field.form, "class")} ${actionOf.call(field.form)}` : "");

  // --- a finger goes into a field ---
  let asked = null;                                // { field, number }: what the browser may still answer
  let number = 0;
  let named = false;                               // the keyboard has heard that this field is for a name; it hears of the end, too
  const wanted = (field) => {
    if (!input(field) || field.readOnly || field.disabled || !(text(field) || kite.secret(field)) || !visible(field)) return null;
    const found = read(field);
    if (found.fresh.includes(field)) {
      const longest = Math.min(...found.fresh.map((e) => (e.maxLength > 0 ? e.maxLength : 1e6)));
      return { for: "new", longest: longest < 1e6 ? longest : 0 };
    }
    if (found.now.includes(field) || (field === found.name && found.now.length && !found.fresh.length)) return { for: "login", name: !!found.name, secret: true };
    if (field === found.name && !found.now.length && !found.fresh.length && alone(field, found)) return { for: "login", name: true, secret: false };
    return null;
  };
  // Where a form sends what is in it, once each: its own address, and that of each button with one of its own (a picture as
  // a button is not among a form's elements). More than twenty, or one that cannot be read, is no form for a password.
  const goals = (form) => {
    if (!form) return [];
    const found = new Set();
    const add = (url) => { try { const to = new URL(String(url)); found.add(/^https?:$/.test(to.protocol) ? to.origin : to.protocol); } catch (e) { found.add("?"); } };
    add(actionOf.call(form));
    const root = rootOf.call(form);
    for (const e of kind(root).querySelectorAll.call(root, "button[formaction], input[formaction]")) if (e.form === form) add(e.formAction);
    return found.size > 20 ? ["?"] : [...found];
  };
  // Asked for when the focus has come to rest: the page's own part is done then (some take "read only" away), and one that
  // throws it about thousands of times a second keeps only itself busy.
  let rest = 0;
  const soon = (field) => { clearTimeout(rest); rest = setTimeout(() => { rest = 0; if (has(field)) ask(field); }, 40); };
  const has = (e) => e.isConnected && part(rootOf.call(e), "activeElement") === e;
  const open = new Set();                          // the questions that have no answer yet
  const ask = (field) => {
    const what = wanted(field);
    if (!what) return gone();
    if (what.for === "login") named = true;
    const mine = ++number, action = goals(field.form);
    asked = { field, number: mine };
    open.add(mine);
    say("field", { number: mine, frame: me, action, ...what }).then((said) => {
      open.delete(mine);
      if (asked && asked.number === mine) asked = null;
      const answer = typeof said === "string" ? JSON.parse(said) : null;
      if (!answer || typeof answer !== "object") return;
      if (goals(field.form).join() !== action.join()) return soon(field);      // it leads somewhere else than when it was asked about
      fill(field, answer);
    }, () => { open.delete(mine); });
  };
  const gone = () => { clearTimeout(rest); rest = 0; if (asked) { asked = null; tell("left"); } };
  const target = (event) => event.composedPath()[0];
  addEventListener("focusin", (event) => {
    if (!event.isTrusted) return;                  // (a page can send as many of these as it likes)
    const e = target(event);
    if (input(e)) soon(e); else gone();
  }, { capture: true, passive: true });
  addEventListener("focusout", (event) => { if (event.isTrusted) { gone(); if (named) { named = false; tell("plain"); } } }, { capture: true, passive: true });
  // a second tap into the field that has the focus: asked again when the first was answered or put away
  addEventListener("click", (event) => {
    const e = target(event);
    if (event.isTrusted && input(e) && !asked && has(e)) soon(e);
  }, { capture: true, passive: true });

  // --- filling in: after a tap on the browser's own button ---
  const mine = new WeakMap();                      // field: what was filled in
  const put = (e, value) => {
    setValue.call(e, value);
    mine.set(e, value);
    e.dispatchEvent(new InputEvent("input", { bubbles: true, composed: true, inputType: "insertReplacementText" }));
    e.dispatchEvent(new Event("change", { bubbles: true }));
  };
  const fill = (field, answer) => {
    if (!field.isConnected) return;
    const found = read(field);                     // as the page is now: it had time since the question
    if (typeof answer.fresh === "string") {
      if (!found.fresh.includes(field)) return;
      for (const e of found.fresh) if (visible(e)) put(e, answer.fresh);
      return readable();
    }
    if (found.fresh.includes(field)) return;
    if (typeof answer.name === "string" && found.name && !found.name.readOnly && visible(found.name)) put(found.name, answer.name);
    if (typeof answer.secret === "string" && found.now.length && visible(found.now[0])) put(found.now[0], answer.secret);
    readable();
  };

  // --- what was sent with a sign-in ---
  const touched = new WeakMap();                   // fields a person has typed into, and what was in them then
  addEventListener("input", (event) => { const e = target(event); if (event.isTrusted && input(e)) { touched.set(e, e.value); mine.delete(e); } }, { capture: true, passive: true });
  // Theirs, or ours: a password that a script has put there since is neither. (A name may have been tidied up by the page.)
  const real = (e) => e && e.value && (secret(e) ? touched.get(e) === e.value || mine.get(e) === e.value : touched.has(e) || mine.has(e));
  let last = "", watch = 0;
  const nameNear = (found) => {
    if (found.name && found.name.value) return found.name.value;
    // the second step often has the name of the first in a field that is hidden or cannot be changed
    const hidden = found.near.find((e) => says(e).includes("username") && e.value) || found.near.find((e) => (e.type === "email" || (e.type === "hidden" && /user|e.?mail|login/i.test(words(e)))) && /^\S+@\S+$/.test(e.value));
    return hidden ? hidden.value : "";
  };
  const tried = (field) => {
    const found = read(field, (e) => real(e) || visible(e));
    const secrets = found.fresh.filter(real).concat(found.now.filter(real));
    if (!secrets.length) {
      if (found.name && real(found.name) && alone(found.name, found)) tell("named", { name: found.name.value.trim().slice(0, 400) });
      return;
    }
    const value = secrets[0].value, name = nameNear(found).trim();
    if (value.length > 4000 || name.length > 400) return;
    if (found.fresh.filter(real).some((e) => e.value !== value)) return;      // the two new ones differ: the site will not take them
    const old = found.role === "change" && real(found.now[0]) ? found.now[0].value : "";
    const now = JSON.stringify([value, name, old]);
    if (now !== last) { last = now; tell("tried", { role: found.role, secret: value, name, old }); } else tell("again");
    look(++watch, 0);
  };
  // A page that stays where it is: it has worked when no field for a password is left in sight
  const WAITS = [700, 1000, 1500, 3000, 5000, 8000];
  const look = (round, n) => setTimeout(() => {
    if (round !== watch) return;
    if (!all().some((e) => secret(e) && visible(e))) { last = ""; tell("worked"); } else if (n + 1 < WAITS.length) look(round, n + 1);
  }, WAITS[n]);
  const filled = () => all().find((e) => secret(e) && real(e)) || all().find((e) => text(e) && real(e) && part(document, "activeElement") === e);
  addEventListener("submit", (event) => {
    if (!(event.target instanceof HTMLFormElement)) return;
    const parts = [...elementsOf.call(event.target)].filter(input);
    const field = parts.find((e) => secret(e) && real(e)) || parts.find((e) => text(e) && real(e));
    if (field) tried(field);
  }, { capture: true, passive: true });
  addEventListener("keydown", (event) => {
    const e = target(event);
    if (event.isTrusted && event.key === "Enter" && input(e) && real(e)) tried(e);
  }, { capture: true, passive: true });
  addEventListener("click", (event) => {
    const e = target(event);
    if (!event.isTrusted || !(e instanceof Element) || input(e) && !["submit", "button", "image"].includes(e.type) || closest.call(e, "label, select, textarea")) return;
    const link = closest.call(e, "a[href]");
    if (link && !/^(#|javascript:|$)/i.test((attribute.call(link, "href") || "").trim())) return;                    // "Forgotten?", "Help"
    const button = closest.call(e, "button, [role=button], input, a");
    if (!button || /forg|reset|lupa|show|hide|reveal|toggle|tampil|cancel|batal/i.test(`${button.innerText || ""} ${attribute.call(button, "aria-label") || ""} ${attribute.call(button, "class") || ""}`.slice(0, 300))) return;
    const field = button.form ? [...elementsOf.call(button.form)].filter(input).find((f) => real(f) && (secret(f) || text(f))) : filled();
    if (field) tried(field);
  }, { capture: true, passive: true });

  // --- a password that can be read on the screen: no picture is kept of such a page ---
  let bare = false;
  const readable = () => {
    const now = all().some((e) => kite.secret(e) && e.type !== "password" && e.value && !kite.dotted(e));
    if (now !== bare) tell("shown", { on: bare = now, frame: me });
  };
  for (const kind of ["click", "input"]) addEventListener(kind, (event) => { if (event.isTrusted) setTimeout(readable, 60); }, { capture: true, passive: true });

  addEventListener("pageshow", (event) => { if (event.persisted) { bare = false; readable(); } });     // (back to a page that was kept as it was)

  // --- the browser asks the page in front whether a field for a password is there ---
  const there = () => all().some((e) => secret(e) && visible(e));
  // Before it hands anything over it asks the page in front whether this question is truly its own, or, for a frame's, whether
  // one of its frames has the finger. The answer goes back to whoever has asked, and that can be the process of another page.
  const asks = (frame, mine, framed) => {
    if (!framed) return frame === me && open.has(mine);
    let e = part(document, "activeElement");
    while (e && e.shadowRoot) e = part(e.shadowRoot, "activeElement");
    return e instanceof HTMLIFrameElement || e instanceof HTMLFrameElement;
  };
  globalThis.kiteSignin = Object.freeze({ there, asks });
  const first = () => { if (window !== window.top && Document.prototype.querySelector.call(document, "input[type=password]") && there()) tell("form"); };
  if (document.readyState === "loading") addEventListener("DOMContentLoaded", first, { once: true }); else first();
})();
