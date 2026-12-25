"""Reader view: the article without what stands around it.

reader.js (in our own world of the page) hands over text, headings, lists and
the addresses of pictures as plain data. The page shown is made from that here,
every word escaped, in a view with scripts switched off and a policy that lets
in pictures and nothing else: whatever a page writes, it stays words.
"""
import html
import json
import os

import gi

gi.require_version("WebKit2", "4.1")
from gi.repository import WebKit2  # noqa: E402

from . import SHARE, address  # noqa: E402

POLICY = "default-src 'none'; img-src https: http: data:; style-src 'unsafe-inline'"
BLOCKS = {"h1": "h2", "h2": "h2", "h3": "h3", "h4": "h3", "p": "p", "quote": "blockquote", "code": "pre", "li": "li"}
STYLE = """
:root { color-scheme: light dark; --ground: #fbfbf9; --words: #1b1b1b; --second: #5d5d5d; }
@media (prefers-color-scheme: dark) { :root { --ground: #1c1c1c; --words: #e6e6e6; --second: #a8a8a8; } }
body { margin: 0; padding: 20px 20px 96px; background: var(--ground); color: var(--words);
       font: %dpx/1.6 Inter, sans-serif; overflow-wrap: break-word; }
h1 { font-size: 1.55em; line-height: 1.2; margin: 0 0 8px; } h2 { font-size: 1.2em; margin: 1.4em 0 .4em; } h3 { font-size: 1.05em; }
p, blockquote, li { margin: 0 0 1em; } blockquote { border-left: 3px solid var(--second); padding-left: 14px; margin-left: 0; }
img { max-width: 100%%; height: auto; border-radius: 8px; display: block; margin: 0 0 1em; }
pre { overflow-x: auto; font: .85em/1.5 'JetBrains Mono', monospace; } .from { color: var(--second); font-size: .85em; margin: 0 0 1.6em; }
"""


def script():
    with open(os.path.join(SHARE, "reader.js"), encoding="utf-8") as f:
        return f.read()


def page(found, size=18):
    """The HTML for what reader.js found: {"title", "by", "blocks": [[kind, words]]}; None when it is no article."""
    blocks = found.get("blocks") if isinstance(found, dict) else None
    if not isinstance(blocks, list):
        return None
    out, in_list, words = [], False, 0
    for block in blocks[:4000]:
        if not (isinstance(block, list) and len(block) == 2 and isinstance(block[1], str)):
            continue
        kind, text = block
        if kind == "li" and not in_list:
            out.append("<ul>")
        elif kind != "li" and in_list:
            out.append("</ul>")
        in_list = kind == "li"
        if kind == "img":
            parts = address.split(text)
            if parts and parts.scheme in ("http", "https") and parts.hostname:
                out.append('<img src="%s" alt="">' % html.escape(text, quote=True))
        elif kind in BLOCKS and text.strip():
            words += len(text.split())
            out.append("<%s>%s</%s>" % (BLOCKS[kind], html.escape(text), BLOCKS[kind]))
    if in_list:
        out.append("</ul>")
    if words < 80:
        return None
    line = " · ".join(html.escape(str(w)[:200]) for w in (found.get("by"), "%d min" % max(1, round(words / 220))) if w)
    return ('<!doctype html><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="%s">'
            '<meta name="viewport" content="width=device-width"><title></title><style>%s</style><h1>%s</h1><p class="from">%s</p>%s'
            % (html.escape(POLICY, quote=True), STYLE % size, html.escape(str(found.get("title") or "")[:300]), line, "\n".join(out)))


def view(context, markup, base, rules=()):
    content = WebKit2.UserContentManager()
    for rule in rules:                          # its pictures go through the Shields too
        content.add_filter(rule)
    settings = WebKit2.Settings()
    settings.set_enable_javascript(False)
    settings.set_enable_javascript_markup(False)
    settings.set_enable_media(False)
    v = WebKit2.WebView(web_context=context, user_content_manager=content, settings=settings, default_content_security_policy=POLICY)
    v.connect("decide-policy", lambda _v, d, kind: _only_here(d, kind, base))
    v.connect("context-menu", lambda *_: True)
    v.load_html(markup, base)
    return v


def _only_here(decision, kind, base):
    if kind != WebKit2.PolicyDecisionType.RESPONSE:
        uri = decision.get_navigation_action().get_request().get_uri() or ""
        if uri.partition("#")[0] not in (base.partition("#")[0], "about:blank"):
            decision.ignore()
            return True
    return False


def parse(text):
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return None
