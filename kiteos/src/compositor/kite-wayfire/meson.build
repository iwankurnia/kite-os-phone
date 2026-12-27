project('kite-wayfire', 'c', 'cpp',
    version: '0.5.45',
    license: 'MIT',
    meson_version: '>=0.60.0',
    default_options: ['c_std=gnu11', 'cpp_std=c++17', 'warning_level=2', 'buildtype=release'])

# KiteOS's own Wayfire plug-ins, built against Debian 13's wayfire-dev (0.9).
wayfire = dependency('wayfire', version: ['>=0.9.0', '<0.10'])
wlroots = dependency('wlroots-0.18')
wfconfig = dependency('wf-config')

add_project_arguments(['-DWLR_USE_UNSTABLE', '-DWAYFIRE_PLUGIN'], language: 'cpp')

plugin_dir = wayfire.get_variable(pkgconfig: 'plugindir')
metadata_dir = wayfire.get_variable(pkgconfig: 'metadatadir')

cairo = dependency('cairo')
pango = dependency('pangocairo')

# kite-decor (xdg-decoration) and kite-hang read wlroots' xdg-shell structures,
# whose header needs xdg-shell-protocol.h; wayfire-dev does not ship it, so it
# is made here with wayland-scanner from wayland-protocols.
wl_protocols = dependency('wayland-protocols')
wl_scanner = find_program('wayland-scanner')
xdg_shell_xml = wl_protocols.get_variable(pkgconfig: 'pkgdatadir') / 'stable' / 'xdg-shell' / 'xdg-shell.xml'
xdg_shell_header = custom_target('xdg-shell-protocol.h',
    input: xdg_shell_xml,
    output: 'xdg-shell-protocol.h',
    command: [wl_scanner, 'server-header', '@INPUT@', '@OUTPUT@'])

shared_module('kite-decor', 'src/kite-decor.cpp', xdg_shell_header,
    dependencies: [wayfire, wlroots, wfconfig, cairo, pango],
    install: true,
    install_dir: plugin_dir)

# kite-place tells a watcher over IPC where a dragged window is drawn (KiteOS
# Phone's frosted wallpaper), and kite-animate how even its movements were, when
# nlohmann-json3-dev is there.
json = dependency('nlohmann_json', required: false)
place_deps = [wayfire, wlroots, wfconfig]
place_args = []
if json.found()
    place_deps += [json]
    place_args += ['-DKITE_HAVE_IPC']
endif
shared_module('kite-place', 'src/kite-place.cpp', xdg_shell_header,
    dependencies: place_deps,
    cpp_args: place_args,
    install: true,
    install_dir: plugin_dir)

shared_module('kite-animate', 'src/kite-animate.cpp',
    dependencies: place_deps,
    cpp_args: place_args,
    install: true,
    install_dir: plugin_dir)

install_data('metadata/kite-animate.xml', 'metadata/kite-decor.xml', 'metadata/kite-place.xml',
    install_dir: metadata_dir)

# kite-magnifier (Super+Plus/Minus/Esc), kite-follow-focus (focus follows
# the mouse) and kite-drag-raise (a drag held over a window in the back brings
# it to the front) need nothing beyond Wayfire; kite-touchpad (the touch screen
# as a touchpad, loaded only in Touch mode Touchpad) neither, nor kite-touch
# (a finger leaves no hover behind), nor kite-damage (only the part of a window
# that changed is copied to the graphics chip), nor kite-pen-dot (a dot for
# the pointer while a pen is in use), nor kite-screens (the windows of a screen
# that goes, instead of preserve-output).
# kite-touch asks libinput how large a touch screen is.
libinput = dependency('libinput')
foreach name : ['kite-magnifier', 'kite-follow-focus', 'kite-drag-raise', 'kite-touchpad', 'kite-touch',
                'kite-phone-keys', 'kite-damage', 'kite-pen-dot', 'kite-screens']
    shared_module(name, 'src/' + name + '.cpp',
        dependencies: [wayfire, wlroots, wfconfig] + (name == 'kite-touch' ? [libinput] : []),
        install: true,
        install_dir: plugin_dir)
    install_data('metadata/' + name + '.xml', install_dir: metadata_dir)
endforeach

# The easing table check (meson test).
easing_table = executable('easing-table', 'tests/easing-table.cpp',
    include_directories: include_directories('src'))
test('easing-table', easing_table, args: ['--check'])

# kite-drag-raise's timing (meson test).
drag_hover = executable('drag-hover', 'tests/drag-hover.cpp',
    include_directories: include_directories('src'))
test('drag-hover', drag_hover)

# kite-phone-keys' keys (meson test).
phone_keymap = executable('phone-keymap', 'tests/phone-keymap.cpp',
    include_directories: include_directories('src'))
test('phone-keymap', phone_keymap)

# kite-phone-keys' touchpad scrolling and glide (meson test).
phone_glide = executable('phone-glide', 'tests/phone-glide.cpp',
    include_directories: include_directories('src'))
test('phone-glide', phone_glide)

# kite-touchpad's gestures (meson test).
touchpad_gesture = executable('touchpad-gesture', 'tests/touchpad-gesture.cpp',
    include_directories: include_directories('src'))
test('touchpad-gesture', touchpad_gesture)

# kite-edge's strip and direction rules (meson test).
edge_swipe = executable('edge-swipe', 'tests/edge-swipe.cpp',
    include_directories: include_directories('src'))
test('edge-swipe', edge_swipe)

# kite-overview's touch rules in Task view (meson test).
taskview_touch = executable('taskview-touch', 'tests/taskview-touch.cpp',
    include_directories: include_directories('src'))
test('taskview-touch', taskview_touch)

# kite-touch's shield (meson test).
touch_shield = executable('touch-shield', 'tests/touch-shield.cpp',
    include_directories: include_directories('src'))
test('touch-shield', touch_shield)

# Where a window goes on another screen (kite-screens, meson test).
screens_rules = executable('screens-rules', 'tests/screens-rules.cpp',
    include_directories: include_directories('src'))
test('screens-rules', screens_rules)

# Which screen a touch screen or a pen belongs to (kite-touch, meson test).
touch_map = executable('touch-map', 'tests/touch-map.cpp',
    include_directories: include_directories('src'))
test('touch-map', touch_map)

# kite-overview's places (the card, the windows on it, the thumbnails) and its
# rules (motion, swipes, dynamic desktops, search): meson test.
foreach name : ['overview-layout', 'overview-rules']
    overview_test = executable(name, 'tests/' + name + '.cpp',
        include_directories: include_directories('src'))
    test(name, overview_test)
endforeach

# kite-place's box for a window's pop-ups (the work area, meson test).
popup_box = executable('popup-box', 'tests/popup-box.cpp',
    include_directories: include_directories('src'))
test('popup-box', popup_box)

# kite-place's whole screen pixels at a scale such as 125 % (meson test).
pixel_grid = executable('pixel-grid', 'tests/pixel-grid.cpp',
    include_directories: include_directories('src'))
test('pixel-grid', pixel_grid)

# The icon names tried for a web app's picture (kite-web-icon.hpp, meson test).
web_icon = executable('web-icon', 'tests/web-icon.cpp',
    include_directories: include_directories('src'))
test('web-icon', web_icon)

# A title without its app's own name, an app id that is no file (kite-window-title.hpp, meson test).
window_title = executable('window-title', 'tests/window-title.cpp',
    include_directories: include_directories('src'))
test('window-title', window_title)

# kite-power-key's held time and screen-off rules (meson test).
power_key_state = executable('power-key-state', 'tests/power-key-state.cpp',
    include_directories: include_directories('src'))
test('power-key-state', power_key_state)

# kite-switcher (Alt+Tab), kite-peek (the taskbar's hover pop-up) and
# kite-overview (Task view) share src/kite-preview.hpp; kite-keyboard tells
# the taskbar the keyboard layout; kite-a11y-keys is Sticky Keys and Slow Keys
# (its state over IPC).
# They answer IPC calls, so they need nlohmann-json3-dev
# (wayfire-dev does not pull it in); app icons need libgdk-pixbuf-2.0-dev.
pixbuf = dependency('gdk-pixbuf-2.0', required: false)
giounix = dependency('gio-unix-2.0', required: false)
if json.found()
    preview_deps = [wayfire, wlroots, wfconfig, cairo, pango, json]
    preview_args = []
    if pixbuf.found() and giounix.found()
        preview_deps += [pixbuf, giounix]
        preview_args += ['-DKITE_HAVE_PIXBUF']
    endif
    # kite-edge: one-finger swipes in from the touch screen's edges (tells the
    # shell over IPC; nothing else needed).
    # kite-rotate: the screen turns with an animation (the shell asks over IPC).
    # kite-power-key: the power button's press, release and hold for the
    # shell, and the screen off on request (the shell asks over IPC).
    # kite-cover: a picture over the screen while what is behind it is made
    # ready: signing in and out, locking and unlocking (asked over IPC).
    # kite-rest: what apps that a phone pauses need (kite-mobile).
    foreach name : ['kite-switcher', 'kite-peek', 'kite-keyboard', 'kite-a11y-keys', 'kite-edge', 'kite-rotate',
                    'kite-power-key', 'kite-overview', 'kite-cover', 'kite-rest']
        shared_module(name, 'src/' + name + '.cpp',
            dependencies: preview_deps,
            cpp_args: preview_args,
            install: true,
            install_dir: plugin_dir)
        install_data('metadata/' + name + '.xml', install_dir: metadata_dir)
    endforeach
else
    warning('nlohmann_json not found: kite-switcher, kite-peek and kite-overview are not built')
endif

# kite-mobile-motion: gestures and movement on a phone (only loaded there, from
# the phone's own wayfire.ini). Its protocol for apps and the shell lies beside
# this folder: ../protocols/kite-motion-v1.xml.
if json.found()
    motion_xml = meson.current_source_dir() / '..' / 'protocols' / 'kite-motion-v1.xml'
    motion_header = custom_target('kite-motion-v1-protocol.h',
        input: motion_xml,
        output: 'kite-motion-v1-protocol.h',
        command: [wl_scanner, 'server-header', '@INPUT@', '@OUTPUT@'])
    motion_code = custom_target('kite-motion-v1-protocol.c',
        input: motion_xml,
        output: 'kite-motion-v1-protocol.c',
        command: [wl_scanner, 'private-code', '@INPUT@', '@OUTPUT@'])
    shared_module('kite-mobile-motion', 'src/kite-mobile-motion.cpp', xdg_shell_header, motion_header, motion_code,
        dependencies: preview_deps,
        cpp_args: preview_args,
        install: true,
        install_dir: plugin_dir)
    install_data('metadata/kite-mobile-motion.xml', install_dir: metadata_dir)
    # The clock, the finger and the camera of tests/film: built on request,
    # never installed.
    if get_option('film')
        shared_module('kite-film', 'tests/film/kite-film.cpp',
            dependencies: preview_deps,
            include_directories: include_directories('src'))
        shared_module('kite-reel', 'tests/film/kite-reel.cpp',
            dependencies: preview_deps)
    endif
else
    warning('nlohmann_json not found: kite-mobile-motion is not built')
endif

# Its springs, fingers and places (meson test).
foreach name : ['motion-spring', 'motion-gesture', 'motion-layout']
    motion_test = executable(name, 'tests/' + name + '.cpp',
        include_directories: include_directories('src'))
    test(name, motion_test)
endforeach

# How even a movement's moments are, and how late frames are counted
# (kite-frame-clock.hpp, meson test).
frame_clock = executable('frame-clock', 'tests/frame-clock.cpp',
    include_directories: include_directories('src'))
test('frame-clock', frame_clock)

# kite-hang: windows whose program stops responding (dimmed, "Not responding",
# the shell's dialog over IPC).
if json.found()
    shared_module('kite-hang', 'src/kite-hang.cpp', xdg_shell_header,
        dependencies: [wayfire, wlroots, wfconfig, cairo, pango, json],
        install: true,
        install_dir: plugin_dir)
    install_data('metadata/kite-hang.xml', install_dir: metadata_dir)
else
    warning('nlohmann_json not found: kite-hang is not built')
endif

# kite-rotate's turn maths (meson test).
turn = executable('turn', 'tests/turn.cpp',
    include_directories: include_directories('src'))
test('turn', turn)

# kite-hang's rules (meson test).
hang_state = executable('hang-state', 'tests/hang-state.cpp',
    include_directories: include_directories('src'))
test('hang-state', hang_state)

# kite-damage's rule (meson test).
damage_rule = executable('damage-rule', 'tests/damage-rule.cpp',
    include_directories: include_directories('src'))
test('damage-rule', damage_rule)

# kite-pen-dot's rules and picture (meson test).
pen_dot = executable('pen-dot', 'tests/pen-dot.cpp',
    include_directories: include_directories('src'))
test('pen-dot', pen_dot)

# Whose a pen's tip is on what the compositor draws (kite-pen.hpp, meson test).
pen_rules = executable('pen-rules', 'tests/pen-rules.cpp',
    include_directories: include_directories('src'))
test('pen-rules', pen_rules)

# When kite-cover's picture is how opaque, and which file it is (meson test).
cover_state = executable('cover-state', 'tests/cover-state.cpp',
    include_directories: include_directories('src'))
test('cover-state', cover_state)

# Which control group an app is in (kite-rest, kite-hang; meson test).
thaw = executable('thaw', 'tests/thaw.cpp',
    include_directories: include_directories('src'))
test('thaw', thaw)

# Who is in a sandbox (kite-mobile-motion; meson test).
sandbox = executable('sandbox', 'tests/sandbox.cpp',
    include_directories: include_directories('src'))
test('sandbox', sandbox)

# kite-splash: the picture on the screen while no compositor runs, between the
# login screen and the desktop (started by kite-greeter and kite-greeter-cage).
# It needs nothing but the C library.
executable('kite-splash', 'src/kite-splash.c',
    install: true,
    install_dir: get_option('prefix') / 'lib/kite/compositor')
splash_draw = executable('kite-splash-draw', 'tests/kite-splash-draw.c',
    include_directories: include_directories('src'))
test('kite-splash-draw', splash_draw)
