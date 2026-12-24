# KiteOS icon theme: coverage

Written by `artwork/icons/coverage.py`; do not edit by hand. Every name KiteOS can ask for,
from (a) KiteOS's own packages, (b) installed and ISO `.desktop` files
(`system-icons.txt`), (c) GTK 3's own widgets, (d) the freedesktop Icon Naming
Specification and (e) common file types. *present* = drawn in the theme, *alias* = another
name for a drawn icon, *left to the app* = a third-party brand keeps its own icon.

Before the completeness pass (2026-12-01) the same audit found 192 present, 88 alias,
9 left to the app and 202 MISSING. Now:

| status | names |
|---|---|
| alias | 161 |
| left to the app | 1 |
| present | 456 |

| name | status | wanted by |
|---|---|---|
| `accessories-calculator` | alias | (d) spec apps |
| `accessories-calculator-symbolic` | present | (a) kite-shell |
| `accessories-character-map` | present | (d) spec apps |
| `accessories-dictionary` | present | (d) spec apps |
| `accessories-text-editor` | alias | (d) spec apps |
| `accessories-text-editor-symbolic` | present | (a) kite-shell |
| `address-book-new-symbolic` | alias | (d) spec actions |
| `airplane-mode-symbolic` | present | (a) kite-shell |
| `application-exit-symbolic` | alias | (d) spec actions |
| `application-gzip` | alias | (e) .gz |
| `application-javascript` | alias | (e) .js |
| `application-json` | present | (e) .json |
| `application-msword` | alias | (e) .doc |
| `application-pdf` | present | (e) .pdf |
| `application-vnd.debian.binary-package` | present | (e) .deb |
| `application-vnd.efi.iso` | alias | (e) .iso |
| `application-vnd.ms-excel` | alias | (e) .xls |
| `application-vnd.ms-powerpoint` | alias | (e) .ppt |
| `application-vnd.oasis.opendocument.presentation` | alias | (e) .odp |
| `application-vnd.oasis.opendocument.spreadsheet` | alias | (e) .ods |
| `application-vnd.oasis.opendocument.text` | alias | (e) .odt |
| `application-vnd.openxmlformats-officedocument.presentationml.presentation` | alias | (e) .pptx |
| `application-vnd.openxmlformats-officedocument.spreadsheetml.sheet` | alias | (e) .xlsx |
| `application-vnd.openxmlformats-officedocument.wordprocessingml.document` | alias | (e) .docx |
| `application-vnd.rar` | alias | (e) .rar |
| `application-x-7z-compressed` | alias | (e) .7z |
| `application-x-cd-image` | present | (e) .iso |
| `application-x-desktop` | present | (a) kite-shell, (e) .desktop |
| `application-x-executable` | present | (a) kite-shell, (c) GTK 3, (d) spec mimetypes |
| `application-x-executable-symbolic` | present | (a) kite-shell, (a) kite-storage |
| `application-x-shellscript` | alias | (e) .sh |
| `application-x-tar` | alias | (e) .tar |
| `application-x-xz` | alias | (e) .xz |
| `application-xml` | alias | (e) .xml |
| `application-zip` | alias | (e) .zip |
| `application-zstd` | alias | (e) .zst |
| `applications-accessories` | present | (d) spec categories |
| `applications-development` | present | (d) spec categories |
| `applications-engineering` | present | (d) spec categories |
| `applications-games` | present | (d) spec categories |
| `applications-graphics` | present | (d) spec categories |
| `applications-graphics-symbolic` | alias | (a) kite-shell |
| `applications-internet` | present | (d) spec categories |
| `applications-multimedia` | present | (d) spec categories |
| `applications-office` | present | (d) spec categories |
| `applications-other` | present | (d) spec categories |
| `applications-science` | present | (d) spec categories |
| `applications-system` | present | (d) spec categories |
| `applications-utilities` | present | (d) spec categories |
| `appointment-missed-symbolic` | present | (d) spec status |
| `appointment-new-symbolic` | present | (a) kite-shell, (d) spec actions |
| `appointment-soon-symbolic` | present | (d) spec status |
| `audio-card` | alias | (d) spec devices |
| `audio-card-symbolic` | present | (a) kite-shell, (d) spec devices |
| `audio-flac` | alias | (e) .flac |
| `audio-headphones-symbolic` | present | (a) kite-shell |
| `audio-headset-symbolic` | present | (a) kite-shell |
| `audio-input-microphone` | present | (d) spec devices |
| `audio-input-microphone-symbolic` | alias | (a) kite-shell, (d) spec devices |
| `audio-mpeg` | alias | (e) .mp3 |
| `audio-ogg` | alias | (e) .ogg |
| `audio-speakers-symbolic` | present | (a) kite-shell |
| `audio-volume-high-symbolic` | present | (a) kite-shell, (c) GTK 3, (d) spec status |
| `audio-volume-low-symbolic` | present | (a) kite-shell, (c) GTK 3, (d) spec status |
| `audio-volume-medium-symbolic` | present | (a) kite-shell, (c) GTK 3, (d) spec status |
| `audio-volume-muted-symbolic` | present | (a) kite-shell, (c) GTK 3, (d) spec status |
| `audio-x-generic` | present | (d) spec mimetypes |
| `audio-x-generic-symbolic` | alias | (a) kite-shell |
| `audio-x-vorbis+ogg` | alias | (e) .ogg |
| `audio-x-wav` | alias | (e) .wav |
| `auth-face-symbolic` | present | (a) kite-shell |
| `auth-fingerprint-symbolic` | alias | (a) kite-shell |
| `avatar-default` | present | (a) kite-shell |
| `avatar-default-symbolic` | present | (a) kite-shell |
| `battery` | present | (d) spec devices |
| `battery-caution-symbolic` | present | (d) spec status |
| `battery-full-charging-symbolic` | alias | (a) kite-shell |
| `battery-good-symbolic` | alias | (a) kite-shell |
| `battery-level-0-symbolic` | present | (a) kite-shell |
| `battery-level-10-symbolic` | present | (a) kite-shell |
| `battery-level-100-charged-symbolic` | alias | (a) kite-shell |
| `battery-level-100-symbolic` | present | (a) kite-shell |
| `battery-low-symbolic` | alias | (d) spec status |
| `battery-missing-symbolic` | present | (a) kite-shell |
| `battery-symbolic` | alias | (a) kite-shell, (d) spec devices |
| `blueman` | present | (b) ISO list: blueman |
| `blueman-device` | alias | (b) ISO list: blueman |
| `bluetooth-acquiring-symbolic` | present | (a) kite-shell |
| `bluetooth-active-symbolic` | present | (a) kite-shell |
| `bluetooth-disabled-symbolic` | present | (a) kite-shell |
| `bluetooth-symbolic` | alias | (a) kite-shell |
| `brave-browser` | present | (b) ISO list: brave-browser (brand) |
| `calamares` | alias | (b) ISO list: calamares |
| `call-start-symbolic` | alias | (d) spec actions |
| `call-stop-symbolic` | present | (d) spec actions |
| `camera-disabled-symbolic` | present | (a) kite-shell |
| `camera-photo` | present | (d) spec devices |
| `camera-photo-symbolic` | alias | (a) kite-shell, (d) spec devices |
| `camera-video` | present | (d) spec devices |
| `camera-video-symbolic` | present | (a) kite-shell, (d) spec devices |
| `camera-web` | alias | (d) spec devices |
| `camera-web-symbolic` | present | (a) kite-shell, (d) spec devices |
| `caps-lock-symbolic` | present | (c) GTK 3 |
| `changes-allow-symbolic` | present | (c) GTK 3 |
| `changes-prevent-symbolic` | present | (c) GTK 3 |
| `code` | alias | (b) ISO list: code (brand) |
| `computer` | present | (d) spec devices |
| `computer-symbolic` | present | (a) kite-shell, (d) spec devices |
| `contact-new-symbolic` | present | (d) spec actions |
| `cpu-symbolic` | alias | (a) kite-shell |
| `dialog-error` | present | (c) GTK 3, (d) spec status |
| `dialog-error-symbolic` | alias | (a) kite-shell, (a) kite-storage, (c) GTK 3, (d) spec status |
| `dialog-information` | present | (c) GTK 3, (d) spec status |
| `dialog-information-symbolic` | present | (a) kite-shell, (c) GTK 3, (d) spec status |
| `dialog-password` | present | (a) kite-storage, (c) GTK 3, (d) spec status |
| `dialog-password-symbolic` | present | (a) kite-shell, (c) GTK 3, (d) spec status |
| `dialog-question` | present | (c) GTK 3, (d) spec status |
| `dialog-question-symbolic` | present | (c) GTK 3, (d) spec status |
| `dialog-warning` | present | (c) GTK 3, (d) spec status |
| `dialog-warning-symbolic` | present | (a) kite-shell, (a) kite-storage, (a) kite-system, (c) GTK 3, (d) spec status |
| `display-brightness-symbolic` | present | (a) kite-shell |
| `display-im7.q16` | alias | (b) rig image: display-im7.q16.desktop |
| `document-edit-symbolic` | present | (a) kite-shell |
| `document-new-symbolic` | present | (a) kite-shell, (c) GTK 3, (d) spec actions |
| `document-open-recent-symbolic` | present | (a) kite-shell, (c) GTK 3, (d) spec actions |
| `document-open-symbolic` | present | (a) kite-shell, (c) GTK 3, (d) spec actions |
| `document-page-setup-symbolic` | present | (d) spec actions |
| `document-print-preview-symbolic` | present | (d) spec actions |
| `document-print-symbolic` | alias | (d) spec actions |
| `document-properties-symbolic` | present | (a) kite-shell, (d) spec actions |
| `document-revert-symbolic` | alias | (a) kite-shell, (d) spec actions |
| `document-save-as-symbolic` | present | (a) kite-shell, (d) spec actions |
| `document-save-symbolic` | present | (a) kite-shell, (c) GTK 3, (d) spec actions |
| `document-send-symbolic` | present | (a) kite-shell, (d) spec actions |
| `drive-harddisk` | present | (d) spec devices |
| `drive-harddisk-symbolic` | present | (a) kite-shell, (a) kite-storage, (c) GTK 3, (d) spec devices |
| `drive-optical` | present | (d) spec devices |
| `drive-optical-symbolic` | alias | (d) spec devices |
| `drive-removable-media` | present | (d) spec devices |
| `drive-removable-media-symbolic` | present | (a) kite-shell, (d) spec devices |
| `edit-clear-symbolic` | present | (c) GTK 3, (d) spec actions |
| `edit-copy-symbolic` | present | (a) kite-shell, (c) GTK 3, (d) spec actions |
| `edit-cut-symbolic` | present | (a) kite-shell, (c) GTK 3, (d) spec actions |
| `edit-delete-symbolic` | present | (a) kite-shell, (c) GTK 3, (d) spec actions |
| `edit-find-replace-symbolic` | present | (a) kite-shell, (d) spec actions |
| `edit-find-symbolic` | present | (a) kite-shell, (c) GTK 3, (d) spec actions |
| `edit-paste-symbolic` | present | (a) kite-shell, (c) GTK 3, (d) spec actions |
| `edit-redo-symbolic` | present | (a) kite-shell, (c) GTK 3, (d) spec actions |
| `edit-rename-symbolic` | present | (a) kite-shell |
| `edit-select-all-symbolic` | present | (a) kite-shell, (c) GTK 3, (d) spec actions |
| `edit-undo-symbolic` | present | (a) kite-shell, (c) GTK 3, (d) spec actions |
| `emblem-default` | present | (d) spec emblems |
| `emblem-default-symbolic` | alias | (a) kite-shell, (a) kite-system, (d) spec emblems |
| `emblem-documents` | present | (d) spec emblems |
| `emblem-documents-symbolic` | alias | (d) spec emblems |
| `emblem-downloads` | present | (d) spec emblems |
| `emblem-downloads-symbolic` | alias | (d) spec emblems |
| `emblem-favorite` | present | (d) spec emblems |
| `emblem-favorite-symbolic` | present | (d) spec emblems |
| `emblem-important` | present | (d) spec emblems |
| `emblem-important-symbolic` | present | (d) spec emblems |
| `emblem-mail` | present | (d) spec emblems |
| `emblem-mail-symbolic` | present | (d) spec emblems |
| `emblem-ok-symbolic` | present | (a) kite-shell, (a) kite-storage, (a) kite-system |
| `emblem-photos` | present | (d) spec emblems |
| `emblem-photos-symbolic` | alias | (d) spec emblems |
| `emblem-readonly` | present | (d) spec emblems |
| `emblem-readonly-symbolic` | alias | (d) spec emblems |
| `emblem-shared` | present | (d) spec emblems |
| `emblem-shared-symbolic` | present | (d) spec emblems |
| `emblem-symbolic-link` | present | (d) spec emblems |
| `emblem-symbolic-link-symbolic` | alias | (d) spec emblems |
| `emblem-synchronized` | present | (d) spec emblems |
| `emblem-synchronized-symbolic` | alias | (d) spec emblems |
| `emblem-system` | present | (d) spec emblems |
| `emblem-system-symbolic` | alias | (a) kite-shell, (d) spec emblems |
| `emblem-unreadable` | present | (d) spec emblems |
| `emblem-unreadable-symbolic` | present | (d) spec emblems |
| `emoji-activities-symbolic` | present | (a) kite-shell, (c) GTK 3 |
| `emoji-body-symbolic` | alias | (a) kite-shell, (c) GTK 3 |
| `emoji-flags-symbolic` | present | (a) kite-shell, (c) GTK 3 |
| `emoji-food-symbolic` | present | (a) kite-shell, (c) GTK 3 |
| `emoji-nature-symbolic` | alias | (a) kite-shell, (c) GTK 3 |
| `emoji-objects-symbolic` | present | (a) kite-shell, (c) GTK 3 |
| `emoji-people-symbolic` | present | (a) kite-shell, (c) GTK 3 |
| `emoji-recent-symbolic` | alias | (a) kite-shell, (c) GTK 3 |
| `emoji-symbols-symbolic` | alias | (a) kite-shell, (c) GTK 3 |
| `emoji-travel-symbolic` | alias | (a) kite-shell, (c) GTK 3 |
| `fingerprint-symbolic` | present | (a) kite-shell |
| `folder` | present | (a) kite-shell, (c) GTK 3, (d) spec places |
| `folder-copy-symbolic` | present | (a) kite-shell |
| `folder-documents-symbolic` | present | (a) kite-shell, (c) GTK 3 |
| `folder-download-symbolic` | present | (a) kite-shell, (c) GTK 3 |
| `folder-drag-accept` | alias | (d) spec status |
| `folder-drag-accept-symbolic` | alias | (d) spec status |
| `folder-move-symbolic` | present | (a) kite-shell |
| `folder-music-symbolic` | present | (a) kite-shell, (c) GTK 3 |
| `folder-new-symbolic` | present | (a) kite-shell, (c) GTK 3, (d) spec actions |
| `folder-open` | present | (d) spec status |
| `folder-open-symbolic` | alias | (a) kite-shell, (d) spec status |
| `folder-pictures-symbolic` | present | (a) kite-shell, (c) GTK 3 |
| `folder-remote` | present | (d) spec places |
| `folder-remote-symbolic` | present | (a) kite-shell, (c) GTK 3, (d) spec places |
| `folder-symbolic` | present | (a) kite-shell, (c) GTK 3, (d) spec places |
| `folder-videos-symbolic` | present | (a) kite-shell, (c) GTK 3 |
| `folder-visiting-symbolic` | alias | (d) spec status |
| `font-otf` | alias | (e) .otf |
| `font-ttf` | alias | (e) .ttf |
| `font-x-generic` | present | (d) spec mimetypes |
| `foot` | left to the app | (b) rig image: foot-server.desktop |
| `format-indent-less-symbolic` | present | (d) spec actions |
| `format-indent-more-symbolic` | present | (d) spec actions |
| `format-justify-center-symbolic` | present | (d) spec actions |
| `format-justify-fill-symbolic` | present | (d) spec actions |
| `format-justify-left-symbolic` | present | (d) spec actions |
| `format-justify-right-symbolic` | present | (d) spec actions |
| `format-text-bold-symbolic` | present | (a) kite-shell, (d) spec actions |
| `format-text-direction-ltr-symbolic` | present | (d) spec actions |
| `format-text-direction-rtl-symbolic` | present | (d) spec actions |
| `format-text-italic-symbolic` | present | (a) kite-shell, (d) spec actions |
| `format-text-strikethrough-symbolic` | present | (a) kite-shell, (d) spec actions |
| `format-text-underline-symbolic` | present | (a) kite-shell, (d) spec actions |
| `fwupd` | present | (b) ISO list: fwupd |
| `globe-symbolic` | alias | (a) kite-shell |
| `go-bottom-symbolic` | alias | (d) spec actions |
| `go-down-symbolic` | present | (a) kite-shell, (c) GTK 3, (d) spec actions |
| `go-first-symbolic` | present | (d) spec actions |
| `go-home-symbolic` | alias | (a) kite-storage, (c) GTK 3, (d) spec actions |
| `go-jump-symbolic` | present | (a) kite-shell, (d) spec actions |
| `go-last-symbolic` | present | (d) spec actions |
| `go-next-symbolic` | present | (a) kite-shell, (c) GTK 3, (d) spec actions |
| `go-previous-symbolic` | present | (a) kite-shell, (a) kite-storage, (c) GTK 3, (d) spec actions |
| `go-top-symbolic` | present | (d) spec actions |
| `go-up-symbolic` | present | (a) kite-shell, (c) GTK 3, (d) spec actions |
| `help-about-symbolic` | alias | (a) kite-shell, (d) spec actions |
| `help-browser` | present | (d) spec apps |
| `help-contents-symbolic` | alias | (d) spec actions |
| `help-faq-symbolic` | alias | (a) kite-shell, (d) spec actions |
| `image-gif` | alias | (e) .gif |
| `image-heif` | alias | (e) .heic |
| `image-jpeg` | alias | (e) .jpg |
| `image-loading` | present | (d) spec status |
| `image-loading-symbolic` | present | (d) spec status |
| `image-missing` | present | (a) kite-shell, (c) GTK 3, (d) spec status |
| `image-missing-symbolic` | present | (a) kite-shell, (d) spec status |
| `image-png` | alias | (e) .png |
| `image-svg+xml` | present | (e) .svg |
| `image-webp` | alias | (e) .webp |
| `image-x-generic` | present | (c) GTK 3, (d) spec mimetypes |
| `image-x-generic-symbolic` | alias | (a) kite-shell, (c) GTK 3 |
| `input-gaming` | present | (d) spec devices |
| `input-gaming-symbolic` | present | (a) kite-shell, (d) spec devices |
| `input-keyboard` | present | (d) spec devices |
| `input-keyboard-symbolic` | present | (a) kite-shell, (d) spec devices |
| `input-mouse` | present | (d) spec devices |
| `input-mouse-symbolic` | present | (a) kite-shell, (d) spec devices |
| `input-tablet` | present | (d) spec devices |
| `input-tablet-symbolic` | present | (a) kite-shell, (d) spec devices |
| `input-touchpad-symbolic` | present | (a) kite-shell |
| `insert-image-symbolic` | present | (d) spec actions |
| `insert-link-symbolic` | present | (a) kite-shell, (d) spec actions |
| `insert-object-symbolic` | present | (d) spec actions |
| `insert-text-symbolic` | present | (a) kite-shell, (d) spec actions |
| `install-debian` | alias | (b) ISO list: calamares-settings-debian |
| `kite-apps` | present | (a) kite-storage |
| `kite-brightness-auto-symbolic` | present | (a) kite-shell |
| `kite-calc` | present | (a) kite-shell |
| `kite-camera` | present | (a) kite-shell |
| `kite-camera-in-use-symbolic` | present | (a) kite-shell |
| `kite-camera-switch-symbolic` | present | (a) kite-shell |
| `kite-camera-timer-symbolic` | present | (a) kite-shell |
| `kite-cast-duplicate-symbolic` | present | (a) kite-shell |
| `kite-cast-extend-symbolic` | present | (a) kite-shell |
| `kite-cast-second-symbolic` | present | (a) kite-shell |
| `kite-cast-symbolic` | present | (a) kite-shell |
| `kite-clock` | present | (a) kite-shell |
| `kite-clock-alarm-symbolic` | present | (a) kite-shell |
| `kite-clock-lap-symbolic` | alias | (a) kite-shell |
| `kite-clock-stopwatch-symbolic` | alias | (a) kite-shell |
| `kite-clock-timer-symbolic` | alias | (a) kite-shell |
| `kite-drivers` | present | (a) kite-system |
| `kite-files` | present | (a) kite-shell |
| `kite-files-check-boxes-symbolic` | present | (a) kite-shell |
| `kite-files-compact-symbolic` | present | (a) kite-shell |
| `kite-files-extensions-symbolic` | present | (a) kite-shell |
| `kite-files-menu-dot-symbolic` | present | (a) kite-shell |
| `kite-files-navigation-pane-symbolic` | alias | (a) kite-shell |
| `kite-files-preview-pane-symbolic` | present | (a) kite-shell |
| `kite-files-sort-name-symbolic` | present | (a) kite-shell |
| `kite-files-sort-size-symbolic` | present | (a) kite-shell |
| `kite-files-view-details-symbolic` | present | (a) kite-shell |
| `kite-files-view-medium-symbolic` | present | (a) kite-shell |
| `kite-files-view-tiles-symbolic` | present | (a) kite-shell |
| `kite-files-view-xlarge-symbolic` | present | (a) kite-shell |
| `kite-fonts` | present | (a) kite-shell |
| `kite-layout-auto-symbolic` | present | (a) kite-shell |
| `kite-layout-desktop-symbolic` | alias | (a) kite-shell |
| `kite-layout-tablet-symbolic` | alias | (a) kite-shell |
| `kite-microphone-in-use-symbolic` | present | (a) kite-shell |
| `kite-music` | present | (a) kite-shell |
| `kite-osk-backspace-symbolic` | present | (a) kite-shell |
| `kite-osk-enter-symbolic` | present | (a) kite-shell |
| `kite-osk-join-symbolic` | alias | (a) kite-shell |
| `kite-osk-shift-lock-symbolic` | present | (a) kite-shell |
| `kite-osk-shift-symbolic` | present | (a) kite-shell |
| `kite-osk-split-symbolic` | present | (a) kite-shell |
| `kite-paint` | present | (a) kite-shell |
| `kite-paint-airbrush-symbolic` | present | (a) kite-shell |
| `kite-paint-brush-symbolic` | present | (a) kite-shell |
| `kite-paint-calligraphy-symbolic` | present | (a) kite-shell |
| `kite-paint-colours-symbolic` | present | (a) kite-shell |
| `kite-paint-crop-symbolic` | alias | (a) kite-shell |
| `kite-paint-eraser-symbolic` | present | (a) kite-shell |
| `kite-paint-fill-symbolic` | present | (a) kite-shell |
| `kite-paint-flip-symbolic` | alias | (a) kite-shell |
| `kite-paint-image-symbolic` | alias | (a) kite-shell |
| `kite-paint-magnifier-symbolic` | alias | (a) kite-shell |
| `kite-paint-marker-symbolic` | present | (a) kite-shell |
| `kite-paint-natural-symbolic` | present | (a) kite-shell |
| `kite-paint-outline-symbolic` | present | (a) kite-shell |
| `kite-paint-pencil-symbolic` | alias | (a) kite-shell |
| `kite-paint-picker-symbolic` | present | (a) kite-shell |
| `kite-paint-rectangle-symbolic` | present | (a) kite-shell |
| `kite-paint-resize-symbolic` | alias | (a) kite-shell |
| `kite-paint-rotate-symbolic` | alias | (a) kite-shell |
| `kite-paint-select-free-symbolic` | present | (a) kite-shell |
| `kite-paint-select-symbolic` | alias | (a) kite-shell |
| `kite-paint-shape-fill-symbolic` | present | (a) kite-shell |
| `kite-paint-size-symbolic` | present | (a) kite-shell |
| `kite-paint-text-symbolic` | present | (a) kite-shell |
| `kite-preview` | present | (a) kite-shell |
| `kite-preview-adjust-symbolic` | present | (a) kite-shell |
| `kite-preview-arrow-symbolic` | present | (a) kite-shell |
| `kite-preview-crop-symbolic` | present | (a) kite-shell |
| `kite-preview-ellipse-symbolic` | present | (a) kite-shell |
| `kite-preview-highlight-symbolic` | present | (a) kite-shell |
| `kite-preview-line-symbolic` | present | (a) kite-shell |
| `kite-preview-note-symbolic` | present | (a) kite-shell |
| `kite-preview-page-insert-symbolic` | alias | (a) kite-shell |
| `kite-preview-pen-symbolic` | present | (a) kite-shell |
| `kite-preview-rect-symbolic` | present | (a) kite-shell |
| `kite-preview-resize-symbolic` | present | (a) kite-shell |
| `kite-preview-select-symbolic` | present | (a) kite-shell |
| `kite-preview-sidebar-symbolic` | present | (a) kite-shell |
| `kite-preview-slideshow-symbolic` | present | (a) kite-shell |
| `kite-preview-textselect-symbolic` | present | (a) kite-shell |
| `kite-recorder` | present | (a) kite-shell |
| `kite-screen-share-symbolic` | present | (a) kite-shell |
| `kite-screenshot` | present | (a) kite-shell |
| `kite-shell-settings-symbolic` | alias | (a) kite-shell |
| `kite-start-symbolic` | present | (a) kite-shell |
| `kite-tasks` | present | (a) kite-shell |
| `kite-tasks-symbolic` | alias | (a) kite-shell |
| `kite-taskview-symbolic` | alias | (a) kite-shell |
| `kite-terminal` | present | (a) kite-shell |
| `kite-text` | present | (a) kite-shell |
| `kite-text-size-symbolic` | present | (a) kite-shell |
| `kite-theme-dark-symbolic` | alias | (a) kite-shell |
| `kite-theme-light-symbolic` | alias | (a) kite-shell |
| `kite-theme-mixed-symbolic` | present | (a) kite-shell |
| `kite-video` | present | (a) kite-shell |
| `list-add-symbolic` | present | (a) kite-shell, (c) GTK 3, (d) spec actions |
| `list-remove-symbolic` | present | (a) kite-shell, (c) GTK 3, (d) spec actions |
| `locked-symbolic` | alias | (a) kite-shell |
| `mail-attachment-symbolic` | present | (d) spec status |
| `mail-forward-symbolic` | present | (d) spec actions |
| `mail-mark-important-symbolic` | present | (d) spec actions |
| `mail-mark-junk-symbolic` | present | (d) spec actions |
| `mail-mark-notjunk-symbolic` | alias | (d) spec actions |
| `mail-mark-read-symbolic` | alias | (d) spec actions |
| `mail-mark-unread-symbolic` | alias | (d) spec actions |
| `mail-message-new-symbolic` | present | (d) spec actions |
| `mail-read-symbolic` | present | (d) spec status |
| `mail-replied-symbolic` | alias | (d) spec status |
| `mail-reply-all-symbolic` | present | (d) spec actions |
| `mail-reply-sender-symbolic` | present | (d) spec actions |
| `mail-send-receive-symbolic` | alias | (d) spec actions |
| `mail-send-symbolic` | alias | (d) spec actions |
| `mail-signed-symbolic` | present | (d) spec status |
| `mail-signed-verified-symbolic` | alias | (d) spec status |
| `mail-unread-symbolic` | present | (d) spec status |
| `mark-location-symbolic` | present | (a) kite-shell |
| `media-eject-symbolic` | present | (a) kite-shell, (c) GTK 3, (d) spec actions |
| `media-flash` | present | (d) spec devices |
| `media-flash-symbolic` | present | (a) kite-shell, (d) spec devices |
| `media-floppy` | present | (d) spec devices |
| `media-floppy-symbolic` | alias | (d) spec devices |
| `media-optical` | present | (d) spec devices |
| `media-optical-symbolic` | present | (a) kite-shell, (d) spec devices |
| `media-playback-pause-symbolic` | present | (a) kite-shell, (c) GTK 3, (d) spec actions |
| `media-playback-start-symbolic` | present | (a) kite-shell, (c) GTK 3, (d) spec actions |
| `media-playback-stop-symbolic` | present | (a) kite-shell, (d) spec actions |
| `media-playlist-repeat-song-symbolic` | present | (a) kite-shell |
| `media-playlist-repeat-symbolic` | present | (a) kite-shell, (d) spec status |
| `media-playlist-shuffle-symbolic` | present | (a) kite-shell, (d) spec status |
| `media-record-symbolic` | present | (a) kite-shell, (d) spec actions |
| `media-seek-backward-symbolic` | present | (a) kite-shell, (d) spec actions |
| `media-seek-forward-symbolic` | present | (a) kite-shell, (d) spec actions |
| `media-skip-backward-symbolic` | present | (a) kite-shell, (d) spec actions |
| `media-skip-forward-symbolic` | present | (a) kite-shell, (d) spec actions |
| `media-tape` | present | (d) spec devices |
| `media-tape-symbolic` | present | (d) spec devices |
| `media-view-subtitles-symbolic` | present | (a) kite-shell |
| `microphone-disabled-symbolic` | alias | (a) kite-shell |
| `microphone-sensitivity-high-symbolic` | present | (a) kite-shell |
| `microphone-sensitivity-muted-symbolic` | present | (a) kite-shell |
| `modem` | present | (d) spec devices |
| `modem-symbolic` | present | (d) spec devices |
| `multimedia-player` | present | (d) spec devices |
| `multimedia-player-symbolic` | present | (a) kite-shell, (d) spec devices |
| `multimedia-volume-control` | present | (b) ISO list: pavucontrol, (d) spec apps |
| `network-error-symbolic` | present | (d) spec status |
| `network-idle-symbolic` | alias | (d) spec status |
| `network-offline-symbolic` | present | (a) kite-shell, (d) spec status |
| `network-receive-symbolic` | alias | (d) spec status |
| `network-server` | present | (d) spec places |
| `network-server-symbolic` | present | (d) spec places |
| `network-transmit-receive-symbolic` | present | (a) kite-shell, (d) spec status |
| `network-transmit-symbolic` | alias | (d) spec status |
| `network-vpn-acquiring-symbolic` | alias | (a) kite-shell |
| `network-vpn-symbolic` | present | (a) kite-shell |
| `network-wired` | present | (d) spec devices |
| `network-wired-acquiring-symbolic` | present | (a) kite-shell |
| `network-wired-symbolic` | present | (a) kite-shell, (d) spec devices |
| `network-wireless` | present | (d) spec devices |
| `network-wireless-acquiring-symbolic` | alias | (a) kite-shell |
| `network-wireless-disabled-symbolic` | present | (a) kite-shell |
| `network-wireless-encrypted-symbolic` | present | (a) kite-shell |
| `network-wireless-hotspot-symbolic` | present | (a) kite-shell |
| `network-wireless-offline-symbolic` | present | (a) kite-shell |
| `network-wireless-signal-excellent-symbolic` | present | (a) kite-shell |
| `network-wireless-signal-good-symbolic` | present | (a) kite-shell |
| `network-wireless-signal-none-symbolic` | present | (a) kite-shell |
| `network-wireless-signal-ok-symbolic` | present | (a) kite-shell |
| `network-wireless-signal-weak-symbolic` | present | (a) kite-shell |
| `network-wireless-symbolic` | alias | (a) kite-shell, (d) spec devices |
| `network-workgroup` | present | (d) spec places |
| `network-workgroup-symbolic` | present | (c) GTK 3, (d) spec places |
| `night-light-symbolic` | present | (a) kite-shell |
| `nm-device-wireless` | present | (b) ISO list: network-manager-applet |
| `non-starred-symbolic` | present | (c) GTK 3 |
| `notifications-disabled-symbolic` | present | (a) kite-shell |
| `notifications-symbolic` | present | (a) kite-shell |
| `object-flip-horizontal-symbolic` | present | (a) kite-shell, (d) spec actions |
| `object-flip-vertical-symbolic` | present | (a) kite-shell, (d) spec actions |
| `object-rotate-left-symbolic` | present | (a) kite-shell, (d) spec actions |
| `object-rotate-right-symbolic` | present | (a) kite-shell, (d) spec actions |
| `object-select-symbolic` | present | (a) kite-shell, (c) GTK 3 |
| `office-calendar-symbolic` | present | (a) kite-shell |
| `onlyoffice-desktopeditors` | present | (b) ISO list: onlyoffice (brand) |
| `open-menu-symbolic` | present | (a) kite-shell, (c) GTK 3 |
| `org.gnome.SimpleScan` | present | (b) ISO list: simple-scan (brand) |
| `org.xfce.mousepad` | alias | (b) rig image: org.xfce.mousepad-settings.desktop |
| `org.xfce.terminal` | alias | (b) rig image: xfce4-terminal.desktop |
| `org.xfce.terminal-settings` | alias | (b) rig image: xfce4-terminal-settings.desktop |
| `org.xfce.thunar` | alias | (b) rig image: thunar-bulk-rename.desktop |
| `package-x-generic` | present | (d) spec mimetypes |
| `package-x-generic-symbolic` | present | (a) kite-shell |
| `pan-down-symbolic` | present | (a) kite-shell, (c) GTK 3 |
| `pan-end-symbolic` | present | (a) kite-shell, (c) GTK 3 |
| `pan-start-symbolic` | present | (c) GTK 3 |
| `pan-up-symbolic` | present | (a) kite-shell, (c) GTK 3 |
| `pda` | alias | (d) spec devices |
| `pda-symbolic` | alias | (d) spec devices |
| `phone` | present | (d) spec devices |
| `phone-symbolic` | present | (a) kite-shell, (d) spec devices |
| `power-profile-balanced-symbolic` | present | (a) kite-shell |
| `power-profile-performance-symbolic` | present | (a) kite-shell |
| `power-profile-power-saver-symbolic` | present | (a) kite-shell |
| `preferences-desktop` | alias | (d) spec categories |
| `preferences-desktop-accessibility` | present | (d) spec apps |
| `preferences-desktop-accessibility-symbolic` | present | (a) kite-shell |
| `preferences-desktop-appearance-symbolic` | alias | (a) kite-shell |
| `preferences-desktop-display-symbolic` | alias | (a) kite-shell |
| `preferences-desktop-font` | present | (d) spec apps |
| `preferences-desktop-keyboard` | present | (b) ISO list: keyboard-configuration, (d) spec apps |
| `preferences-desktop-locale` | present | (d) spec apps |
| `preferences-desktop-locale-symbolic` | present | (a) kite-shell |
| `preferences-desktop-multimedia` | present | (d) spec apps |
| `preferences-desktop-peripherals` | present | (d) spec categories |
| `preferences-desktop-personal` | present | (d) spec categories |
| `preferences-desktop-screensaver` | present | (d) spec apps |
| `preferences-desktop-theme` | present | (d) spec apps |
| `preferences-desktop-wallpaper` | present | (d) spec apps |
| `preferences-desktop-wallpaper-symbolic` | present | (a) kite-shell |
| `preferences-other` | present | (d) spec categories |
| `preferences-system` | alias | (a) kite-shell, (d) spec categories |
| `preferences-system-drivers-symbolic` | present | (a) kite-shell |
| `preferences-system-network` | present | (b) rig image: nm-connection-editor.desktop, (d) spec categories |
| `preferences-system-network-symbolic` | present | (a) kite-shell |
| `preferences-system-notifications-symbolic` | alias | (a) kite-shell |
| `preferences-system-symbolic` | alias | (a) kite-shell |
| `preferences-system-time-symbolic` | present | (a) kite-shell |
| `printer` | present | (b) ISO list: system-config-printer, (d) spec devices |
| `printer-error` | alias | (d) spec status |
| `printer-error-symbolic` | present | (d) spec status |
| `printer-printing-symbolic` | alias | (d) spec status |
| `printer-symbolic` | present | (a) kite-shell, (c) GTK 3, (d) spec devices |
| `process-stop-symbolic` | alias | (d) spec actions |
| `process-working-symbolic` | present | (c) GTK 3 |
| `rotation-allowed-symbolic` | present | (a) kite-shell |
| `rotation-locked-symbolic` | present | (a) kite-shell |
| `scanner` | present | (d) spec devices |
| `scanner-symbolic` | present | (d) spec devices |
| `security-high` | present | (a) kite-shell, (d) spec status |
| `security-high-symbolic` | present | (a) kite-shell, (d) spec status |
| `security-low` | present | (d) spec status |
| `security-low-symbolic` | present | (d) spec status |
| `security-medium` | present | (d) spec status |
| `security-medium-symbolic` | present | (d) spec status |
| `smartphone-symbolic` | alias | (a) kite-shell |
| `software-update-available` | present | (d) spec status |
| `software-update-available-symbolic` | present | (a) kite-shell, (a) kite-storage, (d) spec status |
| `software-update-urgent` | present | (d) spec status |
| `software-update-urgent-symbolic` | present | (d) spec status |
| `starred-symbolic` | present | (a) kite-shell, (c) GTK 3 |
| `start-here` | present | (d) spec places |
| `start-here-symbolic` | present | (d) spec places |
| `sync-error-symbolic` | alias | (d) spec status |
| `sync-synchronizing-symbolic` | alias | (d) spec status |
| `system-config-printer` | present | (b) ISO list: system-config-printer |
| `system-file-manager` | alias | (d) spec apps |
| `system-help` | present | (d) spec categories |
| `system-lock-screen-symbolic` | alias | (a) kite-shell, (d) spec actions |
| `system-log-out-symbolic` | present | (a) kite-shell, (d) spec actions |
| `system-reboot-symbolic` | present | (a) kite-shell, (d) spec actions |
| `system-run-symbolic` | present | (d) spec actions |
| `system-search-symbolic` | alias | (a) kite-shell, (c) GTK 3, (d) spec actions |
| `system-shutdown-symbolic` | present | (a) kite-shell, (d) spec actions |
| `system-software-install` | alias | (a) kite-storage, (d) spec apps |
| `system-software-install-symbolic` | present | (a) kite-shell |
| `system-software-update` | present | (d) spec apps |
| `system-software-update-symbolic` | alias | (a) kite-shell |
| `system-suspend-symbolic` | present | (a) kite-shell |
| `system-users-symbolic` | alias | (a) kite-shell |
| `tab-new-symbolic` | alias | (a) kite-shell |
| `task-due-symbolic` | present | (d) spec status |
| `task-past-due-symbolic` | present | (d) spec status |
| `text-css` | present | (e) .css |
| `text-csv` | present | (e) .csv |
| `text-html` | present | (d) spec mimetypes, (e) .html |
| `text-javascript` | present | (e) .js |
| `text-markdown` | present | (e) .md |
| `text-plain` | alias | (e) .txt |
| `text-x-generic` | present | (c) GTK 3, (d) spec mimetypes |
| `text-x-generic-symbolic` | present | (a) kite-shell, (c) GTK 3 |
| `text-x-generic-template` | present | (d) spec mimetypes |
| `text-x-log` | present | (e) .log |
| `text-x-python` | present | (e) .py |
| `text-x-python3` | alias | (e) .py |
| `text-x-script` | present | (d) spec mimetypes |
| `text-xml` | present | (e) .xml |
| `tools-check-spelling-symbolic` | present | (d) spec actions |
| `user-available-symbolic` | present | (d) spec status |
| `user-away-symbolic` | present | (d) spec status |
| `user-bookmarks` | present | (d) spec places |
| `user-bookmarks-symbolic` | present | (d) spec places |
| `user-desktop` | present | (d) spec places |
| `user-desktop-symbolic` | alias | (a) kite-shell, (c) GTK 3, (d) spec places |
| `user-home` | present | (d) spec places |
| `user-home-symbolic` | present | (a) kite-shell, (c) GTK 3, (d) spec places |
| `user-idle-symbolic` | alias | (d) spec status |
| `user-offline-symbolic` | present | (d) spec status |
| `user-trash` | present | (d) spec places |
| `user-trash-full` | present | (d) spec status |
| `user-trash-full-symbolic` | present | (a) kite-shell, (d) spec status |
| `user-trash-symbolic` | alias | (a) kite-shell, (c) GTK 3, (d) spec places |
| `utilities-system-monitor` | alias | (d) spec apps |
| `utilities-system-monitor-symbolic` | present | (a) kite-shell |
| `utilities-terminal` | alias | (d) spec apps |
| `utilities-terminal-symbolic` | present | (a) kite-shell |
| `video-display` | present | (d) spec devices |
| `video-display-symbolic` | present | (a) kite-shell, (d) spec devices |
| `video-mp4` | alias | (e) .mp4 |
| `video-webm` | alias | (e) .webm |
| `video-x-generic` | present | (a) kite-shell, (d) spec mimetypes |
| `video-x-generic-symbolic` | alias | (a) kite-shell |
| `video-x-matroska` | alias | (e) .mkv |
| `view-app-grid-symbolic` | present | (a) kite-shell, (a) kite-storage |
| `view-conceal-symbolic` | present | (a) kite-shell, (c) GTK 3 |
| `view-fullscreen-symbolic` | present | (a) kite-shell, (d) spec actions |
| `view-grid-symbolic` | present | (a) kite-shell, (c) GTK 3 |
| `view-list-symbolic` | present | (a) kite-shell, (a) kite-storage, (c) GTK 3 |
| `view-more-horizontal-symbolic` | present | (a) kite-shell |
| `view-more-symbolic` | present | (a) kite-shell, (a) kite-storage, (c) GTK 3 |
| `view-pin-symbolic` | alias | (a) kite-shell |
| `view-refresh-symbolic` | present | (a) kite-shell, (c) GTK 3, (d) spec actions |
| `view-restore-symbolic` | present | (a) kite-shell, (d) spec actions |
| `view-reveal-symbolic` | present | (a) kite-shell, (c) GTK 3 |
| `view-sort-ascending-symbolic` | present | (a) kite-shell, (d) spec actions |
| `view-sort-descending-symbolic` | present | (a) kite-shell, (d) spec actions |
| `vscode` | present | (b) ISO list: code (brand) |
| `weather-clear-night-symbolic` | alias | (a) kite-shell, (d) spec status |
| `weather-clear-symbolic` | present | (d) spec status |
| `weather-few-clouds-night-symbolic` | present | (d) spec status |
| `weather-few-clouds-symbolic` | present | (d) spec status |
| `weather-fog-symbolic` | present | (d) spec status |
| `weather-overcast-symbolic` | present | (d) spec status |
| `weather-severe-alert-symbolic` | alias | (d) spec status |
| `weather-showers-scattered-symbolic` | present | (d) spec status |
| `weather-showers-symbolic` | present | (d) spec status |
| `weather-snow-symbolic` | present | (d) spec status |
| `weather-storm-symbolic` | present | (d) spec status |
| `window-close-symbolic` | present | (a) kite-shell, (a) kite-system, (c) GTK 3, (d) spec actions |
| `window-maximize-symbolic` | present | (c) GTK 3 |
| `window-minimize-symbolic` | alias | (c) GTK 3 |
| `window-new-symbolic` | present | (a) kite-shell, (d) spec actions |
| `window-restore-symbolic` | present | (c) GTK 3 |
| `x-office-address-book` | present | (d) spec mimetypes |
| `x-office-calendar` | present | (d) spec mimetypes |
| `x-office-document` | present | (d) spec mimetypes |
| `x-office-presentation` | present | (d) spec mimetypes |
| `x-office-spreadsheet` | present | (d) spec mimetypes |
| `yad` | present | (b) ISO list: yad (helper dialogs) |
| `zoom-fit-best-symbolic` | present | (a) kite-shell, (d) spec actions |
| `zoom-in-symbolic` | present | (a) kite-shell, (c) GTK 3, (d) spec actions |
| `zoom-original-symbolic` | present | (a) kite-shell, (c) GTK 3, (d) spec actions |
| `zoom-out-symbolic` | present | (a) kite-shell, (c) GTK 3, (d) spec actions |
