// Checks kite-popup-box.hpp, the box kite-place keeps a window's menus in.
// Exit status 0 when every case holds; each failure is printed.
#include <cstdio>

#include "kite-popup-box.hpp"

namespace
{
int failures = 0;

void expect(bool ok, const char *what)
{
    if (!ok)
    {
        std::fprintf(stderr, "FAIL: %s\n", what);
        failures++;
    }
}
}

int main()
{
    using kite::popup_rect_t;
    const popup_rect_t screen{0, 0, 1536, 864};
    const popup_rect_t above_bar{0, 0, 1536, 824};      // a 40 px taskbar at the bottom
    popup_rect_t box{};

    expect(kite::popup_box(above_bar, screen, 0, 0, false, &box), "a taskbar zone: a box");
    expect(kite::same_rect(box, {0, 0, 1536, 824}), "a window at the corner: the work area as it is");

    // A window whose surface (shadow included) starts at 200,100: the box is
    // the work area as that surface sees it.
    expect(kite::popup_box(above_bar, screen, 200, 100, false, &box), "a moved window: a box");
    expect(kite::same_rect(box, {-200, -100, 1536, 824}), "shifted by the surface's position");

    // A taskbar at the top, a window on the second desktop to the right.
    const popup_rect_t below_bar{0, 48, 1536, 816};
    expect(kite::popup_box(below_bar, screen, 1536 + 40, 60, false, &box), "top bar: a box");
    expect(kite::same_rect(box, {-1576, -12, 1536, 816}), "top bar: the zone stays out");

    expect(!kite::popup_box(above_bar, screen, 0, 0, true, &box), "full screen: left to Wayfire");
    expect(!kite::popup_box(screen, screen, 0, 0, false, &box), "no taskbar zone: nothing to change");
    expect(!kite::popup_box({0, 0, 0, 0}, screen, 0, 0, false, &box), "no work area: nothing to change");

    if (failures == 0)
    {
        std::printf("popup-box: all cases hold\n");
    }

    return failures == 0 ? 0 : 1;
}
