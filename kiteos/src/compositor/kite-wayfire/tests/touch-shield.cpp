// Checks kite-touch-shield.hpp, the rules behind kite-touch (a finger leaves
// no hover behind). Exit status 0 when every case holds; each failure is
// printed.
#include <cstdio>

#include "kite-touch-shield.hpp"

namespace
{
using shield_t = kite::touch_shield_t;
using point_t  = shield_t::point_t;
int failures   = 0;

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
    const point_t cursor{400.5, 300.25};
    const point_t elsewhere{120, 700};

    // Nothing touched: the shield is down and never takes the pointer.
    {
        shield_t s;
        expect(!s.is_raised(), "down at the start");
        expect(!s.hits(cursor, cursor), "takes nothing at the start");
        expect(!s.pointer_input(), "a mouse moving at the start changes nothing");
        expect(!s.down_done(), "no finger, nothing to do after a down");
        expect(!s.up_done(), "no finger, nothing to do after a lift");
    }

    // A tap: up once Wayfire has handled the finger, and it stays up.
    {
        shield_t s;
        s.finger_down(0);
        expect(!s.hits(cursor, cursor), "stands aside while the touch-down is dispatched");
        expect(s.down_done(), "goes up after the touch-down");
        expect(s.is_raised(), "up after the touch-down");
        expect(s.hits(cursor, cursor), "takes the pointer exactly at the cursor");
        expect(!s.hits(elsewhere, cursor), "takes nothing anywhere else (touches, other queries)");
        expect(!s.hits({cursor.x + 0.5, cursor.y}, cursor), "not even half a pixel away");
        s.finger_up(0);
        expect(s.up_done(), "the last finger up: look again");
        expect(s.is_raised(), "still up after the tap");
        expect(!s.touching(), "no finger left");
    }

    // A second touch while it is up: it stands aside during that dispatch
    // (the finger may be exactly where kite-decor put the cursor).
    {
        shield_t s;
        s.finger_down(0);
        s.down_done();
        s.finger_up(0);
        s.up_done();
        s.finger_down(0);
        expect(!s.hits(cursor, cursor), "aside during the next touch-down");
        expect(s.down_done(), "and back after it");
        expect(s.hits(cursor, cursor), "takes the pointer again");
    }

    // Where the finger is known, the shield stands aside only there while the
    // touch-down is dispatched (kite-decor has put the cursor under finger 0).
    {
        shield_t s;
        s.finger_down(0, cursor);
        s.down_done();
        s.finger_up(0);
        s.up_done();
        s.finger_down(0, cursor);
        expect(!s.hits(cursor, cursor), "aside at the dispatched finger");
        const point_t near{cursor.x + 0.75, cursor.y - 0.5};
        expect(!s.hits(near, near), "aside within a pixel of the dispatched finger");
        expect(s.down_done(), "back after the touch-down");
        expect(s.hits(cursor, cursor), "takes the pointer at the finger again after it");
    }

    // A second finger: the cursor stays where the mouse was left, and a scene
    // change while that finger is dispatched gives nothing there a hover.
    {
        shield_t s;
        s.finger_down(0, elsewhere);
        s.down_done();
        s.finger_down(1, elsewhere);
        expect(s.hits(cursor, cursor), "keeps the pointer away from the dispatched finger");
        expect(!s.hits(elsewhere, cursor), "never takes the finger's own lookup");
        expect(!s.hits(elsewhere, elsewhere), "aside even with the cursor under the finger");
        expect(s.down_done(), "the second finger handled");
        expect(s.hits(cursor, cursor), "and still up");
    }

    // The mouse (or touchpad, or pen) comes back: down at once, and stays down.
    {
        shield_t s;
        s.finger_down(0);
        s.down_done();
        s.finger_up(0);
        s.up_done();
        expect(s.pointer_input(), "the first pointer event takes it down");
        expect(!s.is_raised(), "down for the mouse");
        expect(!s.hits(cursor, cursor), "the mouse's surface gets the pointer");
        expect(!s.pointer_input(), "later pointer events change nothing");
        expect(!s.up_done(), "a stray up-done does not raise it");
        expect(!s.is_raised(), "still down");
    }

    // A long press: kite-touchpad's right click is pointer input while the
    // finger is down. It comes down for the click and goes up at the lift.
    {
        shield_t s;
        s.finger_down(0);
        s.down_done();
        expect(s.pointer_input(), "the right click takes it down");
        expect(!s.hits(cursor, cursor), "the click reaches the app under the finger");
        expect(s.touching(), "the finger is still down");
        s.finger_up(0);
        expect(s.up_done(), "the lift raises it again");
        expect(s.hits(cursor, cursor), "up again after the long press");
    }

    // Two fingers: only the last lift counts.
    {
        shield_t s;
        s.finger_down(0);
        s.down_done();
        s.finger_down(1);
        s.down_done();
        s.pointer_input();
        s.finger_up(0);
        expect(!s.up_done(), "one finger still down: not yet");
        expect(!s.is_raised(), "stays down while a finger is down after a click");
        s.finger_up(1);
        expect(s.up_done(), "the last finger up");
        expect(s.is_raised(), "up after the last finger");
    }

    // A lift it never saw go down (plug-in loaded mid-touch, an IGNOREd down).
    {
        shield_t s;
        s.finger_up(3);
        expect(!s.up_done(), "an unknown finger's lift does nothing");
        expect(!s.is_raised(), "still down");
    }

    // reset (the plug-in unloading).
    {
        shield_t s;
        s.finger_down(0);
        s.down_done();
        s.reset();
        expect(!s.is_raised() && !s.touching() && !s.hits(cursor, cursor), "reset clears everything");
    }

    if (failures == 0)
    {
        std::printf("touch-shield: all cases hold\n");
    }

    return failures ? 1 : 0;
}
