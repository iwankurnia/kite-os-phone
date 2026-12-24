// kite-touch-map.hpp: which screen a touch screen or a pen belongs to.
#include "kite-touch-map.hpp"

#include <cstdio>

using namespace kite::touch;
static int failed = 0;

static void check(const char *what, const std::string& got, const std::string& want)
{
    if (got != want)
    {
        failed++;
        std::printf("FAILED %s: \"%s\", not \"%s\"\n", what, got.c_str(), want.c_str());
    }
}

int main()
{
    const map_screen_t laptop{"eDP-1", true, "", 302, 189}, monitor{"HDMI-A-1", true, "", 598, 336},
        second{"DP-1", true, "", 344, 194};
    auto off  = [] (map_screen_t s) { s.lit = false; return s; };
    auto copy = [] (map_screen_t s, const char *of) { s.lit = false; s.copy_of = of; return s; };

    const map_screen_t cast{"HEADLESS-1", true, "", 0, 0};

    map_device_t i2c;
    i2c.direct = true;
    map_device_t usb = i2c;
    usb.bus = map_device_t::PLUGGED;
    map_device_t fixed = usb, pulled = usb;
    fixed.port  = map_device_t::FIXED;
    pulled.port = map_device_t::REMOVABLE;
    auto sized = [] (map_device_t d, double w, double h) { d.w_mm = w; d.h_mm = h; return d; };
    auto pen   = [] (map_device_t d) { d.pen = true; return d; };

    // the computer's own; firmware may call its port "removable"
    for (auto& d : {i2c, fixed, sized(usb, 300, 188), sized(usb, 188, 300), usb, sized(pulled, 300, 188),
                    pen(i2c), pen(sized(usb, 300, 188))})
    {
        check("own, alone", screen_for(d, {laptop}), "eDP-1");
        check("own, beside a monitor", screen_for(d, {monitor, laptop}), "eDP-1");
        check("own, the monitor a copy", screen_for(d, {copy(monitor, "eDP-1"), laptop}), "eDP-1");
        check("own, a copy itself", screen_for(d, {monitor, copy(laptop, "HDMI-A-1")}), "HDMI-A-1");
        check("own, off", screen_for(d, {monitor, off(laptop)}), "");
        check("own, monitor off", screen_for(d, {off(monitor), laptop}), "eDP-1");
        check("own, beside a cast", screen_for(d, {cast, laptop}), "eDP-1");
    }

    check("own, alone, whatever port and size say", screen_for(sized(pulled, 250, 140), {laptop}), "eDP-1");
    map_screen_t untold = laptop;
    untold.w_mm = untold.h_mm = 0;
    check("own, its panel says no size", screen_for(sized(usb, 300, 188), {untold, monitor}), "eDP-1");

    // a touch monitor on USB
    check("touch monitor by its port", screen_for(pulled, {laptop, monitor}), "HDMI-A-1");
    check("touch monitor by its size", screen_for(sized(usb, 600, 338), {laptop, monitor}), "HDMI-A-1");
    check("of two monitors the one that fits", screen_for(sized(pulled, 345, 195), {laptop, monitor, second}), "DP-1");
    check("of two and neither fits", screen_for(sized(pulled, 200, 100), {laptop, monitor, second}), "");
    check("a touch monitor that is off", screen_for(pulled, {laptop, off(monitor)}), "");
    check("a cast beside it", screen_for(pulled, {laptop, monitor, cast}), "HDMI-A-1");
    check("a computer without a screen of its own", screen_for(sized(usb, 600, 338), {monitor, second}), "HDMI-A-1");
    check("and one that says nothing", screen_for(usb, {monitor, second}), "");
    const map_screen_t small{"eDP-1", true, "", 294, 165}, portable{"DP-2", true, "", 309, 174};
    check("14 inches beside 13", screen_for(sized(usb, 309, 174), {small, portable}), "DP-2");
    check("13 inches beside 14", screen_for(sized(usb, 294, 165), {small, portable}), "eDP-1");
    map_screen_t twin = small;
    twin.name = "DP-2";
    check("two alike: a fixed or unknown port", screen_for(sized(usb, 294, 165), {small, twin}), "eDP-1");
    check("two alike: one that can be pulled", screen_for(sized(pulled, 294, 165), {small, twin}), "DP-2");
    check("the same, the other way round", screen_for(sized(pulled, 294, 165), {twin, small}), "DP-2");

    // a tablet without a screen, also one that claims to have one
    map_device_t tablet = pen(usb);
    check("claims a screen, by an unknown port", screen_for(sized(tablet, 254, 159), {laptop, monitor}), "");
    check("claims a screen and says no size", screen_for(tablet, {laptop, monitor}), "");
    check("claims a screen, pulled", screen_for(sized(pen(pulled), 254, 159), {laptop, monitor}), "");
    check("a pen display", screen_for(sized(pen(pulled), 344, 194), {laptop, monitor, second}), "DP-1");
    map_device_t made_up = pen(i2c);
    made_up.bus = map_device_t::MADE_UP;
    check("a program's tablet", screen_for(made_up, {laptop, monitor}), "");
    tablet.direct = false;
    check("a drawing tablet", screen_for(tablet, {laptop, monitor}), "");

    // what the owner wrote
    tablet.wanted = "HDMI-A-1";
    check("a drawing tablet with a setting", screen_for(tablet, {laptop, monitor}), "HDMI-A-1");
    map_device_t chosen = i2c;
    chosen.wanted = "HDMI-A-1";
    check("a setting counts", screen_for(chosen, {laptop, monitor}), "HDMI-A-1");
    check("its screen is off", screen_for(chosen, {laptop, off(monitor)}), "");
    check("its screen is away", screen_for(chosen, {laptop}), "");

    check("the test session's name", screen_for(i2c, {{"HEADLESS-1", true, "", 0, 0}, {"HEADLESS-2", true, "", 0, 0}},
        "HEADLESS-1"), "HEADLESS-1");
    check("two of them", screen_for(i2c, {{"HEADLESS-2", true, "", 0, 0}, {"HEADLESS-3", true, "", 0, 0}},
        "HEADLESS-1,HEADLESS-3"), "HEADLESS-3");
    std::printf("%s\n", failed ? "touch-map: FAILED" : "touch-map: ok");
    return failed ? 1 : 0;
}
