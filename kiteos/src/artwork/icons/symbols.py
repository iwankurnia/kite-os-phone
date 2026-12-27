"""Which symbol stands behind which name: KiteOS's one-colour icons are Microsoft's Fluent System Icons.

TABLE has a line for each drawing: "drawing: names". A drawing is
    alert_off      the Fluent icon of that name, Regular
    star*          the same in Filled: only for a state that is on, chosen or bad, as Windows does it
    =wifi-2        one Fluent does not have, put together from its parts in DRAWN below
and a name is its folder and the name without "-symbolic" ("actions/go-up"). The first name holds the
picture, the others lead to it. The folders notes, machines, phone, hicolor, shell and ui are those of
the packages that bring symbols of their own (kite-icons.py, EXTRAS).
hicolor is what every icon pack falls back to: a symbol that only KiteOS's theme has, on something that is
blank without it (the on-screen keyboard's keys), is there too, for whoever picks another pack in Settings.

fluent-import.py takes what is named here out of the pinned Fluent package; kite-icons.py writes it.
Each size has Microsoft's own drawing for it (16, 20, 24). Where there is none, fit() moves the
nearest one onto the pixels of that size.
"""
import json
import math
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
SOURCE = VERSION = None                    # set by load()

TABLE = """
# arrows, adding, closing
arrow_up: actions/go-up status/network-transmit
arrow_right: actions/go-next
arrow_down: actions/go-down status/network-receive
arrow_left: actions/go-previous
chevron_up: actions/pan-up
chevron_right: actions/pan-end
chevron_down: actions/pan-down
chevron_left: actions/pan-start
arrow_upload: actions/go-top
arrow_download: places/folder-download places/folder-downloads actions/document-save-download emblems/emblem-downloads actions/go-bottom machines/kite-machines-pull
arrow_previous: actions/go-first
arrow_next: actions/go-last
home: places/user-home actions/go-home actions/go-home-alt
add: actions/list-add actions/tab-new actions/value-increase actions/zoom-in-plain
subtract: actions/list-remove actions/value-decrease actions/window-minimize
dismiss: actions/window-close actions/process-stop actions/edit-delete-remove
maximize: actions/window-maximize
square_multiple: actions/window-restore actions/kite-taskview hicolor/kite-taskview

# editing and files
document_settings: actions/document-page-setup
text_bullet_list_dismiss: actions/list-remove-all
arrow_bounce: actions/go-jump
copy: actions/edit-copy
cut: actions/edit-cut
clipboard_paste: actions/edit-paste
delete: actions/edit-delete places/user-trash
search: actions/edit-find actions/system-search categories/preferences-system-search actions/kite-search hicolor/kite-search actions/kite-paint-magnifier
text_replace: actions/edit-find-replace
select_all_on: actions/edit-select-all
arrow_undo: actions/edit-undo actions/document-revert
arrow_redo: actions/edit-redo
dismiss_circle: actions/edit-clear status/dialog-error status/sync-error
document_add: actions/document-new actions/kite-preview-page-insert
folder_open: actions/document-open places/folder-open places/folder-drag-accept status/folder-visiting apps/system-file-manager
save: actions/document-save devices/media-floppy
save_edit: actions/document-save-as
print: devices/printer devices/printer-network actions/document-print status/printer-printing
document_search: actions/document-print-preview
send: actions/document-send actions/mail-send actions/send-to
edit: actions/document-edit actions/kite-paint-pencil notes/kite-notes-pencil
rename: actions/edit-rename
signature: actions/signature actions/document-edit-sign
folder_add: actions/folder-new
folder_arrow_right: actions/folder-move
folder_multiple: actions/folder-copy
folder_search: actions/folder-saved-search
wrench: actions/document-properties

# views
=two-pages: actions/view-dual
=systray: status/focus-legacy-systray
grid: actions/view-grid machines/kite-machines-overview
apps: actions/view-app-grid categories/preferences-desktop-apps categories/applications-other
text_bullet_list: actions/view-list actions/view-list-bullet
arrow_clockwise: actions/view-refresh
arrow_sync: emblems/emblem-synchronizing status/sync-synchronizing emblems/emblem-synchronized apps/system-software-update
more_vertical: actions/view-more
more_horizontal: actions/view-more-horizontal status/content-loading
arrow_sort_up_lines: actions/view-sort-ascending
arrow_sort_down_lines: actions/view-sort-descending
full_screen_maximize: actions/view-fullscreen
full_screen_minimize: actions/view-restore
navigation: actions/open-menu
zoom_in: actions/zoom-in
zoom_out: actions/zoom-out
page_fit: actions/zoom-fit-best
ratio_one_to_one: actions/zoom-original
arrow_rotate_clockwise: actions/object-rotate-right actions/kite-paint-rotate
arrow_rotate_counterclockwise: actions/object-rotate-left
flip_horizontal: actions/object-flip-horizontal actions/kite-paint-flip actions/view-mirror
flip_vertical: actions/object-flip-vertical
checkmark: actions/object-select
eye: actions/view-reveal
eye_off: actions/view-conceal
document_page_break: actions/view-continuous
document_one_page: actions/view-paged
text_wrap: actions/view-wrapped
text_number_list_ltr: actions/view-list-ordered
filter: actions/view-filter actions/filter

# Files' menus, and Preview
square: actions/kite-files-view-xlarge
dock_row: actions/kite-files-view-medium
line_horizontal_4: actions/kite-files-view-details
apps_list_detail: actions/kite-files-view-tiles
arrow_minimize_vertical: actions/kite-files-compact
panel_left: actions/kite-preview-sidebar actions/kite-files-navigation-pane actions/sidebar-show
panel_right: actions/kite-files-preview-pane actions/sidebar-show-right
checkbox_checked: actions/kite-files-check-boxes actions/checkbox-checked
=extension: actions/kite-files-extensions
text_sort_ascending: actions/kite-files-sort-name
data_bar_vertical_ascending: actions/kite-files-sort-size
=menu-dot: actions/kite-files-menu-dot
crop: actions/kite-preview-crop actions/kite-paint-crop
square_hint: actions/kite-preview-select actions/kite-paint-select actions/edit-select
pen: actions/kite-preview-pen notes/kite-notes-pen notes/kite-notes-ballpoint
line: actions/kite-preview-line actions/kite-paint-line notes/kite-notes-line
arrow_up_right: actions/kite-preview-arrow notes/kite-notes-arrow
rectangle_landscape: actions/kite-preview-rect actions/kite-paint-rounded
oval: actions/kite-preview-ellipse actions/kite-paint-ellipse notes/kite-notes-ellipse
comment_note: actions/kite-preview-note
highlight: actions/kite-preview-highlight notes/kite-notes-highlighter
=i-beam: actions/kite-preview-textselect
options: actions/kite-preview-adjust
resize: actions/kite-preview-resize actions/kite-paint-resize
slide_play: actions/kite-preview-slideshow

# Paint
=natural-pencil: actions/kite-paint-natural
paint_brush: actions/kite-paint-brush categories/preferences-desktop-appearance apps/preferences-desktop-theme
calligraphy_pen: actions/kite-paint-calligraphy notes/kite-notes-fountain
spray_can: actions/kite-paint-airbrush
eraser: actions/kite-paint-eraser actions/edit-clear-all notes/kite-notes-eraser
paint_bucket: actions/kite-paint-fill
eyedropper: actions/kite-paint-picker actions/color-select
text_t: actions/kite-paint-text notes/kite-notes-text
text_font: categories/preferences-desktop-font actions/font-select mimetypes/font-x-generic
text_font_size: actions/kite-text-size hicolor/kite-text-size
text_add_t: actions/insert-text
lasso: actions/kite-paint-select-free notes/kite-notes-lasso
=curve: actions/kite-paint-curve
=rectangle: actions/kite-paint-rectangle notes/kite-notes-rectangle
triangle: actions/kite-paint-triangle notes/kite-notes-triangle
=block-arrow: actions/kite-paint-arrow
star: actions/non-starred actions/kite-paint-star
pentagon: actions/kite-paint-polygon
color_line: actions/kite-paint-outline
color_fill: actions/kite-paint-shape-fill
line_thickness: actions/kite-paint-size
color: actions/kite-paint-colours categories/preferences-color categories/applications-graphics notes/kite-notes-colour
image: places/folder-pictures apps/image-viewer mimetypes/image-x-generic emblems/emblem-photos actions/kite-paint-image
image_add: actions/insert-image

# playing
=play-in-order: actions/media-playlist-consecutive
play: actions/media-playback-start
pause: actions/media-playback-pause
stop: actions/media-playback-stop
record: actions/media-record
next: actions/media-skip-forward
previous: actions/media-skip-backward
fast_forward: actions/media-seek-forward
rewind: actions/media-seek-backward
closed_caption: actions/media-view-subtitles
arrow_eject: actions/media-eject
arrow_repeat_all: status/media-playlist-repeat
arrow_repeat_1: status/media-playlist-repeat-song
arrow_shuffle: status/media-playlist-shuffle
play_circle: categories/applications-multimedia

# power and session
pin: actions/pin actions/view-pin
power: actions/system-shutdown categories/preferences-system-power apps/gnome-power-manager
arrow_counterclockwise: actions/system-reboot
weather_moon: actions/system-suspend status/kite-theme-dark status/weather-clear-night
weather_snowflake: actions/system-hibernate
lock_closed: status/changes-prevent actions/system-lock-screen status/locked emblems/emblem-readonly status/channel-secure notes/kite-notes-lock
lock_open: status/changes-allow status/channel-insecure
sign_out: actions/system-log-out actions/application-exit
person_swap: actions/system-switch-user
window_play: actions/system-run
grid_dots: actions/kite-start hicolor/kite-start
screenshot: apps/applets-screenshooter apps/screenshooter apps/kite-screenshot

# marks
arrow_up_exclamation: status/software-update-urgent
bookmark: actions/bookmark-new
star*: actions/starred
star_half: status/semi-starred
star_add: actions/star-new
location: actions/mark-location status/location-services-active
location_off: status/location-services-disabled
my_location: actions/find-location
checkmark_circle*: emblems/emblem-ok emblems/emblem-default emblems/emblem-checked actions/mail-mark-notjunk
heart: emblems/emblem-favorite categories/emoji-symbols actions/emote-love
settings: categories/applications-system emblems/emblem-system apps/kite-shell-settings apps/preferences-system categories/preferences-other apps/preferences-desktop
error_circle*: emblems/emblem-important
important: actions/mail-mark-important
share_android: emblems/emblem-shared categories/preferences-system-sharing
link: actions/insert-link emblems/emblem-symbolic-link
link_dismiss: actions/link-broken
prohibited: emblems/emblem-unreadable actions/action-unavailable
warning: status/dialog-warning status/weather-severe-alert notes/kite-notes-error
info: status/dialog-information actions/help-about categories/preferences-system-details
question_circle: status/dialog-question actions/help-faq actions/help-contents apps/help-browser apps/system-help
key: status/dialog-password status/key
password: apps/preferences-desktop-user-password
checkmark_circle: actions/selection-mode
hourglass: status/image-loading actions/kite-clock-timer
spinner_ios: status/process-working
image_off: status/image-missing
arrow_circle_up: status/software-update-available

# network, Bluetooth, sound
=wifi-0: status/network-wireless-signal-none status/network-wireless-acquiring
=wifi-1: status/network-wireless-signal-weak
=wifi-2: status/network-wireless-signal-ok
=wifi-3: status/network-wireless-signal-good
wifi_1: status/network-wireless-signal-excellent status/network-wireless status/network-wireless-connected
wifi_warning: status/network-wireless-no-route
=wifi-none: status/network-wireless-offline status/network-wireless-hardware-disabled
wifi_off: status/network-wireless-disabled
wifi_lock: status/network-wireless-encrypted
=wired: status/network-wired status/network-idle
=wired-dim: status/network-wired-acquiring
arrow_bidirectional_up_down: status/network-transmit-receive actions/mail-send-receive
globe_prohibited: status/network-offline status/network-wired-offline
globe_error: status/network-error status/network-wired-no-route status/network-no-route
shield_lock: status/network-vpn status/network-vpn-acquiring status/network-vpn-disconnected
shield_prohibited: status/network-vpn-disabled status/network-vpn-no-route
live: status/network-wireless-hotspot
airplane: status/airplane-mode categories/emoji-travel
=airplane-off: status/airplane-mode-disabled
bluetooth: status/bluetooth-active status/bluetooth categories/preferences-system-bluetooth status/bluetooth-disconnected
bluetooth_connected: status/bluetooth-connected status/bluetooth-paired
bluetooth_searching: status/bluetooth-acquiring
bluetooth_disabled: status/bluetooth-disabled status/bluetooth-hardware-disabled
speaker_mute: status/audio-volume-muted
=volume-1: status/audio-volume-low
=volume-2: status/audio-volume-medium
speaker_2: status/audio-volume-high status/audio-volume-overamplified categories/preferences-desktop-sound apps/multimedia-volume-control
mic: status/microphone-sensitivity-high status/microphone-sensitivity-medium status/microphone-sensitivity-low devices/audio-input-microphone
mic_off: status/microphone-sensitivity-muted status/microphone-disabled status/microphone-hardware-disabled
=cellular-0: status/network-cellular-signal-none status/network-cellular-acquiring
=cellular-1: status/network-cellular-signal-weak
=cellular-2: status/network-cellular-signal-ok
=cellular-3: status/network-cellular-signal-good
cellular_data_1: status/network-cellular-signal-excellent status/network-cellular-connected status/network-cellular
cellular_off: status/network-cellular-disabled status/network-cellular-hardware-disabled
cellular_warning: status/network-cellular-offline status/network-cellular-no-route
=cellular-2g: status/network-cellular-2g
cellular_3g: status/network-cellular-3g
cellular_4g: status/network-cellular-4g
cellular_5g: status/network-cellular-5g
=cellular-e: status/network-cellular-edge
=cellular-g: status/network-cellular-gprs
=cellular-h: status/network-cellular-hspa

# battery, power modes, screen
=screens-wide: status/kite-cast-extend devices/video-joined-displays
battery_0: status/battery-level-0 status/battery-empty
battery_1: status/battery-level-10
battery_2: status/battery-level-20
battery_3: status/battery-level-30 status/battery-low
battery_4: status/battery-level-40
battery_5: status/battery-level-50
battery_6: status/battery-level-60
battery_7: status/battery-level-70 status/battery-good
battery_8: status/battery-level-80
battery_9: status/battery-level-90
battery_10: status/battery-level-100 status/battery status/battery-full
battery_charge_0: status/battery-level-0-charging status/battery-empty-charging
battery_charge_1: status/battery-level-10-charging status/battery-caution-charging
battery_charge_2: status/battery-level-20-charging
battery_charge_3: status/battery-level-30-charging status/battery-low-charging
battery_charge_4: status/battery-level-40-charging
battery_charge_5: status/battery-level-50-charging
battery_charge_6: status/battery-level-60-charging
battery_charge_7: status/battery-level-70-charging status/battery-good-charging status/battery-action
battery_charge_8: status/battery-level-80-charging
battery_charge_9: status/battery-level-90-charging
battery_charge_10: status/battery-level-100-charging status/battery-full-charging status/battery-full-charged status/battery-level-100-charged
battery_warning: status/battery-caution
=battery-missing: status/battery-missing
leaf_one: status/power-profile-power-saver categories/emoji-nature
gauge: status/power-profile-balanced
flash: status/power-profile-performance devices/thunderbolt
=flash-dim: status/thunderbolt-acquiring
brightness_high: status/display-brightness status/display-brightness-high status/display-brightness-medium
brightness_low: status/display-brightness-low
weather_sunny: status/weather-clear status/kite-theme-light
=brightness-auto: status/kite-brightness-auto
=night-light: status/night-light status/night-light-disabled
dark_theme: status/kite-theme-mixed
desktop: devices/video-display devices/display categories/preferences-desktop-display devices/video-single-display places/user-desktop status/kite-layout-desktop
tablet: devices/tablet devices/computer-apple-ipad status/kite-layout-tablet status/orientation-landscape
=circle-a: status/kite-layout-auto
orientation: status/rotation-allowed
=rotation-locked: status/rotation-locked
=landscape-inverse: status/orientation-landscape-inverse
=portrait: status/orientation-portrait-right
=portrait-inverse: status/orientation-portrait-left
alert: status/notifications status/notification categories/preferences-system-notifications
alert_off: status/notification-disabled
alert_snooze: status/notifications-disabled status/notifications-disabled-dnd
keyboard_shift_uppercase: status/caps-lock
share_screen_start: status/kite-screen-share status/screen-shared
cast: status/kite-cast
=screens-same: status/kite-cast-duplicate
=screens-second: status/kite-cast-second
mic*: status/kite-microphone-in-use
video*: status/kite-camera-in-use
window_multiple: status/focus-windows
window_header_horizontal: status/focus-top-bar

# the on-screen keyboard's own keys (oskview.py)
keyboard_shift: actions/kite-osk-shift hicolor/kite-osk-shift
keyboard_shift*: actions/kite-osk-shift-lock hicolor/kite-osk-shift-lock
backspace: actions/kite-osk-backspace hicolor/kite-osk-backspace
arrow_enter_left: actions/kite-osk-enter hicolor/kite-osk-enter
keyboard_layout_split: actions/kite-osk-split hicolor/kite-osk-split

# safety and people
shield_checkmark: status/security-high categories/preferences-system-privacy
shield: status/security-medium
shield_error: status/security-low
presence_available*: status/user-available
presence_away*: status/user-away status/user-idle
presence_dnd*: status/user-busy
presence_offline: status/user-offline
presence_unknown: status/user-invisible status/user-not-tracked status/user-status-pending
person: status/avatar-default status/user-info categories/emoji-body
contact_card: places/user-identity
people: categories/preferences-system-users apps/system-users
person_add: actions/contact-new
book_contacts: mimetypes/x-office-address-book actions/address-book-new
person_passkey: status/passkey status/auth-passkey
incognito: status/private-browsing

# places
folder_globe: places/folder-remote
folder_people: places/folder-publicshare
bookmark_multiple: places/user-bookmarks
=template: places/folder-templates
folder: places/folder mimetypes/inode-directory
document: places/folder-documents emblems/emblem-documents mimetypes/x-office-document notes/kite-notes-paper
document_text: mimetypes/text-x-generic
music_note_2: places/folder-music mimetypes/audio-x-generic
video_clip: places/folder-videos mimetypes/video-x-generic
globe: categories/preferences-system-network categories/globe apps/web-browser
globe_shield: categories/preferences-system-network-proxy
delete*: places/user-trash-full
server: places/network-server devices/server
=kite: places/start-here apps/kiteos places/distributor-logo

# devices
=computer: devices/computer
=cassette: devices/media-tape
=colorimeter: devices/colorimeter-colorhug
=console: devices/game-console
=modem: devices/modem
=smartcard: devices/auth-smartcard
=pen-tablet: devices/input-tablet
=scanner: devices/scanner
=player: devices/multimedia-player devices/multimedia-player-apple-ipod-touch
=drives: devices/drive-multidisk
=sound-card: devices/audio-card
=webcam: devices/camera-web
=projector: devices/display-projector
=printer-warning: status/printer-warning
=wired-none: status/network-wired-disconnected status/network-wired-unavailable
=workgroup: places/network-workgroup
hard_drive: devices/drive-harddisk devices/drive-harddisk-solidstate devices/drive-harddisk-system devices/drive-harddisk-ieee1394 devices/drive-harddisk-usb machines/kite-machines-volume
usb_stick: devices/drive-removable-media devices/drive-removable-media-usb devices/media-removable
cd: devices/media-optical devices/drive-optical devices/media-optical-cd-audio devices/media-optical-bd devices/media-optical-cd devices/media-optical-dvd
=sd-card: devices/media-flash
laptop: devices/computer-laptop notes/kite-notes-local
laptop_dismiss: devices/computer-fail
phone: devices/phone devices/phone-apple-iphone devices/smartphone devices/pda
call: devices/phone-old actions/call-start
keyboard: devices/input-keyboard actions/kite-osk-join categories/preferences-desktop-keyboard categories/preferences-desktop-keyboard-shortcuts hicolor/kite-osk-join
keyboard*: shell/keyboard-filled
=keyboard-light: devices/keyboard-brightness
=mouse: devices/input-mouse categories/preferences-desktop-peripherals categories/preferences-system-devices
=touchpad: devices/input-touchpad
=touchpad-off: status/touchpad-disabled
hand_right_off: status/touch-disabled
speaker_box: devices/audio-speakers
headphones: devices/audio-headphones
headset: devices/audio-headset
camera: devices/camera devices/camera-photo
video: devices/camera-video
camera_off: status/camera-disabled status/camera-hardware-disabled
fingerprint: devices/fingerprint devices/auth-fingerprint
scan_person: devices/auth-face
xbox_controller: devices/input-gaming
games: categories/applications-games
router: devices/router
=switch: devices/network-switch
=printer-error: status/printer-error
plug_connected: devices/ac-adapter machines/kite-machines-network
sim: devices/auth-sim
=sim-missing: devices/auth-sim-missing
=sim-locked: devices/auth-sim-locked
payment: actions/payment-card
dialpad: devices/input-dialpad
tv: devices/tv
=ups: devices/uninterruptible-power-supply
usb: devices/usb
=printer-3d: devices/printer-3d
headset_vr: devices/headset-vr
=power-strip: devices/power-strip
=nfc: status/nfc

# Settings' pages and apps
people_lock: categories/preferences-system-parental-controls
person_link: apps/goa-panel
wallpaper: categories/preferences-desktop-wallpaper
clock: categories/preferences-system-time apps/clock
history: actions/document-open-recent categories/emoji-recent
local_language: categories/preferences-desktop-locale
calendar: apps/office-calendar mimetypes/x-office-calendar
developer_board: categories/preferences-system-drivers apps/kite-drivers devices/cpu mimetypes/application-x-firmware
window_console: apps/utilities-terminal apps/kite-terminal apps/terminal
notepad: apps/accessories-text-editor apps/kite-text apps/text-editor
calculator: apps/accessories-calculator apps/kite-calc
pulse_square: apps/utilities-system-monitor apps/kite-tasks
shopping_bag: apps/system-software-install apps/kite-apps
toolbox: categories/applications-utilities
wrench_screwdriver: categories/applications-engineering machines/kite-machines-build
beaker: categories/applications-science
book_letter: categories/accessories-dictionary
omega: categories/accessories-character-map
accessibility: categories/preferences-desktop-accessibility
layout_column_two_split_right: categories/preferences-desktop-multitasking
desktop_arrow_right: categories/preferences-desktop-remote-desktop
=screensaver: categories/preferences-desktop-screensaver
weather_cloudy: status/weather-overcast
emoji: categories/emoji-people status/face-smile
food: categories/emoji-food categories/food
lightbulb: categories/emoji-objects
flag: categories/emoji-flags actions/kite-clock-lap
sport_soccer: categories/emoji-activities

# file types
box: mimetypes/package-x-generic mimetypes/application-x-appliance
folder_zip: mimetypes/application-x-archive mimetypes/application-zip devices/media-zip
app_generic: mimetypes/application-x-executable
settings_cog_multiple: mimetypes/application-x-sharedlib
document_code: mimetypes/text-x-script
document_pdf: mimetypes/application-pdf
certificate: mimetypes/application-certificate
rss: mimetypes/application-rss+xml
puzzle_piece: mimetypes/application-x-addon
shapes: mimetypes/x-office-drawing notes/kite-notes-shapes
slide_text: mimetypes/x-office-presentation
table_simple: mimetypes/x-office-spreadsheet

# text
text_plain: actions/format-text-plaintext
text_rich: actions/format-text-rich
text_align_left: actions/format-justify-left
text_align_center: actions/format-justify-center
text_align_right: actions/format-justify-right
text_align_justify: actions/format-justify-fill
text_indent_increase_ltr: actions/format-indent-more
text_indent_decrease_ltr: actions/format-indent-less
text_paragraph_direction_right: actions/format-text-direction-ltr actions/format-text-direction
text_paragraph_direction_left: actions/format-text-direction-rtl
text_bold: actions/format-text-bold
text_italic: actions/format-text-italic
text_underline: actions/format-text-underline
text_strikethrough: actions/format-text-strikethrough
text_proofing_tools: actions/tools-check-spelling actions/error-correct
add_square: actions/insert-object
re_order_dots_vertical: actions/list-drag-handle
=handle-end: actions/selection-end
=handle-start: actions/selection-start
checkbox_unchecked: actions/checkbox
checkbox_indeterminate: actions/checkbox-mixed
circle: actions/radio
radio_button*: actions/radio-checked
subtract_circle: actions/radio-mixed

# mail, calls, calendar
mail_shield: status/mail-signed status/mail-signed-verified
mail_add: actions/mail-message-new
mail: emblems/emblem-mail
arrow_reply: actions/mail-reply-sender status/mail-replied
arrow_reply_all: actions/mail-reply-all
arrow_forward: actions/mail-forward
mail_prohibited: actions/mail-mark-junk
mail_unread: status/mail-unread actions/mail-mark-unread
mail_read: status/mail-read actions/mail-mark-read
attach: status/mail-attachment
mail_inbox: places/mail-inbox
mail_arrow_up: places/mail-outbox
archive: places/mail-archive
call_end: actions/call-stop
call_inbound: actions/call-incoming
call_outbound: actions/call-outgoing
call_missed: actions/call-missed
chat_add: actions/chat-message-new
comment: actions/comment
comment_multiple: actions/comments
calendar_add: actions/appointment-new
calendar_cancel: status/appointment-missed
calendar_clock: status/appointment-soon
calendar_checkmark: status/task-due
calendar_error: status/task-past-due
calendar_day: actions/calendar-day
calendar_week: actions/calendar-week

# weather and faces
weather_humidity: status/humidity
=face-smirk: status/face-smirk
weather_partly_cloudy_day: status/weather-few-clouds
weather_partly_cloudy_night: status/weather-few-clouds-night
weather_fog: status/weather-fog
weather_rain: status/weather-showers
weather_rain_showers_day: status/weather-showers-scattered
weather_snow: status/weather-snow
weather_thunderstorm: status/weather-storm
=tornado: status/weather-tornado
weather_squalls: status/weather-windy
=sunrise: status/daytime-sunrise
=sunset: status/daytime-sunset
temperature: status/temperature
emoji_laugh: status/face-laugh
=face-smile-big: status/face-smile-big
emoji_sad: status/face-sad
emoji_meh: status/face-plain
=face-angel: status/face-angel
emoji_angry: status/face-angry
emoji_sad_slight: status/face-confused
=face-cool: status/face-cool
=face-crying: status/face-crying
=face-devilish: status/face-devilish
=face-embarrassed: status/face-embarrassed
=face-glasses: status/face-glasses
=face-kiss: status/face-kiss
=face-monkey: status/face-monkey
=face-raspberry: status/face-raspberry
=face-shutmouth: status/face-shutmouth
=face-sick: status/face-sick
emoji_surprise: status/face-surprise
=face-tired: status/face-tired
=face-uncertain: status/face-uncertain
=face-wink: status/face-wink
=face-worried: status/face-worried
=face-yawn: status/face-yawn

# the cloud, and everyday subjects
=podcast: actions/podcast
=antenna: actions/radio-antenna
=hospital: places/hospital
cloud: status/cloud
cloud_arrow_up: status/cloud-upload notes/kite-notes-pending
cloud_arrow_down: status/cloud-download
cloud_off: status/cloud-offline
cloud_checkmark: status/cloud-synchronized status/cloud-ok notes/kite-notes-synced
cloud_error: status/cloud-error
sparkle: actions/sparkle
translate: actions/translate
ruler: actions/ruler
layer: actions/layers machines/kite-machines-image
cube: actions/cube
picture_in_picture: actions/picture-in-picture
gif: actions/gif
sticker: actions/sticker
filmstrip: actions/film
tag: actions/tag
table: actions/table
grid_kanban: actions/kanban
task_list_square_ltr: actions/checklist actions/view-task
data_trending: actions/chart-line
data_pie: actions/chart-pie
database: actions/database
bug: actions/bug actions/tools-report-bug
code: actions/code
qr_code: actions/qr-code
barcode_scanner: actions/barcode
arrow_import: actions/import actions/document-import
arrow_export_ltr: actions/export actions/document-export
megaphone: actions/megaphone
thumb_like: actions/thumbs-up
thumb_dislike: actions/thumbs-down
bot: actions/robot
snooze: status/snooze status/alarm-snooze
map: places/map
compass_northwest: places/compass
building_shop: places/shop
building_bank: places/bank
building: places/building
briefcase: places/briefcase
hat_graduation: places/school
vehicle_car: categories/car
vehicle_bus: categories/bus
vehicle_subway: categories/train
vehicle_bicycle: categories/bicycle
vehicle_ship: categories/ship
person_walking: categories/walking
cart: actions/shopping-cart
ticket_diagonal: actions/ticket
gift: actions/gift
trophy: actions/trophy
=dice: categories/dice
animal_paw_print: categories/paw
tree_deciduous: categories/tree
umbrella: categories/umbrella
pill: categories/pill
glasses: categories/eyeglasses
layout_column_two: actions/window-snap machines/kite-machines-columns
scales: actions/scale
window_new: actions/window-new
camera_switch: actions/kite-camera-switch actions/camera-switch
timer: actions/kite-camera-timer actions/kite-clock-stopwatch
clock_alarm: actions/kite-clock-alarm status/alarm

# the marks in ticked boxes (white, and black for dark mode)
checkmark*: ui/kite-check
subtract*: ui/kite-dash

# only in Notes, Machines and Phone
inking_tool: actions/kite-paint-marker notes/kite-notes-marker
notebook: notes/kite-notes-notebook
tap_single: notes/kite-notes-touch
broom: machines/kite-machines-clean
=container: machines/kite-machines-container
ram: machines/kite-machines-memory
desktop_cursor: machines/kite-machines-screen
=vm: machines/kite-machines-vm
phone_vibrate: phone/kite-phone-vibrate
"""


def table():
    """[(drawing, [names])], in the order written."""
    out = []
    for line in TABLE.splitlines():
        if line and not line.startswith("#"):
            drawing, names = line.split(": ")
            out.append((drawing, names.split()))
    return out


# ── upstream path data as numbers ──
_LETTER = re.compile(r"[\s,]*([A-Za-z])")
_NUMBER = re.compile(r"[\s,]*([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)")
_FLAG = re.compile(r"[\s,]*([01])")


def contours(d):
    """Path data (also relative and shortened, as Microsoft's package has it) as the contours
    kite-icons.py works with: [start, [("L", p) | ("Q", c, p) | ("C", c1, c2, p) |
    ("A", rx, ry, turn, large, sweep, p), ...]]."""
    out, cur, seg, cmd, bend, i = [], (0.0, 0.0), None, None, None, 0

    def number(pattern=_NUMBER):
        nonlocal i
        m = pattern.match(d, i)
        i = m.end()
        return float(m.group(1))

    def point():
        x, y = number(), number()
        return (cur[0] + x, cur[1] + y) if cmd.islower() else (x, y)
    while True:
        m = _LETTER.match(d, i)
        if m:
            cmd, i = m.group(1), m.end()
        elif not _NUMBER.match(d, i):
            break
        up, by = cmd.upper(), cur if cmd.islower() else (0, 0)
        if up == "Z":
            cur, seg, bend = seg[0] if seg else cur, None, None
            continue
        if up == "M":
            cur, bend = point(), None
            seg = [cur, []]
            out.append(seg)
            cmd = "l" if cmd == "m" else "L"
            continue
        if seg is None:                    # drawing goes on after a Z without a new M
            seg = [cur, []]
            out.append(seg)
        mirrored = (2 * cur[0] - bend[1][0], 2 * cur[1] - bend[1][1]) if bend and bend[0] == {"S": "C", "T": "Q"}.get(up) else cur
        if up == "H":
            s = ("L", (number() + by[0], cur[1]))
        elif up == "V":
            s = ("L", (cur[0], number() + by[1]))
        elif up == "A":
            s = ("A", number(), number(), number(), int(number(_FLAG)), int(number(_FLAG)), point())
        else:
            s = {"L": lambda: ("L", point()), "C": lambda: ("C", point(), point(), point()), "S": lambda: ("C", mirrored, point(), point()),
                 "Q": lambda: ("Q", point(), point()), "T": lambda: ("Q", mirrored, point())}[up]()
        bend = (s[0], s[-2]) if s[0] in "CQ" else None
        seg[1].append(s)
        cur = s[-1]
    return [c for c in out if c[1]]


# ── what Fluent does not have, from its parts and in its hand ──
# Lines of 1 px (1.5 at 24) with round ends; places are given in the 20 px box. Each drawing is a
# list of layers (contours, opacity, cut): cut are shapes taken out of the layer.
FAINT = 0.35                               # the part of a signal that is not reached


class Pen:
    """Draws in a box of n pixels: Fluent's own icons (icon) and plain shapes beside them."""

    def __init__(self, n, icons):
        self.n, self.k, self.w, self.icons = n, n / 20, 1.5 if n == 24 else 1.0, icons

    def icon(self, name, at=None):
        """The contours of a Fluent icon, as drawn for this size where it was."""
        from_ = next(s for s in (self.n, 20, 24, 16) if str(s) in self.icons[name])
        cs = scaled(contours(self.icons[name][str(from_)]), self.n / from_)
        return self.moved(cs, *at) if at else cs

    def moved(self, cs, x=0, y=0, k=1.0, turn=0):
        """Moved by x, y, made k times as large and turned round the middle."""
        c, s, m = round(math.cos(math.radians(turn)), 9) * k, round(math.sin(math.radians(turn)), 9) * k, self.n / 2
        return mapped(cs, (c, s, -s, c, m - c * m + s * m + x * self.k, m - s * m - c * m + y * self.k))

    def dot(self, x, y, r):
        x, y, r = x * self.k, y * self.k, r * self.k
        return [[(x - r, y), [("A", r, r, 0, 1, 1, (x + r, y)), ("A", r, r, 0, 1, 1, (x - r, y))]]]

    def line(self, *pts, closed=False, w=None):
        """A line through the points, round at its ends and corners."""
        h, out = (w or self.w) / 2, []
        pts = [(x * self.k, y * self.k) for x, y in pts]
        for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1] if closed else pts[1:]):
            d = math.hypot(x1 - x0, y1 - y0)
            ux, uy = -(y1 - y0) / d * h, (x1 - x0) / d * h
            out.append([(x0 - ux, y0 - uy), [("L", (x1 - ux, y1 - uy)), ("A", h, h, 0, 0, 1, (x1 + ux, y1 + uy)),
                                             ("L", (x0 + ux, y0 + uy)), ("A", h, h, 0, 0, 1, (x0 - ux, y0 - uy))]])
        return out

    def slab(self, x0, y0, x1, y1, r=0.0):
        """A solid box with round corners."""
        return [_box(*(v * self.k for v in (x0, y0, x1, y1, r)))]

    def frame(self, x0, y0, x1, y1, r=2.0):
        """The same as a line; the box is its outside."""
        x0, y0, x1, y1, r, w = *(v * self.k for v in (x0, y0, x1, y1, r)), self.w
        inner = _box(x0 + w, y0 + w, x1 - w, y1 - w, max(r - w, 0))
        return [_box(x0, y0, x1, y1, r), _back(inner)]

    def arc(self, x, y, r, a0, a1):
        """Part of a circle as a line, clockwise from a0 to a1 (degrees, 0 is up)."""
        x, y, r, h = x * self.k, y * self.k, r * self.k, self.w / 2

        def at(a, r_):
            return (x + r_ * math.sin(math.radians(a)), y - r_ * math.cos(math.radians(a)))
        big = int(a1 - a0 > 180)
        return [[at(a0, r + h), [("A", r + h, r + h, 0, big, 1, at(a1, r + h)), ("A", h, h, 0, 0, 1, at(a1, r - h)),
                                 ("A", r - h, r - h, 0, big, 0, at(a0, r - h)), ("A", h, h, 0, 0, 1, at(a0, r + h))]]]

    def ring(self, x, y, r):
        """A circle as a line; r is its outside."""
        return self.dot(x, y, r) + [_back(c) for c in self.dot(x, y, r - self.w / self.k)]

    def slashed(self, cs):
        return [(cs, 1, self.line((2.5, 2.5), (17.5, 17.5), w=3 * self.w)), (self.line((2.5, 2.5), (17.5, 17.5)), 1, None)]

    def crossed(self, cs, opacity=1):
        """With Fluent's small round badge and its cross at the lower right, as link_dismiss has it."""
        badge = [c for c in self.icon("link_dismiss") if _box_of([c])[0] > self.n * .4 and _box_of([c])[1] > self.n * .4]
        x0, y0, x1, y1 = _box_of(badge)
        return [(cs, opacity, self.dot((x0 + x1) / 2 / self.k, (y0 + y1) / 2 / self.k, (x1 - x0) / 2 / self.k + 1)), (badge, 1, None)]

    def warned(self, cs):
        """With a warning triangle at the lower right, as battery_warning has it at the left."""
        sign = [c for c in self.icon("battery_warning") if _box_of([c])[2] < self.n * .56 and _box_of([c])[1] > self.n * .4]
        return [(cs, 1, self.line((13.5, 11), (10.5, 17), (16.5, 17), closed=True, w=4) + self.slab(12, 13, 15, 17)), (self.moved(sign, 9), 1, None)]

    def padlock(self, x=0):
        """The small padlock of wifi_lock, which stands at its lower left."""
        return self.moved([c for c in self.icon("wifi_lock") if _box_of([c])[1] > 8.8 * self.k and _box_of([c])[0] < 8.2 * self.k], x)

    def face(self, mouth, eyes=None):
        return [(self.ring(10, 10, 8) + (self.dot(7.5, 8.5, 1) + self.dot(12.5, 8.5, 1) if eyes is None else eyes) + mouth, 1, None)]


def _box(x0, y0, x1, y1, r):
    if r < 0.05:
        return [(x0, y0), [("L", (x1, y0)), ("L", (x1, y1)), ("L", (x0, y1)), ("L", (x0, y0))]]
    return [(x0 + r, y0), [("L", (x1 - r, y0)), ("A", r, r, 0, 0, 1, (x1, y0 + r)), ("L", (x1, y1 - r)), ("A", r, r, 0, 0, 1, (x1 - r, y1)),
                           ("L", (x0 + r, y1)), ("A", r, r, 0, 0, 1, (x0, y1 - r)), ("L", (x0, y0 + r)), ("A", r, r, 0, 0, 1, (x0 + r, y0))]]


def _back(c):
    """A contour the other way round: a hole."""
    ends = [c[0]] + [s[-1] for s in c[1]]
    segs = [(s[0], *s[1:5], 1 - s[5], ends[i]) if s[0] == "A" else (s[0], *reversed(s[1:-1]), ends[i]) for i, s in enumerate(c[1])]
    return [ends[-1], segs[::-1]]


def _box_of(cs):
    pts = [p for start, segs in cs for p in [start] + [s[-1] for s in segs]]
    return min(x for x, _ in pts), min(y for _, y in pts), max(x for x, _ in pts), max(y for _, y in pts)


def mapped(cs, m):
    """Through an even scale, a turn and a move (a, b, c, d, e, f)."""
    a, b, c, d, e, f = m
    k = math.hypot(a, b)

    def to(p):
        return (a * p[0] + c * p[1] + e, b * p[0] + d * p[1] + f)
    return [[to(start), [("A", s[1] * k, s[2] * k, s[3] + math.degrees(math.atan2(b, a)) if s[1] != s[2] else 0, s[4], s[5], to(s[6]))
                         if s[0] == "A" else (s[0], *map(to, s[1:])) for s in segs]] for start, segs in cs]


def scaled(cs, k):
    return cs if k == 1 else mapped(cs, (k, 0, 0, k, 0, 0))


def _solid(*parts):
    return [(sum(parts, []), 1, None)]


def _lit(cs, lit, order):
    """The first LIT of the parts in full, the others faint. order: by what of their box they are sorted."""
    cs = sorted(cs, key=lambda c: order(_box_of([c])))
    return ([(cs[:lit], 1, None)] if lit else []) + [(cs[lit:], FAINT, None)]


def _wifi(p, lit):
    """The dot and three arcs of wifi_1, from below."""
    return _lit(p.icon("wifi_1"), lit, lambda box: -box[3])


def _volume(p, lit):
    """The speaker, and its two waves from the left."""
    cs = p.icon("speaker_2")
    speaker = [c for c in cs if _box_of([c])[0] < 9.5 * p.k]
    return _solid(speaker) + _lit([c for c in cs if c not in speaker], lit, lambda box: box[0])


def _bars(p, lit):
    return _lit(p.icon("cellular_data_1"), lit, lambda box: box[0])


def _network(p, *letters):
    """cellular_3g with other letters: its bars, and what is given."""
    return _solid([c for c in p.icon("cellular_3g") if _box_of([c])[3] > 12 * p.k], *letters)


def _g(p):
    """The G of cellular_3g."""
    return [c for c in p.icon("cellular_3g") if _box_of([c])[3] < 10 * p.k and _box_of([c])[0] > 5.5 * p.k]


def _a(p, x=0, y=0):
    """The small A that Fluent sets beside a sign for "automatic" (flash_auto)."""
    return p.moved([c for c in p.icon("flash_auto") if _box_of([c])[0] > 9.5 * p.k and _box_of([c])[1] > 8.5 * p.k], x, y)


def _wired(p):
    """Windows' sign for a cable: a screen, and a network plug before it."""
    return [(p.icon("desktop"), 1, p.slab(9.5, 9.5, 20, 20, 1)),
            (p.frame(11, 11, 19, 18, 1) + p.line((13.5, 11.5), (13.5, 13.5)) + p.line((16.5, 11.5), (16.5, 13.5)), 1, None)]


def _eyes(p, left, right):
    return p.line(*left) + p.line(*right)


SMILE = (10, 8.6, 5, 125, 235)             # Fluent's own smile, as an arc
FROWN = (10, 17, 4.6, -50, 50)
DRAWN = {
    "=extension": lambda p: _solid(p.icon("document"), p.dot(7.25, 14, .75), p.dot(10, 14, .75), p.dot(12.75, 14, .75)),
    "=menu-dot": lambda p: _solid(p.dot(10, 10, 3)),
    "=i-beam": lambda p: _solid(p.line((10, 3.5), (10, 16.5)), p.line((7.5, 3.5), (12.5, 3.5)), p.line((7.5, 16.5), (12.5, 16.5))),
    "=curve": lambda p: _solid(p.arc(6.25, 10, 3.75, -90, 90), p.arc(13.75, 10, 3.75, 90, 270)),
    "=rectangle": lambda p: _solid(p.frame(2, 4, 18, 16, 0)),
    "=block-arrow": lambda p: _solid(p.line((2.5, 7.5), (10.5, 7.5), (10.5, 3.5), (17.5, 10), (10.5, 16.5), (10.5, 12.5), (2.5, 12.5), closed=True)),
    "=wifi-0": lambda p: _wifi(p, 0),
    "=wifi-1": lambda p: _wifi(p, 1),
    "=wifi-2": lambda p: _wifi(p, 2),
    "=wifi-3": lambda p: _wifi(p, 3),
    "=wifi-none": lambda p: p.crossed(p.icon("wifi_1"), FAINT),
    "=wired": _wired,
    "=wired-dim": lambda p: [(cs, FAINT, cut) for cs, _o, cut in _wired(p)],
    "=airplane-off": lambda p: p.slashed(p.icon("airplane")),
    "=volume-1": lambda p: _volume(p, 0),
    "=volume-2": lambda p: _volume(p, 1),
    "=cellular-0": lambda p: _bars(p, 0),
    "=cellular-1": lambda p: _bars(p, 1),
    "=cellular-2": lambda p: _bars(p, 3),
    "=cellular-3": lambda p: _bars(p, 4),
    "=cellular-2g": lambda p: _network(p, p.arc(3, 3.6, 1.6, -80, 110), p.line((4.5, 4.3), (1.5, 7.5), (4.8, 7.5)), _g(p)),
    "=cellular-e": lambda p: _network(p, p.line((5.5, 2.5), (2.5, 2.5), (2.5, 7.5), (5.5, 7.5)), p.line((2.5, 4.5), (5, 4.5))),
    "=cellular-g": lambda p: _network(p, p.moved(_g(p), -4)),
    "=cellular-h": lambda p: _network(p, p.line((2.5, 2.5), (2.5, 7.5)), p.line((6.5, 2.5), (6.5, 7.5)), p.line((2.5, 4.5), (6.5, 4.5))),
    "=battery-missing": lambda p: _solid(p.icon("battery_0"), p.line((8, 8.5), (11, 11.5)), p.line((11, 8.5), (8, 11.5))),
    "=flash-dim": lambda p: [(p.icon("flash"), FAINT, None)],
    "=brightness-auto": lambda p: [(p.icon("brightness_high"), 1, p.slab(10.6, 10.6, 20, 20)), (_a(p), 1, None)],
    "=night-light": lambda p: [(p.icon("weather_moon"), 1, None), (_star(p, 5.5, 6, 3.5), 1, None)],
    "=circle-a": lambda p: _solid(p.icon("circle"), p.line((7, 13.5), (10, 6), (13, 13.5)), p.line((8, 11.2), (12, 11.2))),
    "=rotation-locked": lambda p: [(p.icon("tablet"), 1, p.slab(10.5, 9.6, 20, 20, 1)), (p.padlock(10), 1, None)],
    "=landscape-inverse": lambda p: _solid(p.moved(p.icon("tablet"), turn=180)),
    "=portrait": lambda p: _solid(p.moved(p.icon("tablet"), turn=-90)),
    "=portrait-inverse": lambda p: _solid(p.moved(p.icon("tablet"), turn=90)),
    "=screens-same": lambda p: _screens(p, 1),
    "=screens-second": lambda p: _screens(p, FAINT),
    "=kite": lambda p: _solid(p.line((9.5, 1.5), (15.5, 7.5), (9.5, 15.5), (3.5, 7.5), closed=True), p.line((3.5, 7.5), (15.5, 7.5)), p.line((9.5, 1.5), (9.5, 15.5)),
                              p.line((9.5, 15.5), (11, 17), (9, 18.4))),
    "=sd-card": lambda p: _solid([c for c in p.icon("sim") if _box_of([c])[1] < 4 * p.k], p.line((8, 4.8), (8, 6.8)), p.line((10, 4.8), (10, 6.8)), p.line((12, 6), (12, 6.8))),
    "=keyboard-light": lambda p: _solid(p.frame(2, 9, 18, 18, 2), *[p.dot(x, 12, .8) for x in (5.5, 8.5, 11.5, 14.5)], p.line((6.5, 15), (13.5, 15)),
                                          p.line((10, 2.5), (10, 5.5)), p.line((4.5, 4.2), (6, 6)), p.line((15.5, 4.2), (14, 6))),
    "=mouse": lambda p: _solid(p.frame(5, 2, 15, 18, 5), p.line((10, 5.5), (10, 8.5))),
    "=touchpad": lambda p: _solid(p.frame(2, 4, 18, 16, 2.5), p.line((2.5, 12.5), (17.5, 12.5)), p.line((10, 12.5), (10, 15.5))),
    "=touchpad-off": lambda p: p.slashed(DRAWN["=touchpad"](p)[0][0]),
    "=switch": lambda p: _solid(p.frame(2, 6, 18, 14, 2), *[p.slab(x, 9, x + 2, 11, .5) for x in (4.5, 7.5, 10.5)], p.dot(15, 10, .8)),
    "=printer-error": lambda p: p.crossed(p.icon("print")),
    "=sim-missing": lambda p: p.crossed(p.icon("sim")),
    "=sim-locked": lambda p: [(p.icon("sim"), 1, p.slab(9.5, 8.6, 20, 20, 1)), (p.padlock(9), 1, None)],
    "=ups": lambda p: _solid(p.frame(4, 2, 16, 18, 2), p.icon("flash*", at=(0, 0, .55))),
    "=printer-3d": lambda p: _solid(p.frame(2, 2, 18, 18, 2), p.line((2.5, 5.5), (17.5, 5.5)), p.line((8, 5.5), (8, 7), (10, 9), (12, 7), (12, 5.5)),
                                    p.slab(7, 11, 13, 14, .4), p.line((5.5, 15), (14.5, 15))),
    "=power-strip": lambda p: _solid(p.frame(1, 6, 19, 14, 2.5), *[p.dot(x, 10, 1.2) for x in (5.5, 10, 14.5)]),
    "=nfc": lambda p: _solid(p.moved(p.icon("wifi_1"), turn=90)),
    "=screensaver": lambda p: _solid(p.icon("desktop"), p.icon("weather_moon*", at=(0, -2, .42))),
    "=handle-end": lambda p: _solid(p.line((6.5, 2.5), (6.5, 14)), p.dot(10, 14, 3.5), p.slab(6, 10.5, 10, 14)),
    "=handle-start": lambda p: _solid(p.line((13.5, 2.5), (13.5, 14)), p.dot(10, 14, 3.5), p.slab(10, 10.5, 14, 14)),
    "=tornado": lambda p: _solid(*[p.line((a, y), (b, y)) for a, b, y in ((3.5, 16.5, 3.5), (5, 15, 6.5), (7, 14, 9.5), (8.5, 12.5, 12.5), (9.5, 11, 15.5))]),
    "=sunrise": lambda p: _sun(p, (7.5, 5), (10, 2.5), (12.5, 5)),
    "=sunset": lambda p: _sun(p, (7.5, 4), (10, 6.5), (12.5, 4)),
    "=dice": lambda p: _solid(p.frame(3, 3, 17, 17, 3), *[p.dot(x, y, 1.1) for x, y in ((6.75, 6.75), (13.25, 6.75), (10, 10), (6.75, 13.25), (13.25, 13.25))]),
    "=container": lambda p: _solid(p.frame(2, 4, 18, 16, 2), *[p.line((x, 7), (x, 13)) for x in (5.5, 8.5, 11.5, 14.5)]),
    "=vm": lambda p: _solid(p.icon("desktop"), p.frame(6, 5, 14, 11, 1)),
    # things Fluent has nothing for, or only something that means another thing
    "=computer": lambda p: _solid(p.frame(2, 4, 12.5, 13, 2), p.line((7.5, 13), (7.5, 15.5)), p.line((5.5, 15.5), (9.5, 15.5)), p.frame(14, 3, 18, 17, 1.2),
                                  p.dot(16, 13.5, .75), p.line((15.75, 5.75), (16.25, 5.75))),
    "=cassette": lambda p: _solid(p.frame(2, 4, 18, 16, 2), p.ring(7, 9, 1.9), p.ring(13, 9, 1.9), p.line((9.2, 7.5), (10.8, 7.5)),
                                  p.line((5.5, 15.5), (6.5, 13.5), (13.5, 13.5), (14.5, 15.5))),
    "=colorimeter": lambda p: _solid(p.ring(10, 8, 6), p.ring(10, 8, 2.5), p.line((10, 14), (10, 15.5), (12, 17.5), (15.5, 17.5))),
    "=console": lambda p: _solid(p.frame(2, 3, 18, 10, 2), p.line((5.5, 6.5), (11.5, 6.5)), p.dot(14.5, 6.5, .8), p.frame(4, 12, 16, 18, 3), p.dot(7.5, 15, .9), p.dot(12.5, 15, .9)),
    "=modem": lambda p: _solid(p.frame(2, 10, 18, 16, 2), *[p.dot(x, 13, .8) for x in (5.5, 8.25, 11)], p.line((14.5, 13), (15.5, 13)), p.line((5.5, 4), (5.5, 10)), p.line((14.5, 4), (14.5, 10))),
    "=smartcard": lambda p: _solid(p.frame(2, 4, 18, 16, 2.5), p.frame(4.5, 7, 10.5, 12, 1), p.line((7.5, 7), (7.5, 12)), p.line((12.5, 12.5), (15, 12.5))),
    "=pen-tablet": lambda p: [(p.frame(2, 4, 18, 16, 2) + p.line((5, 7), (5, 13)), 1, p.line((9.5, 12.5), (18, 4), w=4 * p.w)),
                              (p.moved(p.icon("edit"), 3.3, -1.7, .75), 1, None)],
    "=scanner": lambda p: _solid(p.frame(2, 10, 18, 16, 2), p.line((3.5, 9.8), (16, 3.8)), p.line((5.5, 13), (10.5, 13)), p.dot(14.5, 13, .8)),
    "=player": lambda p: _solid(p.frame(5, 2, 15, 18, 2), p.frame(7, 4, 13, 9, .8), p.ring(10, 13.5, 2.5)),
    "=drives": lambda p: _solid(p.frame(2, 3, 18, 9, 2), p.frame(2, 11, 18, 17, 2), *[p.dot(14.5, y, .8) for y in (6, 14)], *[p.line((5.5, y), (9.5, y)) for y in (6, 14)]),
    "=sound-card": lambda p: _solid(p.line((2.5, 3), (2.5, 17)), p.line((2.5, 4.5), (15.5, 4.5), (17.5, 6.5), (17.5, 13.5), (2.5, 13.5)), p.line((5.5, 13.5), (5.5, 16.5), (13.5, 16.5), (13.5, 13.5)),
                                    p.dot(8.6, 10.6, 1.3), p.line((9.5, 10.5), (9.5, 6.5), (12.2, 7.4))),
    "=webcam": lambda p: _solid(p.ring(10, 8, 6), p.ring(10, 8, 2.5), p.line((10, 14), (10, 17)), p.line((6, 17.5), (14, 17.5))),
    "=projector": lambda p: _solid(p.frame(2, 6, 18, 14, 2), p.ring(12.5, 10, 2.8), p.line((5, 9), (7.5, 9)), p.line((5, 11), (7.5, 11)), p.line((5.5, 14), (5.5, 15.5)), p.line((14.5, 14), (14.5, 15.5))),
    "=printer-warning": lambda p: p.warned(p.icon("print")),
    "=wired-none": lambda p: p.crossed(p.icon("desktop")),
    "=workgroup": lambda p: _solid(p.frame(6, 2, 14, 8, 1.5), p.frame(1, 12, 9, 18, 1.5), p.frame(11, 12, 19, 18, 1.5), p.line((10, 8), (10, 10.5)), p.line((5, 12), (5, 10.5), (15, 10.5), (15, 12))),
    "=two-pages": lambda p: _solid(p.frame(2, 4, 9, 16, 1.8), p.frame(11, 4, 18, 16, 1.8)),
    "=systray": lambda p: _solid(p.frame(2, 3, 18, 17, 2), p.line((2.5, 12.5), (17.5, 12.5)), *[p.dot(x, 14.75, .75) for x in (12, 15)]),
    "=play-in-order": lambda p: _solid(*[p.line((2.5, y), (11.5, y)) for y in (4.5, 9.5, 14.5)], p.line((15.5, 3.5), (15.5, 16)), p.line((13.2, 13.7), (15.5, 16), (17.8, 13.7))),
    "=podcast": lambda p: _solid(p.arc(10, 9, 7.5, -145, 145), p.arc(10, 9, 4.6, -140, 140), p.dot(10, 9, 1.7), p.slab(8.5, 12, 11.5, 18, 1.5)),
    "=antenna": lambda p: _solid(p.dot(10, 7, 1.5), *[p.arc(10, 7, r, a, a + 80) for r in ((6,) if p.n == 16 else (4, 7)) for a in (50, 230)],
                                 p.line((10, 8), (6.8, 17.5)), p.line((10, 8), (13.2, 17.5)), p.line((8, 14), (12, 14))),
    "=hospital": lambda p: _solid(p.frame(4, 2, 16, 18, 2), p.line((10, 4.5), (10, 9.5)), p.line((7.5, 7), (12.5, 7)), p.line((8, 17.5), (8, 13.5), (12, 13.5), (12, 17.5))),
    "=screens-wide": lambda p: _solid(p.frame(1, 5, 9, 12, 1.8), p.frame(11, 5, 19, 12, 1.8), *[p.line((x - 2, 14.5), (x + 2, 14.5)) for x in (5, 15)]),
    "=natural-pencil": lambda p: _solid(p.moved(p.icon("edit"), 1.8, -1.8, .85), *[p.dot(x, y, .75) for x, y in ((3.5, 17), (7.5, 17), (11.5, 17))]),
    "=template": lambda p: _solid(p.icon("document"), p.frame(6.5, 9.5, 13.5, 12, .5), p.frame(6.5, 13, 9.5, 16, .5), p.line((11.5, 13.5), (13, 13.5)), p.line((11.5, 15.5), (13, 15.5))),
    # faces: Fluent's ring and eyes with another mouth
    "=face-smirk": lambda p: p.face(p.arc(10.6, 9.2, 4.2, 110, 190)),
    "=face-smile-big": lambda p: p.face([[(6.2 * p.k, 11 * p.k), [("L", (13.8 * p.k, 11 * p.k)), ("A", 3.8 * p.k, 3.8 * p.k, 0, 0, 1, (6.2 * p.k, 11 * p.k))]]]),
    "=face-angel": lambda p: _solid(p.ring(10, 11.5, 6.5), p.dot(7.8, 10.5, .9), p.dot(12.2, 10.5, .9), p.arc(10, 11, 3.6, 125, 235), p.line((6.5, 2.5), (13.5, 2.5))),
    "=face-cool": lambda p: p.face(p.arc(*SMILE), p.slab(5, 7, 9.4, 10, 1) + p.slab(10.6, 7, 15, 10, 1) + p.line((3, 7.5), (17, 7.5))),
    "=face-crying": lambda p: p.face(p.arc(*FROWN), p.dot(7.5, 8.5, 1) + p.dot(12.5, 8.5, 1) + p.line((14.2, 11), (14.2, 13))),
    "=face-devilish": lambda p: p.face(p.arc(*SMILE), _eyes(p, ((6, 7), (8.4, 8.6)), ((14, 7), (11.6, 8.6)))),
    "=face-embarrassed": lambda p: p.face(p.line((8, 13.5), (12, 13.5)), _eyes(p, ((6.4, 8.5), (8.6, 8.5)), ((11.4, 8.5), (13.6, 8.5))) + p.dot(5.4, 11, .9) + p.dot(14.6, 11, .9)),
    "=face-glasses": lambda p: p.face(p.arc(10, 9.6, 4.4, 130, 230), p.ring(7, 8.5, 2.3) + p.ring(13, 8.5, 2.3) + p.line((9.3, 8.2), (10.7, 8.2))),
    "=face-kiss": lambda p: p.face(p.ring(10, 13, 1.7)),
    "=face-monkey": lambda p: _solid(p.ring(10, 10, 6.8), p.arc(3.4, 10, 1.6, 180, 360), p.arc(16.6, 10, 1.6, 0, 180), p.dot(8, 8.8, .9), p.dot(12, 8.8, .9), p.arc(10, 10, 3.2, 120, 240)),
    "=face-raspberry": lambda p: p.face(p.line((6.5, 12.5), (13.5, 12.5)) + p.slab(9.5, 12.5, 12.5, 15.8, 1.5)),
    "=face-shutmouth": lambda p: p.face(p.line((7, 13.5), (13, 13.5)) + p.line((8.5, 12.5), (8.5, 14.5)) + p.line((11.5, 12.5), (11.5, 14.5))),
    "=face-sick": lambda p: p.face(p.line((6.5, 13.5), (8.2, 12.5), (10, 13.5), (11.8, 12.5), (13.5, 13.5))),
    "=face-tired": lambda p: p.face(p.arc(*FROWN), _eyes(p, ((6, 8.5), (8.6, 8.5)), ((11.4, 8.5), (14, 8.5)))),
    "=face-uncertain": lambda p: p.face(p.line((7.5, 13.8), (12.8, 12.4))),
    "=face-wink": lambda p: p.face(p.arc(*SMILE), p.dot(7.5, 8.5, 1) + p.line((11.4, 8.5), (13.8, 8.5))),
    "=face-worried": lambda p: p.face(p.arc(*FROWN), p.dot(7.5, 9, 1) + p.dot(12.5, 9, 1) + p.line((5.8, 7), (7.8, 5.9)) + p.line((14.2, 7), (12.2, 5.9))),
    "=face-yawn": lambda p: p.face(p.dot(10, 13, 2.4), _eyes(p, ((6, 8.5), (8.6, 8.5)), ((11.4, 8.5), (14, 8.5)))),
}


def _star(p, x, y, r):
    """A sparkle: four points, curved in."""
    x, y, r = x * p.k, y * p.k, r * p.k
    c = r * .12
    return [[(x, y - r), [("Q", (x + c, y - c), (x + r, y)), ("Q", (x + c, y + c), (x, y + r)), ("Q", (x - c, y + c), (x - r, y)), ("Q", (x - c, y - c), (x, y - r))]]]


def _screens(p, behind):
    return [(p.frame(6, 3, 18, 12, 2), behind, p.slab(0, 7, 15, 20, 2)), (p.frame(2, 8, 14, 17, 2), 1, None)]


def _sun(p, *arrow):
    return _solid(p.arc(10, 14.5, 4, -90, 90), p.line((2.5, 14.5), (17.5, 14.5)), p.line((10, 2.5), (10, 6.5)), p.line(*arrow),
                  p.line((3.6, 8.6), (4.6, 9.6)), p.line((16.4, 8.6), (15.4, 9.6)), p.line((6.5, 17.5), (13.5, 17.5)))


# These have a form for 20 px too, beside all of status and categories (kite-icons.py, SYM_20): every
# name KiteOS's own code uses, as a row of any app shows its symbol at that size (kiteui.Row). A test
# says which are missing here.
AT_20 = set("""places/user-identity actions/qr-code actions/view-paged actions/media-playlist-consecutive devices/auth-sim devices/auth-sim-missing devices/auth-sim-locked devices/usb actions/chart-line places/compass
actions/call-start actions/call-stop actions/call-incoming actions/call-outgoing actions/call-missed actions/chat-message-new
actions/contact-new actions/document-import actions/go-top actions/non-starred emblems/emblem-important
devices/input-dialpad actions/go-jump places/folder-remote places/folder-publicshare devices/input-tablet devices/multimedia-player devices/camera-web
actions/kite-paint-marker actions/go-next actions/go-previous actions/pan-up actions/pan-start actions/pan-end actions/pan-down places/folder-download places/user-home actions/list-add
actions/list-remove actions/window-close actions/kite-taskview actions/edit-copy actions/edit-cut actions/edit-paste actions/edit-delete
actions/edit-find-replace actions/edit-select-all actions/edit-undo actions/edit-redo actions/document-new actions/document-save
actions/document-save-as actions/document-send actions/document-edit actions/edit-rename actions/folder-new actions/folder-move actions/folder-copy
actions/document-properties actions/view-grid actions/view-list actions/view-refresh actions/view-more actions/view-sort-ascending
actions/view-sort-descending actions/view-fullscreen actions/view-restore actions/open-menu actions/zoom-in actions/zoom-out actions/zoom-fit-best
actions/zoom-original actions/object-rotate-right actions/object-rotate-left actions/object-flip-horizontal actions/object-flip-vertical
actions/object-select actions/view-reveal actions/view-conceal actions/kite-files-view-xlarge actions/kite-files-view-medium
actions/kite-files-view-details actions/kite-files-view-tiles actions/kite-files-compact actions/kite-preview-sidebar actions/kite-files-preview-pane
actions/kite-files-check-boxes actions/kite-files-extensions actions/kite-files-sort-name actions/kite-files-sort-size actions/kite-files-menu-dot
actions/kite-preview-crop actions/kite-preview-select actions/kite-preview-pen actions/kite-preview-line actions/kite-preview-arrow
actions/kite-preview-rect actions/kite-preview-ellipse actions/kite-preview-note actions/kite-preview-highlight actions/kite-preview-textselect
actions/kite-preview-adjust actions/kite-preview-resize actions/kite-preview-slideshow actions/kite-paint-calligraphy actions/kite-paint-airbrush
actions/kite-paint-natural actions/kite-paint-eraser actions/kite-paint-fill actions/kite-paint-picker actions/kite-paint-text actions/insert-text actions/signature
actions/kite-paint-select-free actions/kite-paint-rectangle actions/kite-paint-outline actions/kite-paint-shape-fill actions/kite-paint-size
places/folder-pictures actions/insert-image actions/media-playback-start actions/media-playback-pause actions/media-playback-stop actions/media-record
actions/media-skip-forward actions/media-skip-backward actions/media-seek-forward actions/media-seek-backward actions/media-view-subtitles
actions/media-eject actions/view-pin actions/system-reboot actions/system-hibernate actions/system-log-out actions/kite-start actions/starred
emblems/emblem-ok actions/insert-link actions/action-unavailable places/folder places/folder-documents mimetypes/text-x-generic places/folder-music
places/folder-videos places/user-trash places/user-trash-full places/start-here devices/drive-harddisk devices/drive-multidisk
devices/drive-removable-media devices/media-optical devices/media-flash devices/phone devices/input-touchpad devices/audio-speakers devices/audio-card
devices/audio-headphones devices/audio-headset devices/camera-photo devices/camera-video devices/fingerprint devices/auth-face devices/input-gaming
apps/office-calendar apps/utilities-terminal apps/accessories-text-editor apps/accessories-calculator apps/utilities-system-monitor
apps/system-software-install mimetypes/package-x-generic mimetypes/application-x-executable actions/format-text-bold actions/format-text-italic
actions/format-text-underline actions/format-text-strikethrough actions/radio actions/appointment-new actions/window-new actions/kite-camera-switch
actions/kite-camera-timer actions/kite-text-size actions/document-export actions/system-shutdown actions/system-suspend actions/system-lock-screen actions/kite-osk-shift actions/kite-osk-shift-lock
actions/kite-osk-backspace actions/kite-osk-enter actions/kite-osk-split actions/kite-osk-join devices/computer actions/non-starred places/user-bookmarks actions/format-text-plaintext actions/document-import""".split())
# ... and these one for 24: the power tiles, the on-screen keyboard's keys, and what a few places show large.
AT_24 = set("""actions/list-add status/avatar-default mimetypes/audio-x-generic status/network-wireless status/network-wired
mimetypes/application-x-executable devices/input-keyboard actions/system-shutdown actions/system-reboot actions/system-suspend actions/system-hibernate
actions/system-lock-screen actions/system-log-out actions/system-switch-user actions/kite-osk-shift actions/kite-osk-shift-lock
actions/kite-osk-backspace actions/kite-osk-enter actions/kite-osk-split actions/kite-osk-join""".split())
# ... and everything that can stand in the tray, which a taller taskbar shows at 24.
TRAY = tuple("""network-w network-offline network-vpn battery- audio-volume- notifications airplane-mode kite-cast kite-screen-share
kite-microphone-in-use kite-camera-in-use microphone-sensitivity- phone pan-up pan-down""".split())
# Left as drawn at 100 % too: moved onto the pixels these lose their shape (looked at one by one).
FREE = set("""=curve =nfc square_hint arrow_undo arrow_redo arrow_clockwise arrow_counterclockwise history wrench mail_unread table_simple
layout_column_two_split_right calendar calendar_week box compass_northwest apps spinner_ios more_vertical more_horizontal
grid_dots router weather_partly_cloudy_day sport_soccer document_pdf""".split())
PARTS = """wifi_1 wifi_lock speaker_2 cellular_data_1 cellular_3g flash_auto desktop document airplane battery_0 flash flash* brightness_high
weather_moon weather_moon* circle tablet sim print edit battery_warning link_dismiss""".split()


# Filled icons the coloured set shows, white on something or as the object itself (sign() in kite-icons.py).
SIGNS = """
book_letter building_shop call code developer_board filmstrip fingerprint games gift hat_graduation headphones mail_read map
megaphone pin puzzle_piece save scan_person search share_android sparkle task_list_square_ltr translate vehicle_bicycle
vehicle_car video weather_squalls wrench_screwdriver
""".split()


def wanted():
    """Every Fluent icon the table and the drawings above use, and the coloured set's signs."""
    return {d for d, _names in table() if not d.startswith("=")} | set(PARTS) | {name + "*" for name in SIGNS}


def load():
    """{icon: {"16" | "20" | "24": path data}}, as fluent-import.py took them from Microsoft's package."""
    global SOURCE, VERSION
    with open(os.path.join(HERE, "fluent", "icons.json"), encoding="utf-8") as fh:
        data = json.load(fh)
    SOURCE, VERSION = data["source"], data["version"]
    return data["icons"]


def native(drawing, n, icons):
    """Microsoft's own path data for this size, or None."""
    return icons.get(drawing, {}).get(str(n))


def layers(drawing, n, icons):
    """What a drawing shows in a box of n, as layers: Microsoft's own at that size, or the nearest."""
    p = Pen(n, icons)
    return DRAWN[drawing](p) if drawing.startswith("=") else [(p.icon(drawing), 1, None)]


def by_hand(drawing, n, icons):
    """For 100 %: layers in place of what fitting would do, or None. The i of info stands on the middle
    line, half on one pixel and half on the next, and goes half a pixel to the right."""
    if (drawing, n) != ("info", 16):
        return None
    cs = contours(native(drawing, n, icons))
    return [([mapped([c], (1, 0, 0, 1, .5, 0))[0] if _box_of([c])[2] - _box_of([c])[0] < 3 else c for c in cs], 1, None)]
