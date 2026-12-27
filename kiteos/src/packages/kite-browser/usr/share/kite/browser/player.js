// YouTube's films without the adverts in them. The player is told of its adverts in one answer, under names of their own;
// this takes them out of it. Runs in YouTube's own pages only (engine.PLAYER), beside their scripts and before them, while
// Shields are up. It is code of KiteOS's and comes with its updates: no list can put anything in here (docs/BROWSER.md,
// "Why the lists bring no scripts").
(function () {
  "use strict";
  const ADVERTS = ["adPlacements", "adSlots", "playerAds", "adBreakHeartbeatParams"];
  const strip = (answer) => {
    if (answer === null || typeof answer !== "object") return answer;
    for (const one of Array.isArray(answer) ? answer.slice(0, 20) : [answer]) {
      for (const part of [one, one && one.playerResponse]) {
        if (part && typeof part === "object") for (const name of ADVERTS) if (name in part) delete part[name];
      }
    }
    return answer;
  };
  const after = (object, name, then) => {
    object[name] = new Proxy(object[name], { apply: (real, self, given) => then(Reflect.apply(real, self, given)) });
  };
  after(JSON, "parse", strip);
  after(Response.prototype, "json", (coming) => coming.then(strip));
  for (const name of ["ytInitialPlayerResponse", "playerResponse"]) {
    let kept;
    Object.defineProperty(window, name, { configurable: true, get: () => kept, set: (answer) => { kept = strip(answer); } });
  }
})();
