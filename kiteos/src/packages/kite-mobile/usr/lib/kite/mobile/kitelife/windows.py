"""Which windows somebody can see, from the compositor's list of them."""


def order(views):
    return sorted((v for v in views if v.get("role") == "toplevel" and v.get("mapped", True)),
                  key=lambda v: v.get("last-focus-timestamp", 0), reverse=True)


def _inside(view, output):
    g, o = view.get("geometry") or {}, output.get("geometry") or {}
    x, y, w, h = (g.get(k, 0) for k in ("x", "y", "width", "height"))
    return x < o.get("width", 0) and y < o.get("height", 0) and x + w > 0 and y + h > 0


def _covers(view, output):
    if view.get("fullscreen") or view.get("tiled-edges") == 15:
        return True
    g, a = view.get("geometry") or {}, output.get("workarea") or {}
    return (g.get("x", 0) <= a.get("x", 0) and g.get("y", 0) <= a.get("y", 0)
            and g.get("x", 0) + g.get("width", 0) >= a.get("x", 0) + a.get("width", 0)
            and g.get("y", 0) + g.get("height", 0) >= a.get("y", 0) + a.get("height", 0)
            and bool(a.get("width")))


def shown(views, outputs):
    """The ids of the windows in sight: on a screen's present workspace, not
    minimised, not under a window that fills the screen. A dialogue's parents
    stay with it, so that it never waits for a frozen one."""
    out, by_id = set(), {v.get("id"): v for v in views}
    for output in outputs:
        for view in order(views):
            if (view.get("output-id") != output.get("id") or view.get("minimized")
                    or view.get("wset-index", -1) not in (-1, output.get("wset-index"))
                    or not (view.get("sticky") or _inside(view, output))):
                continue
            out.add(view["id"])
            parent = view.get("parent", -1)
            while parent in by_id and parent not in out:
                out.add(parent)
                parent = by_id[parent].get("parent", -1)
            if _covers(view, output):
                break
    return out
