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
  const visible = (e) => {
    if (!e.isConnected || !e.checkVisibility({ opacityProperty: true, visibilityProperty: true, contentVisibilityAuto: true })) return false;
    const r = e.getBoundingClientRect();
    if (r.width < 24 || r.height < 10 || r.right + scrollX < 8 || r.bottom + scrollY < 8) return false;
    let clear = 1;
    for (let up = e; up; up = up.parentElement || (up.getRootNode() instanceof ShadowRoot ? up.getRootNode().host : null)) {
      const style = getComputedStyle(up);
      clear *= parseFloat(style.opacity);
      if (clear < 0.2 || (up !== e && style.overflow !== "visible" && (up.clientWidth < 8 || up.clientHeight < 8) && up.clientWidth + up.clientHeight > 0)) return false;
      if (/inset\((?:[5-9]\d|100)%|circle\(0|rect\(0(?:px)?,? ?0(?:px)?,? ?0/.test(style.clipPath + style.clip)) return false;
    }
    // What lies over its middle, when that is on the screen: itself, or something that belongs to it (an icon, its label)
    const x = r.left + r.width / 2, y = r.top + r.height / 2;
    if (x > 0 && y > 0 && x < innerWidth && y < innerHeight) {
      let over = e.getRootNode().elementFromPoint(x, y);
      if (over && over !== e && !over.contains(e) && !e.contains(over) && !(over.closest("label") || {}).contains?.(e)) {
        const box = over.getBoundingClientRect();
        if (over.parentElement !== e.parentElement && box.width * box.height > r.width * r.height) return false;
      }
    }
    return true;
  };

  // Every field of the page, the open shadow trees too, in the order of the page
  const all = (root = document, found = [], budget = { left: 20000 }) => {
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT);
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
    for (let up = field.parentElement; up && up !== document.body; up = up.parentElement) {
      const inside = loose.filter((e) => up.contains(e));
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
    const texts = usable.filter((e) => text(e) && !kite.secret(e) && !OTHER.test(words(e)) && !NOT.test(words(e)));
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
  // Where a form sends what is in it: its own address, and that of each button with one of its own
  const goals = (form) => form ? [actionOf.call(form), ...[...elementsOf.call(form)].filter((e) => attribute.call(e, "formaction")).map((e) => e.formAction)]
    .slice(0, 10).map((url) => String(url).slice(0, 1000)) : [];
  const ask = (field) => {
    const what = wanted(field);
    if (!what) return gone();
    const mine = ++number;
    asked = { field, number: mine };
    say("field", { number: mine, action: goals(field.form), ...what }).then((said) => {
      if (asked && asked.number === mine) asked = null;
      const answer = typeof said === "string" ? JSON.parse(said) : null;
      if (answer && typeof answer === "object") fill(field, answer);
    }, () => {});
  };
  const gone = () => { if (asked) { asked = null; tell("left"); } };
  const target = (event) => event.composedPath()[0];
  addEventListener("focusin", (event) => { if (event.isTrusted) ask(target(event)); }, { capture: true, passive: true });
  addEventListener("focusout", (event) => { if (event.isTrusted) gone(); }, { capture: true, passive: true });
  // a second tap into the field that has the focus: asked again when the first was answered or put away
  addEventListener("click", (event) => {
    const e = target(event);
    if (event.isTrusted && input(e) && !asked && (document.activeElement === e || e.getRootNode().activeElement === e)) ask(e);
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
      return;
    }
    if (found.fresh.includes(field)) return;
    if (typeof answer.name === "string" && found.name && !found.name.readOnly && visible(found.name)) put(found.name, answer.name);
    if (typeof answer.secret === "string" && found.now.length && visible(found.now[0])) put(found.now[0], answer.secret);
    readable();
  };

  // --- what was sent with a sign-in ---
  const touched = new WeakSet();                   // fields a person has typed into, or the browser at their wish
  addEventListener("input", (event) => { const e = target(event); if (event.isTrusted && input(e)) { touched.add(e); mine.delete(e); } }, { capture: true, passive: true });
  const real = (e) => e && e.value && (touched.has(e) || mine.has(e));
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
  const filled = () => all().find((e) => secret(e) && real(e)) || all().find((e) => text(e) && real(e) && document.activeElement === e);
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
    if (!event.isTrusted || !(e instanceof Element) || input(e) && !["submit", "button", "image"].includes(e.type) || e.closest("label, select, textarea")) return;
    const link = e.closest("a[href]");
    if (link && !/^(#|javascript:|$)/i.test((attribute.call(link, "href") || "").trim())) return;                    // "Forgotten?", "Help"
    const button = e.closest("button, [role=button], input, a");
    if (!button || /forg|reset|lupa|show|hide|reveal|toggle|tampil|cancel|batal/i.test(`${button.innerText || ""} ${attribute.call(button, "aria-label") || ""} ${attribute.call(button, "class") || ""}`.slice(0, 300))) return;
    const field = button.form ? [...elementsOf.call(button.form)].filter(input).find((f) => real(f) && (secret(f) || text(f))) : filled();
    if (field) tried(field);
  }, { capture: true, passive: true });

  // --- a password that can be read on the screen: no picture is kept of such a page ---
  let bare = false;
  const readable = () => {
    const now = [...document.querySelectorAll("input")].some((e) => kite.secret(e) && e.type !== "password" && e.value);
    if (now !== bare) tell("shown", { on: bare = now });
  };
  for (const kind of ["click", "input"]) addEventListener(kind, (event) => { if (event.isTrusted) setTimeout(readable, 60); }, { capture: true, passive: true });

  // --- the browser asks the page in front whether a field for a password is there ---
  const there = () => all().some((e) => secret(e) && visible(e));
  globalThis.kiteSignin = Object.freeze({ there });
  const first = () => { if (window !== window.top && document.querySelector("input[type=password]") && there()) tell("form"); };
  if (document.readyState === "loading") addEventListener("DOMContentLoaded", first, { once: true }); else first();
})();
