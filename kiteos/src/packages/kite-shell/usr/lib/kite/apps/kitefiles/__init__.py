"""KiteOS Files: the file manager.

GTK-free modules (tested by tests/shell/test_files_*.py without a screen):
  names     sizes, sorting, conflict names, path-bar parts, clipboard text,
            bookmarks and XDG user folders
  engine    the copy / move engine (background thread, conflicts, errors,
            temporary names, never follows a symlink)
  trash     the freedesktop trash (trash, list, restore, empty)
  search    the recursive name search
  archive   bsdtar commands (list, extract, compress)
  thumbs    the freedesktop thumbnail cache (GdkPixbuf, no GTK)
  tabs      the tabs of a window and each tab's history
  openwith  which apps open a folder (the Open with submenu, the chooser)
  udisks    drives through UDisks2: which may be changed (the safety rule),
            the drive tree, partition layout, resize limits, the UDisks
            calls for format / partitions / check, results in words

GTK modules: app (the Gtk.Application), window (its tabs in the title bar
are kiteui.TitleTabs, shared with Terminal and Text Editor), toolbar (the
address and command rows), sidebar, view, preview
(the preview pane), jobs (progress card and the questions a copy asks),
dialogs, drivetools (Format…, Partitions…, Check and repair, drive
Properties, and the side bar's and Computer's drive list).
"""
