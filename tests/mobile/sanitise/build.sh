#!/bin/bash
# The phone's whole compositor with a memory checker in every part of it: libwayland, wlroots, wf-config, Wayfire with
# KiteOS's patches, and our plug-ins, with AddressSanitizer and UndefinedBehaviorSanitizer. In the image of ./Dockerfile.
#   build.sh TO [WORK]    -> TO/opt/kite-san and TO/usr/bin/wayfire, to be laid over a system (tests/mobile/lay-over.sh)
# (motion.yml's job "sanitiser" has it in the plug-ins only: what Wayfire or wlroots itself reads after it was freed
# goes unseen there, and that is where a session ends.) WITHOUT=1: no checker, for valgrind.
set -euo pipefail
REPO=$(cd "$(dirname "$0")/../../.." && pwd)
TO=$(mkdir -p "$1" && cd "$1" && pwd)
WORK=$(mkdir -p "${2:-/tmp/kite-san}" && cd "${2:-/tmp/kite-san}" && pwd)
P=/opt/kite-san
export CCACHE_DIR=$WORK/ccache PATH=/usr/lib/ccache:$PATH
export PKG_CONFIG_PATH=$P/lib/pkgconfig
export CXXFLAGS="-g -O1 -fno-omit-frame-pointer -fno-optimize-sibling-calls -D_GLIBCXX_ASSERTIONS"
export CFLAGS="-g -O1 -fno-omit-frame-pointer -fno-optimize-sibling-calls"
san=('-Db_sanitize=address,undefined' -Db_lundef=false)
if [ -n "${WITHOUT:-}" ]; then san=(); else CXXFLAGS+=" -D_GLIBCXX_SANITIZE_VECTOR=1 -fno-sanitize=vptr"; CFLAGS+=" -fno-sanitize=vptr"; fi
part() { # NAME SOURCE [meson options]: built, and installed where the next one finds it
	local name=$1 from=$2; shift 2
	echo "==> $name"
	[ -e "$WORK/$name/build.ninja" ] || meson setup "$WORK/$name" "$from" --prefix=$P --libdir=lib --buildtype=plain --wrap-mode=nodownload \
		"${san[@]}" "$@" > "$WORK/$name.log" 2>&1 || { tail -n 40 "$WORK/$name.log"; exit 1; }
	ninja -C "$WORK/$name" ${JOBS:+-j$JOBS} "${targets[@]}" > "$WORK/$name.log" 2>&1 || { grep -E 'error|undefined|FAILED|Killed' -A8 "$WORK/$name.log" | cut -c1-400 | head -n 80; exit 1; }
	[ ${#targets[@]} -gt 0 ] || meson install -C "$WORK/$name" --no-rebuild --quiet > /dev/null
}
targets=()
[ -e "$WORK/src" ] || cp -r /usr/src/compositor "$WORK/src"      # to read beside a finding
src() { find /usr/src/compositor -mindepth 1 -maxdepth 1 -type d -name "$1-[0-9]*"; }
part wayland "$(src wayland)" -Ddocumentation=false -Dtests=false -Ddtd_validation=false
part wlroots "$(src wlroots)" -Dexamples=false -Dwerror=false
part wf-config "$(src wf-config)" -Dtests=disabled
patched=.patched-$(cat "$REPO"/kiteos/src/patches/wayfire/*.patch | sha256sum | cut -c1-16)       # other patches: from the beginning
if [ ! -e "$WORK/wayfire-src/$patched" ]; then
	rm -rf "$WORK/wayfire-src"; cp -r "$(src wayfire)" "$WORK/wayfire-src"
	for f in "$REPO"/kiteos/src/patches/wayfire/*.patch; do patch -s -d "$WORK/wayfire-src" -p1 < "$f"; done
	rm -rf "$WORK/wayfire-src/subprojects"; mkdir "$WORK/wayfire-src/subprojects"      # as debian/rules
	ln -s ../wf-touch ../wf-utils "$WORK/wayfire-src/subprojects/"
	# Of Wayfire's plug-ins those of a phone, and what ours are built against: the others take a gigabyte each to compile
	sed -i "/subdir('\(decor\|animate\|cube\|window-rules\|blur\|tile\|scale\)')/d; s/subdir('grid')/grid_inc = include_directories('grid')/" \
		"$WORK/wayfire-src/plugins/meson.build"
	sed -i "/^plugins = \[/,/^\]/c plugins = ['command', 'idle', 'autostart', 'place', 'preserve-output', 'extra-gestures']" \
		"$WORK/wayfire-src/plugins/single_plugins/meson.build"
	touch "$WORK/wayfire-src/$patched"
fi
part wayfire "$WORK/wayfire-src" -Duse_system_wfconfig=enabled -Duse_system_wlroots=enabled -Dxwayland=enabled -Dtests=disabled
mkdir -p "$WORK/plugins-src"
cp -ru "$REPO/kiteos/src/compositor/." "$WORK/plugins-src/"
for name in $(sed -n 's/^plugins = //p' "$REPO/kiteos/src/compositor/kite-wayfire/phone.ini") kite-film kite-reel; do
	case $name in kite-*) targets+=("lib$name.so") ;; esac
done
# (one at a time: a gigabyte each)
JOBS=1 part plug-ins "$WORK/plugins-src/kite-wayfire" -Dfilm=true
cp "${targets[@]/#/$WORK/plug-ins/}" $P/lib/wayfire/
cp "$WORK"/plugins-src/kite-wayfire/metadata/*.xml $P/share/wayfire/metadata/
[ -n "${WITHOUT:-}" ] || cp -L "$(gcc -print-file-name=libasan.so.8)" "$(gcc -print-file-name=libubsan.so.1)" $P/lib/
# Our libraries for the compositor alone: with LD_LIBRARY_PATH what it starts would get them, too (Meson takes a path in LDFLAGS out)
find $P/bin $P/lib -type f \( -name '*.so*' -o -name wayfire \) ! -name 'lib[au]*san.so*' -exec patchelf --force-rpath --set-rpath $P/lib {} \;
# strndup(text, n) of a text without an end is right, and strict_string_checks takes it for wrong
echo 'interceptor_via_fun:xwm_get_atom_name' > $P/suppressions
mkdir -p "$TO/opt" "$TO/usr/bin"
rm -rf "$TO$P"; cp -a $P "$TO/opt/"; rm -rf "$TO$P/include" "$TO$P"/lib/*.a
cat > "$TO/usr/bin/wayfire" <<W
#!/bin/sh
# KITE_SAN_LOG: where the checker writes; one file for each compositor. Its own signals stay its own: Wayfire's
# record of a crash (patch 33) would else take them.
o="log_path=\${KITE_SAN_LOG:-/tmp/kite-san}:handle_segv=2:handle_abort=2:handle_sigbus=2:handle_sigill=2:handle_sigfpe=2:print_stacktrace=1"
export ASAN_OPTIONS="\$o:detect_leaks=0:detect_odr_violation=0:verify_asan_link_order=0:detect_stack_use_after_return=1:check_initialization_order=1:strict_string_checks=1:suppressions=$P/suppressions:quarantine_size_mb=\${KITE_SAN_KEEP:-96}:malloc_context_size=24"
export UBSAN_OPTIONS="\$o"
export WAYFIRE_PLUGIN_PATH= WAYFIRE_PLUGIN_XML_PATH=
exec \${KITE_SAN_UNDER:-} $P/bin/wayfire "\$@"
W
chmod 755 "$TO/usr/bin/wayfire"
mkdir -p "$TO/usr/lib"; gcc -shared -fPIC -O1 -g -o "$TO/usr/lib/kite-watch.so" "$REPO/tests/mobile/sanitise/watch.c"      # KITE_WATCH
[ -z "${UID_GID:-}" ] || chown -R "$UID_GID" "$TO"
nm -D $P/bin/wayfire $P/lib/libwlroots-0.18.so $P/lib/wayfire/libkite-mobile-motion.so | grep -c '__asan_report' || [ -n "${WITHOUT:-}" ]
du -sh "$TO"
