// Checks kite-edge-swipe.hpp, the rules behind kite-edge (touch screen edge
// swipes). Exit status 0 when every case holds; each failure is printed.
#include <cstdio>
#include <string>

#include "kite-edge-swipe.hpp"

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

// The HP Chromebook 11 G8 EE: 1366 x 768 on a 256 x 144 mm panel.
kite::edge_swipe_t chromebook()
{
    kite::edge_swipe_t s;
    s.set_area(0, 0, 1366, 768, kite::px_per_mm(1366, 256));
    return s;
}
}

int main()
{
    using kite::edge_t;
    using R = kite::edge_swipe_t;

    // Pixels per millimetre, and the fallback for screens that do not say.
    {
        expect(kite::px_per_mm(1366, 256) > 5.3 && kite::px_per_mm(1366, 256) < 5.4, "Chromebook: 5.3 px/mm");
        expect(kite::px_per_mm(1920, 0) == 4.0, "no physical size: the fallback");
        expect(kite::px_per_mm(1920, 16) == 4.0, "an absurd size (16 mm): the fallback");
        expect(kite::px_per_mm(0, 300) == 4.0, "no width: the fallback");
    }

    // The strip: 3 mm, kept between 10 and 40 px.
    {
        auto s = chromebook();
        expect(s.strip_px() > 15 && s.strip_px() < 17, "Chromebook strip: 16 px");
        expect(s.travel_px() > 52 && s.travel_px() < 54, "Chromebook travel: 53 px");
        kite::edge_swipe_t big;
        big.set_area(0, 0, 3840, 2160, kite::px_per_mm(3840, 300)); // 12.8 px/mm
        expect(big.strip_px() > 38.3 && big.strip_px() < 38.5, "a dense screen: 3 mm is 38.4 px");
        kite::edge_swipe_t coarse;
        coarse.set_area(0, 0, 1024, 768, 2.0);
        expect(coarse.strip_px() == 10.0, "a coarse screen: never under 10 px");
    }

    // Swipe up from the bottom edge: watched, then recognised after 10 mm.
    {
        auto s = chromebook();
        expect(s.down(0, 1000, 600, 765), "a finger in the bottom strip is watched");
        expect(s.motion(0, 1020, 602, 740) == R::WATCHING, "25 px up: not yet");
        expect(s.motion(0, 1040, 605, 710) == R::RECOGNISED, "55 px up: recognised");
        expect(s.edge() == edge_t::BOTTOM, "the bottom edge");
        expect(s.owns(0), "the touch is the swipe's now");
        expect(s.motion(0, 1060, 606, 650) == R::SWIPING, "it moves on");
        expect(s.distance() > 114 && s.distance() < 116, "115 px from where it went down");
        expect(s.speed_px_ms() > 0, "moving inwards");
        expect(s.up(0), "the lift ends the swipe");
        expect(!s.owns(0), "and the touch is nobody's any more");
    }

    // Swipe left from the right edge, and right from the left edge.
    {
        auto s = chromebook();
        expect(s.down(3, 0, 1360, 300), "right strip");
        expect(s.motion(3, 50, 1290, 310) == R::RECOGNISED, "70 px left, 10 down: recognised");
        expect(s.edge() == edge_t::RIGHT, "the right edge");
        s.up(3);
        expect(s.down(1, 0, 4, 300), "left strip");
        expect(s.motion(1, 80, 70, 290) == R::RECOGNISED, "66 px right: recognised");
        expect(s.edge() == edge_t::LEFT, "the left edge");
        s.up(1);
    }

    // Back from the left edge: armed past 12 mm, decided on the lift only.
    {
        auto s = chromebook();
        expect(s.commit_px() > 63.5 && s.commit_px() < 64.5, "Chromebook commit line: 64 px (12 mm)");
        expect(s.commit_px() > s.travel_px(), "the commit line lies beyond recognition");

        // Out past the line and lifted there: Back.
        expect(s.down(0, 0, 4, 300), "left strip");
        expect(s.motion(0, 40, 60, 302) == R::RECOGNISED, "56 px right: recognised");
        expect(s.active() && !s.armed(), "recognised, not armed yet (56 < 64 px)");
        expect(!s.commits(), "nothing commits while the finger is down");
        expect(s.x() == 60 && s.y() == 302, "where the finger is");
        expect(s.motion(0, 60, 90, 340) == R::SWIPING, "on to 86 px");
        expect(s.armed(), "past the line: armed");
        expect(!s.commits(), "armed, but nothing until the lift");
        expect(s.y() == 340, "the finger's height follows");
        expect(s.up(0), "the lift ends it");
        expect(s.commits(), "lifted past the line: Back");
        expect(!s.active(), "and it is over");

        // Past the line, then back towards the edge and lifted: nothing.
        expect(s.down(0, 1000, 4, 300), "left strip again");
        s.motion(0, 1040, 100, 300);
        expect(s.armed(), "96 px: armed");
        expect(s.motion(0, 1080, 40, 300) == R::SWIPING, "back to 36 px");
        expect(!s.armed(), "below the line: not armed");
        expect(s.motion(0, 1100, 2, 300) == R::SWIPING, "right back at the edge");
        expect(s.owns(0), "still the swipe's touch: the app never gets it back");
        expect(s.up(0), "the lift ends the swipe");
        expect(!s.commits(), "lifted below the line: no Back");

        // Recognised but never past the line: nothing.
        s.down(0, 2000, 4, 300);
        s.motion(0, 2040, 62, 300);
        expect(s.up(0) && !s.commits(), "58 px and lifted: no Back");

        // Exactly on the line counts.
        s.down(0, 3000, 0, 300);
        s.motion(0, 3040, s.commit_px(), 300);
        expect(s.up(0) && s.commits(), "lifted on the line: Back");

        // Past the line, then a second finger: cancelled, no Back.
        s.down(0, 4000, 4, 300);
        s.motion(0, 4040, 120, 300);
        expect(s.armed(), "armed");
        s.down(1, 4050, 600, 300);
        expect(s.cancelled() && !s.armed() && !s.active(), "a second finger disarms and cancels it");
        s.motion(0, 4060, 140, 300);
        expect(!s.armed(), "and it stays disarmed");
        s.up(1);
        expect(!s.up(0), "the lift is no swipe");
        expect(!s.commits(), "no Back");

        // A finger that is never recognised commits nothing.
        s.down(0, 5000, 4, 300);
        s.motion(0, 5040, 30, 300);
        expect(!s.up(0) && !s.commits(), "a short move: nothing");
        s.down(0, 6000, 4, 300);
        expect(s.motion(0, 6900, 200, 300) == R::IDLE && !s.armed(), "too slow: nothing armed");
        expect(!s.up(0) && !s.commits(), "and nothing on the lift");

        // The commit line follows the screen's density.
        kite::edge_swipe_t dense;
        dense.set_area(0, 0, 2880, 1800, kite::px_per_mm(2880, 302)); // 9.5 px/mm
        expect(dense.commit_px() > 114 && dense.commit_px() < 115, "a dense screen: 12 mm is 114 px");
    }

    // Taps and short moves near an edge stay the app's.
    {
        auto s = chromebook();
        expect(s.down(0, 0, 1362, 400), "watched");
        expect(s.motion(0, 40, 1355, 402) == R::WATCHING, "a short move");
        expect(!s.up(0), "a tap is no swipe");
        expect(s.edge() == edge_t::NONE, "no edge");
        expect(!s.down(0, 0, 683, 400), "the middle of the screen is not watched");
        expect(s.motion(0, 20, 600, 400) == R::IDLE, "and nothing comes of it");
        s.up(0);
        expect(!s.down(0, 0, 683, 2), "the top edge is not watched (title bars)");
        s.up(0);
        expect(!s.down(0, 0, 40, 400), "40 px in is outside the strip");
        s.up(0);
    }

    // Along the edge (a scroll bar) or at an angle: never recognised.
    {
        auto s = chromebook();
        s.down(0, 0, 1360, 200);
        expect(s.motion(0, 40, 1358, 300) == R::IDLE, "100 px down the right edge: not a swipe");
        expect(s.motion(0, 80, 1250, 300) == R::IDLE, "and it stays not one");
        s.up(0);
        s.down(0, 0, 1360, 200);
        expect(s.motion(0, 40, 1300, 250) == R::WATCHING, "60 left, 50 down: too steep");
        s.up(0);
        s.down(0, 0, 600, 766);
        expect(s.motion(0, 40, 660, 700) != R::RECOGNISED, "66 up and 60 sideways: too steep");
        s.up(0);
    }

    // Too slow: a press and a drag, not a swipe.
    {
        auto s = chromebook();
        s.down(0, 0, 3, 300);
        expect(s.motion(0, 900, 80, 300) == R::IDLE, "after 900 ms: not a swipe");
        s.up(0);
    }

    // A second finger stops the watch, and cancels a recognised swipe.
    {
        auto s = chromebook();
        s.down(0, 0, 3, 300);
        expect(!s.down(1, 10, 500, 300), "a second finger is not watched");
        expect(s.motion(0, 50, 80, 300) == R::IDLE, "the first is no swipe any more");
        s.up(1);
        s.up(0);
        expect(s.down(0, 100, 3, 300), "the next touch is watched again");
        expect(s.motion(0, 150, 80, 300) == R::RECOGNISED, "recognised");
        s.down(1, 160, 500, 300);
        expect(s.cancelled(), "a second finger cancels it");
        expect(s.owns(0), "the first finger stays away from the app");
        s.up(1);
        expect(!s.up(0), "its lift does not count as a swipe");
        expect(s.down(0, 400, 3, 300), "and the next touch starts afresh");
        expect(!s.cancelled(), "nothing cancelled now");
    }

    // A corner: the direction decides.
    {
        auto s = chromebook();
        s.down(0, 0, 4, 764);
        expect(s.motion(0, 50, 6, 700) == R::RECOGNISED, "up from the bottom-left corner");
        expect(s.edge() == edge_t::BOTTOM, "is the bottom edge");
        s.up(0);
        s.down(0, 0, 4, 764);
        expect(s.motion(0, 50, 70, 762) == R::RECOGNISED, "right from the same corner");
        expect(s.edge() == edge_t::LEFT, "is the left edge");
        s.up(0);
    }

    // Swipe down from the top edge (owner, 2026-12-13): only when kite-edge
    // allows it for the touch (wanted, and a full-screen window in front).
    {
        auto s = chromebook();
        expect(s.in_top_strip(683, 3), "the top strip");
        expect(!s.in_top_strip(683, 40), "40 px down is outside it");
        expect(!s.in_top_strip(683, -1), "above the output is not in it");
        expect(s.down(0, 1000, 683, 3, true), "allowed: a finger in the top strip is watched");
        expect(s.may_be(edge_t::TOP), "it may be a top-edge swipe");
        expect(s.motion(0, 1020, 685, 28) == R::WATCHING, "25 px down: not yet");
        expect(s.motion(0, 1040, 688, 60) == R::RECOGNISED, "57 px down: recognised");
        expect(s.edge() == edge_t::TOP, "the top edge");
        expect(std::string(kite::edge_name(s.edge())) == "top", "named \"top\"");
        expect(s.owns(0), "the touch is the swipe's now");
        expect(s.motion(0, 1060, 690, 120) == R::SWIPING, "it moves on");
        expect(s.distance() > 116 && s.distance() < 118, "117 px from where it went down");
        expect(s.speed_px_ms() > 0, "moving downwards: positive speed");
        expect(s.motion(0, 1080, 690, 20) == R::SWIPING, "back up most of the way");
        expect(s.speed_px_ms() < 0, "moving upwards: negative speed");
        expect(s.up(0), "the lift ends the swipe");

        // Not allowed (switched off, or no full-screen window): the app's.
        expect(!s.down(0, 2000, 683, 3), "not allowed: the top strip is not watched");
        expect(!s.may_be(edge_t::TOP), "and it is no top-edge swipe");
        expect(s.motion(0, 2040, 685, 80) == R::IDLE, "a swipe down stays the app's");
        expect(!s.up(0), "no swipe on the lift");
        expect(!s.down(0, 2100, 683, 3, false), "nor with the flag false");
        s.up(0);

        // Allowed, but upwards (outwards), along the edge or too slow: nothing.
        s.down(0, 3000, 683, 10, true);
        expect(s.motion(0, 3040, 800, 12) == R::IDLE, "along the top edge: not a swipe");
        s.up(0);
        s.down(0, 4000, 683, 3, true);
        expect(s.motion(0, 4900, 683, 100) == R::IDLE, "after 900 ms: not a swipe");
        s.up(0);
        s.down(0, 5000, 683, 3, true);
        expect(s.motion(0, 5040, 740, 60) != R::RECOGNISED, "57 down and 57 sideways: too steep");
        s.up(0);

        // A second finger cancels a recognised top-edge swipe.
        s.down(0, 6000, 683, 3, true);
        expect(s.motion(0, 6040, 683, 70) == R::RECOGNISED, "recognised");
        s.down(1, 6050, 300, 400);
        expect(s.cancelled() && !s.active(), "a second finger cancels it");
        s.up(1);
        expect(!s.up(0), "its lift is no swipe");
    }

    // The top-right corner: the direction decides (top allowed).
    {
        auto s = chromebook();
        s.down(0, 0, 1362, 4, true);
        expect(s.may_be(edge_t::TOP) && s.may_be(edge_t::RIGHT), "the corner may be either");
        expect(s.motion(0, 50, 1360, 70) == R::RECOGNISED, "down from the top-right corner");
        expect(s.edge() == edge_t::TOP, "is the top edge");
        s.up(0);
        s.down(0, 0, 1362, 4, true);
        expect(s.motion(0, 50, 1295, 6) == R::RECOGNISED, "left from the same corner");
        expect(s.edge() == edge_t::RIGHT, "is the right edge");
        s.up(0);
        s.down(0, 0, 1362, 4);
        expect(!s.may_be(edge_t::TOP) && s.may_be(edge_t::RIGHT), "top not allowed: only the right edge");
        expect(s.motion(0, 50, 1360, 70) == R::IDLE, "and a swipe down there is the app's");
        s.up(0);
    }

    // An output that is not at the layout's origin.
    {
        kite::edge_swipe_t s;
        s.set_area(1366, 0, 1920, 1080, 4.0);
        expect(s.down(0, 0, 1366 + 1915, 500), "its right strip");
        s.up(0);
        expect(!s.down(0, 0, 1360, 500), "a point on another output is not watched");
        s.up(0);
    }

    // The left strip is known at the touch-down (kite-edge records Back's app
    // there, before Wayfire hands the touch on).
    {
        auto s = chromebook();
        s.down(0, 0, 3, 300);
        expect(s.may_be(edge_t::LEFT), "the left strip: may be a Back");
        expect(!s.may_be(edge_t::BOTTOM), "not the bottom strip");
        s.up(0);
        s.down(0, 0, 600, 765);
        expect(!s.may_be(edge_t::LEFT), "the bottom strip is no Back");
        s.up(0);
        s.down(0, 0, 4, 764);
        expect(s.may_be(edge_t::LEFT) && s.may_be(edge_t::BOTTOM), "the corner may be either");
        s.up(0);
        s.down(0, 0, 600, 300);
        expect(!s.may_be(edge_t::LEFT), "the middle of the screen: nothing");
        s.up(0);
    }

    // Back's app: the window that had the keyboard, else the topmost one.
    {
        using kite::back_candidate_t;
        const back_candidate_t app{true, true, true};
        const back_candidate_t desktop{false, true, true};   // layer-shell: the desktop, the panel
        const back_candidate_t nothing{};                     // no view had the keyboard
        const back_candidate_t unmapped{true, false, true};
        const back_candidate_t no_keyboard{true, true, false};

        auto c = kite::choose_back_target(app, {desktop, app});
        expect(c.found && c.was_active, "the focused window is the app in front");
        c = kite::choose_back_target(desktop, {app, app});
        expect(c.found && !c.was_active && (c.index == 0),
            "the desktop had the keyboard: the topmost window");
        c = kite::choose_back_target(nothing, {unmapped, no_keyboard, app});
        expect(c.found && !c.was_active && (c.index == 2),
            "nothing focused: the first window that can take the keyboard");
        c = kite::choose_back_target(desktop, {});
        expect(!c.found, "no window at all: no app");
        c = kite::choose_back_target(unmapped, {});
        expect(!c.found, "a window closing is no app");
    }

    // What a left-edge swipe does as it ends.
    {
        using kite::back_end;
        using E = kite::back_end_t;
        using F = kite::focus_now_t;
        expect(back_end(true, true, true, F::NOT_APP) == E::REFOCUS_AND_BACK,
            "committed, the desktop took the keyboard: the app gets it back, then Back");
        expect(back_end(true, true, true, F::TARGET) == E::BACK, "committed, the app has it: just Back");
        expect(back_end(true, true, false, F::NOT_APP) == E::REFOCUS_AND_BACK,
            "committed, nothing was focused: the topmost window gets Back");
        expect(back_end(true, true, true, F::OTHER_APP) == E::REFOCUS_AND_BACK,
            "committed, a window under the strip took it: Back still goes to the app in front");
        expect(back_end(true, false, true, F::NOT_APP) == E::NOTHING,
            "the app closed meanwhile: no Back (never to the desktop)");
        expect(back_end(false, true, true, F::NOT_APP) == E::REFOCUS,
            "not committed (or cancelled): the desktop gives the keyboard back");
        expect(back_end(false, true, true, F::TARGET) == E::NOTHING, "not committed, the app has it: nothing");
        expect(back_end(false, true, true, F::OTHER_APP) == E::NOTHING,
            "not committed, another window took it on purpose: left there");
        expect(back_end(false, true, false, F::NOT_APP) == E::NOTHING,
            "not committed, the desktop had it before: left there");
        expect(back_end(false, false, true, F::NOT_APP) == E::NOTHING, "not committed, the app gone: nothing");

        // At recognition only this swipe's own touch-down can have moved it.
        using kite::refocus_on_recognition;
        expect(refocus_on_recognition(true, true, F::NOT_APP), "recognised: the desktop gives it back");
        expect(refocus_on_recognition(true, true, F::OTHER_APP),
            "recognised: so does a window whose edge was under the strip");
        expect(!refocus_on_recognition(true, true, F::TARGET), "recognised, the app has it: nothing");
        expect(!refocus_on_recognition(true, false, F::NOT_APP), "the desktop had it before: left there");
        expect(!refocus_on_recognition(false, true, F::NOT_APP), "the app gone: nothing");
    }

    if (failures == 0)
    {
        std::puts("edge-swipe: all cases hold");
    }

    // Wayfire's focus at a touch-down in a strip is held while it may be a
    // swipe (owner, 2026-12-07: the app in front lost focus for a moment).
    {
        using H = kite::held_focus_t;
        expect(kite::hold_focus(true, true, true, false), "strip, over a window behind: held");
        expect(!kite::hold_focus(false, true, true, false), "not in a strip: Wayfire focuses as always");
        expect(!kite::hold_focus(true, false, true, false), "a title bar or border: not held (move and resize start at the down)");
        expect(!kite::hold_focus(true, true, false, false), "the taskbar (no keyboard): not held");
        expect(!kite::hold_focus(true, true, true, true), "the app in front itself: nothing to hold");
        expect(kite::held_focus_after_motion(R::WATCHING) == H::WAIT, "watching: still held");
        expect(kite::held_focus_after_motion(R::RECOGNISED) == H::DROP, "recognised: dropped");
        expect(kite::held_focus_after_motion(R::SWIPING) == H::DROP, "swiping: dropped");
        expect(kite::held_focus_after_motion(R::IDLE) == H::FOCUS, "not a swipe after all: focused");
        expect(kite::held_focus_after_lift(false) == H::FOCUS, "a tap in the strip: focused on the lift");
        expect(kite::held_focus_after_lift(true) == H::DROP, "a swipe ended: dropped");
        expect(kite::held_focus_after_second_finger(false) == H::FOCUS, "second finger before recognition: focused");
        expect(kite::held_focus_after_second_finger(true) == H::DROP, "second finger after recognition: dropped");

        // A slow press in the left strip stops being a swipe: focus then.
        auto s = chromebook();
        expect(s.down(0, 0, 2, 400), "left strip watched");
        expect(kite::held_focus_after_motion(s.motion(0, 800, 3, 400)) == H::FOCUS, "too slow: focused");
    }

    return failures ? 1 : 0;
}
