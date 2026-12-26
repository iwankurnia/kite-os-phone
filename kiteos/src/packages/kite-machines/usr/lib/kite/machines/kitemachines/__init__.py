"""KiteOS Machines: containers and virtual machines in one window.

The window (kite-machines) has a side bar of pages. Each page is a class in
its own module, made the first time it is shown:

    overview      kitemachines.overview.OverviewPage
    containers    kitemachines.ui_containers.ContainersPage
    images        kitemachines.ui_images.ImagesPage
    volumes       kitemachines.ui_volumes.VolumesPage
    vms           kitemachines.ui_vms.VmsPage
    settings      kitemachines.settings.SettingsPage

The page contract (every page is a Gtk.Widget, usually a Gtk.Box):

    Page(ctx)          ctx is the kitemachines.context.Context of the window
    page.shown()       the page came on screen: read, start listening
    page.hidden()      it left the screen (another page, window hidden or
                       closed): stop every stream, timer and thumbnail
    page.closing()     optional: the window closes
    page.open(**kw)    optional: show something on it (a container's
                       details: ctx.show_page("containers", container=ID))

Data code (the engines, XML, parsing) never imports GTK, so the tests run
without a screen: engine.py, containers.py, compose.py, virt.py, vmxml.py,
osinfo.py, snapshots.py, vmimport.py, prefs.py, util.py. GTK code lives in
ui_*.py, console.py, overview.py, settings.py and the program itself.
"""
