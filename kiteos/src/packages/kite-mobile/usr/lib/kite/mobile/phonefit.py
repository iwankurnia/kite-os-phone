"""Does an app fit a phone? Only from what its maker says in the catalogue (AppStream),
never a guess: an app that says nothing is "not known". No GTK; tests/mobile/test_system.py.

    requires   display_length ge 360 or less, or no width at all, with the control "touch"
               asked for, recommended or supported: fits. This is Flathub's own rule for its
               "mobile" mark
    requires   display_length ge more than a phone's: too wide
    custom     Purism::form_factor = mobile (the older way of saying it): fits

The catalogue counts in logical pixels: 360 is this phone upright."""
import os

FITS, WIDE, UNKNOWN = "fits", "wide", "unknown"
WORDS = {FITS: "Fits a phone", WIDE: "Too wide for a phone", UNKNOWN: "Made for computers"}
LONG = {FITS: "", WIDE: "Its maker says it needs a wider screen. It opens, but part of it may be out of reach: use it on a "
        "monitor.", UNKNOWN: "Its maker does not say that it fits a phone. It may be too wide, or small to touch."}
PHONE = 360

# Shown first on Home, if the catalogue has them and says that they fit.
PICKS = ("de.haeckerfelix.Shortwave", "org.gnome.Podcasts", "org.gnome.Fractal", "dev.geopjr.Tuba", "org.gnome.Maps",
         "com.github.johnfactotum.Foliate", "org.gnome.World.Secrets", "com.belmoussaoui.Authenticator", "app.drey.Warp",
         "com.github.tchx84.Flatseal", "org.gnome.Weather", "io.gitlab.news_flash.NewsFlash", "org.gnome.Chess")
EXTRAS = ("kite-firewall", "kite-notes")        # the optional parts of KiteOS that have a phone's form


def judge(relations, custom=()):
    """RELATIONS: [(how, what, compare, value)], HOW "requires", "recommends" or "supports", WHAT
    "display_length" (VALUE in px) or "control" (VALUE its name)."""
    if any(k.lower() in ("purism::form_factor", "gnomesoftware::form_factor") and "mobile" in v.lower() for k, v in custom):
        return FITS
    touch = any(what == "control" and value == "touch" for _h, what, _c, value in relations)
    least = [value for how, what, compare, value in relations if what == "display_length" and how == "requires"
             and compare in ("ge", "gt", "eq")]
    if least and max(least) > PHONE:
        return WIDE
    says = [value for how, what, compare, value in relations if what == "display_length" and compare in ("ge", "gt", "eq")]
    if touch and (not says or min(says) <= PHONE):
        return FITS
    return UNKNOWN


def relations_of(component):
    """An AppStream component's relations as judge() wants them."""
    out = []
    for how in ("requires", "recommends", "supports"):
        for item in getattr(component, "get_" + how)() or []:
            what = item.get_item_kind().value_nick.replace("-", "_")
            compare = item.get_compare().value_nick
            if what == "display_length":
                out.append((how, what, compare, item.get_value_px()))
            elif what == "control":
                out.append((how, what, compare, item.get_value_control_kind().value_nick))
    return out


def of_component(component):
    try:
        custom = component.get_custom() or {}
        return judge(relations_of(component), list(custom.items()) if hasattr(custom, "items") else ())
    except (AttributeError, TypeError):             # an AppStream that does not tell
        return UNKNOWN


def marked(data, row):
    """ROW (kite-app-centre's) with "fit"."""
    pool = data.appstream_pool()
    answer = UNKNOWN
    if pool is not None and row.get("id"):
        for component in data._box_items(pool.get_components_by_id(row["id"])):
            answer = of_component(component)
            if answer != UNKNOWN:
                break
    return dict(row, fit=answer)


def mark_groups(data, groups):
    """collect_categories()' answer with every row marked, each app looked at once."""
    seen = {}
    for rows in (groups or {}).values():
        for i, row in enumerate(rows):
            key = (row.get("source"), row["pkg"])
            if key not in seen:
                seen[key] = marked(data, row)
            rows[i] = seen[key]
    return groups or {}


def runs_here(row, machine=None):
    """Is there a build for this phone's processor? Debian's list has only its own; a Flatpak's
    name says it ("app/ID/aarch64/stable")."""
    parts = (row.get("ref") or "").split("/")
    return len(parts) < 4 or parts[2] in ("", machine or os.uname().machine)


def collect(data):
    """What Home shows: {"rows": the marked picks and what else fits, "extras": those installed}."""
    installed = data.installed_packages() | data.flatpak_installed_ids()
    pool = data.appstream_pool()
    rows = []
    if pool is not None:
        found = data.catalogue_by_ids(PICKS)
        rows = [marked(data, dict(found[i], installed=found[i]["pkg"] in installed)) for i in PICKS if i in found]
        rows += [marked(data, r) for r in data.debian_installable(
            [data.shop_row(e, data.catalogue_by_ids([e[0]]), installed) | {"source": "debian"} for e in data.shop_entries()])]
        rows = data.debian_installable(rows)
        if sum(r["fit"] == FITS for r in rows) < 4:         # another catalogue than Flathub's: look through all of it
            there = {(r.get("source"), r["pkg"]) for r in rows}
            others = (r for r in data.catalogue_rows([c for c in data._box_items(pool.get_components())
                                                      if of_component(c) == FITS], installed, limit=40))
            rows += [dict(r, fit=FITS) for r in data.debian_installable(list(others))
                     if (r.get("source"), r["pkg"]) not in there]
    release = data.read_text("/etc/kite/update.conf")
    return {"rows": rows, "extras": {p for p in EXTRAS if data.extra_installed(p)},
            "extras_offered": "kite-os-phone" not in (release or "")}
