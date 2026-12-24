// For the rig: Wayfire's preserve-output plug-in takes headless screens for real monitors (all but Wayfire's own
// NOOP-1), so what happens to a real monitor's windows when it is unplugged can be seen without one.
//   gcc -shared -fPIC -o /tmp/real-screens.so real-screens.c -I/usr/include/wlroots-0.18 -I/usr/include/pixman-1 \
//       -I/usr/include/libdrm -ldl
//   LD_PRELOAD=/tmp/real-screens.so wayfire -c ...     (after AddressSanitizer's libraries, if any)
#define _GNU_SOURCE
#include <dlfcn.h>
#include <string.h>
#include <stdbool.h>
#include <wayland-server-core.h>
#define WLR_USE_UNSTABLE
#include <wlr/types/wlr_output.h>
bool wlr_output_is_headless(struct wlr_output *o)
{
    static bool (*real)(struct wlr_output*);
    Dl_info i;
    if (!real) real = dlsym(RTLD_NEXT, "wlr_output_is_headless");
    if (dladdr(__builtin_return_address(0), &i) && i.dli_fname && strstr(i.dli_fname, "preserve-output"))
        return strcmp(o->name, "NOOP-1") == 0;
    return real(o);
}
