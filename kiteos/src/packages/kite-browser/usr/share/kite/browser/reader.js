// The article of a page as plain data: [kind, words] in order. Runs in our own
// world on request. The place with the most words in paragraphs, few of them links.
(function () {
  "use strict";
  const skip = "nav,aside,footer,header,form,button,script,style,noscript,template,iframe,svg,[hidden],[aria-hidden=true],[role=navigation],[role=complementary],[role=banner],[role=dialog]";
  const clean = (t) => (t || "").replace(/\s+/g, " ").trim();
  const seen = (e) => { const s = getComputedStyle(e); return s.display !== "none" && s.visibility !== "hidden"; };
  const score = (e) => {
    let words = 0;
    for (const p of e.querySelectorAll("p, pre, blockquote")) {
      if (p.closest(skip)) continue;
      const near = p.parentElement === e || p.parentElement.parentElement === e ? 1 : 0.4;
      words += near * Math.min(clean(p.textContent).length, 2000);
    }
    let links = 0;
    for (const a of e.querySelectorAll("a")) links += clean(a.textContent).length;
    return words - links * 0.6;
  };
  const places = [...document.querySelectorAll("article, main, [role=main], [itemprop=articleBody], section, div")].slice(0, 4000);
  let best = null, most = 0;
  for (const e of places) {
    if (e.closest(skip)) continue;
    const n = score(e) * (e.matches("article, [itemprop=articleBody]") ? 1.3 : 1);
    if (n > most) { most = n; best = e; }
  }
  const blocks = [];
  const kinds = { H1: "h1", H2: "h2", H3: "h3", H4: "h4", H5: "h4", P: "p", LI: "li", BLOCKQUOTE: "quote", PRE: "code", FIGCAPTION: "p", TD: "p", DD: "p", DT: "h4" };
  const title = clean(document.querySelector("meta[property='og:title']")?.content || document.querySelector("h1")?.textContent || document.title);
  const walk = (e) => {
    for (const child of e.children) {
      if (blocks.length > 4000) return;
      if (child.matches(skip) || !seen(child)) continue;
      if (child.tagName === "IMG" || child.tagName === "PICTURE") {
        const img = child.tagName === "IMG" ? child : child.querySelector("img");
        if (img && (img.naturalWidth > 200 || img.width > 200)) blocks.push(["img", img.currentSrc || img.src]);
      } else if (kinds[child.tagName] && !child.querySelector("p, li, h2, h3, pre")) {
        for (const img of child.querySelectorAll("img")) if (img.naturalWidth > 200) blocks.push(["img", img.currentSrc || img.src]);
        const words = child.tagName === "PRE" ? child.textContent : clean(child.textContent);
        if (words && !(blocks.length < 3 && words === title)) blocks.push([kinds[child.tagName], words.slice(0, 20000)]);
      } else walk(child);
    }
  };
  if (best) walk(best);
  const by = clean(document.querySelector("meta[name=author]")?.content || document.querySelector("[rel=author], .byline, .author")?.textContent).slice(0, 120);
  return JSON.stringify({ title: title, by: by, blocks: blocks });
})()
