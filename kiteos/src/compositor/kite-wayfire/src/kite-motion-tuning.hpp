// kite-mobile-motion: every number that decides how the phone feels, in one
// place (docs/PHONE-UX.md is the specification, docs/MOTION.md explains the
// choices). Lengths are logical pixels, times seconds unless the name says ms,
// speeds logical pixels a second.
#pragma once

namespace kite
{
namespace motion
{
struct spring_spec_t
{
    double damping;  // 1: no overshoot
    double response; // seconds of one swing without damping
};

namespace tuning
{
// ------------------------------------------------------------- the springs --
constexpr spring_spec_t MOVE{0.86, 0.34};   // cards: a gesture let go, Home, opening and closing
constexpr spring_spec_t SHEET{1.0, 0.30};   // sheets, shades, Start, the keyboard
constexpr spring_spec_t CATCH{1.0, 0.18};   // the rest of a jump when a finger takes a moving card
constexpr spring_spec_t FADE{1.0, 0.26};    // what fades beside a moving card (dimming, the other cards)

// A spring is done when the rest of its way is no more than one more frame
// would do: at 60 a second, 1 pixel. To the eye a card is there (98 %) after
// 0.2 to 0.3 s; the last pixels take until 0.42 (across) or 0.47 s (all of the
// height). Nobody waits for those: touches go to where things will be.
// That pixel is three of the screen's, and going it at once was seen: a card at
// the top of its swing stood still, and then all its words jumped. So the last
// one is gone at LAST_SPEED, one of the screen's pixels a frame, three frames.
constexpr double REST_DISTANCE = 1.0;
constexpr double REST_SPEED    = 60.0;
constexpr double LAST_SPEED    = 20.0;

// --------------------------------------------------------- the short fades --
constexpr int PAGE_IN_MS     = 240;
constexpr int PAGE_OUT_MS    = 200;
constexpr int PAGE_SWAP_MS   = 120;   // replace, and every movement with reduced motion
constexpr int FIRST_FRAME_MS = 120;   // an app's first picture over its placeholder page
constexpr int BACK_ANSWER_MS = 80;    // from the kept picture to the real page
constexpr int CARD_IN_MS     = 180;
constexpr int CARD_OUT_MS    = 120;
constexpr double PAGE_SHIFT  = 0.30;  // how much of the width a page travels
constexpr double CARD_FROM   = 0.92;

// ------------------------------------------------- strips and recognising --
constexpr double BOTTOM_STRIP = 24;
constexpr double SIDE_STRIP   = 16;
constexpr double TOP_STRIP    = 36;
constexpr double BOTTOM_SLOP  = 3;    // no app control sits there: decided at once
constexpr double TOP_SLOP     = 4;
constexpr double SIDE_SLOP    = 6;
constexpr double PULL_SLOP    = 8;    // an app's own, before it gives a pull to us (kitemobile, metrics.SLOP)
constexpr double SIDE_ANGLE   = 1.2;  // sideways at least this much more than up or down
constexpr double SIDE_GIVE_UP = 10;   // this far along the edge: the app is scrolling
constexpr int SIDE_WAIT_MS    = 350;  // a finger that rests in the strip is the app's (long press)

// ------------------------------------------------------- the finger's speed --
constexpr int SPEED_WINDOW_MS = 60;   // measured over the last moments only
constexpr int SPEED_STALE_MS  = 45;   // no news for this long: the finger rests
constexpr double PROJECT      = 0.15; // where it would have come to rest

// -------------------------------------------------------------- decisions --
constexpr double HOME_RANGE    = 0.40;  // of the height; past its middle it completes
constexpr double SHEET_RANGE   = 0.40;  // the same for Start and the shades: a short throw is enough
constexpr double TASKS_AT      = 0.25;  // of the height: a slow finger past it opens Task view
constexpr double TASKS_SLOW    = 140;
constexpr double TASKS_LEAVE   = 0.15;  // back below it: not Task view after all
constexpr double TASKS_FLICK   = 700;   // let go this fast upwards: Home after all
constexpr double BACK_COMMIT   = 24;
constexpr double BACK_REVERSE  = 60;    // moving out again at the lift: no Back
constexpr double DISMISS_RANGE = 0.60;  // of a sheet's own height
constexpr double CARD_AWAY     = 40;    // a notification thrown up so far goes

// ------------------------------------------------------------ under a finger --
constexpr double CARD_SHRINK = 1.15;  // scale lost for a finger that has gone the whole height
constexpr double CARD_LEAST  = 0.30;
constexpr double CARD_RADIUS = 24;
constexpr double CARD_GAP    = 16;    // between an app and its neighbour
constexpr double RUBBER      = 0.35;  // how much of a pull with nothing behind it is followed
constexpr double BACK_SHRINK = 0.10;
constexpr double BACK_SHIFT  = 10;
constexpr double BACK_FULL   = 0.50;  // of the width: the preview is at its end
constexpr double BUBBLE      = 44;

// ----------------------------------------------------------- what is behind --
constexpr double HOME_NEAR  = 1.05;   // Home comes from a little nearer (no parallax: 1)
constexpr double HOME_DIM   = 0.30;
constexpr double SHEET_DIM  = 0.40;
constexpr double SHEET_RADIUS = 24;
constexpr double ICON_RADIUS  = 0.25; // of the icon's own width: 16 on Home's tiles of 64
constexpr double TASKS_TINT   = 0.62; // the dark tint over the blurred wallpaper
constexpr int BLUR_DOWN       = 20;   // the wallpaper is blurred at a twentieth of its size

// ---------------------------------------------------------------- waiting --
constexpr int SPINNER_AFTER_MS = 1000;
constexpr int LAUNCH_LIMIT_MS  = 15000;
constexpr int BACK_LIMIT_MS    = 700;
constexpr int PAGE_LIMIT_MS    = 500;  // a page announced and never drawn
constexpr int KEYBOARD_LIMIT_MS = 700; // an app that does not answer the new size: its old picture until then
constexpr int SHEET_LIMIT_MS  = 1500; // a dialog that was put away and does not close: it is there again
constexpr int STRAY_MS        = 300;  // a dialog without its window closes too, or is an app of its own
constexpr int TYPING_MS       = 1000; // since the last key: somebody is typing
constexpr int STUCK_MS        = 1500; // a finger that lies still at a gesture: the next one counts

// ----------------------------------------------- what an app may ask for --
constexpr int WIDEST     = 3000;  // the least width that is believed: such a window is drawn smaller to fit
constexpr double MOST_SCREENS = 1.5;  // a picture of a window has at most so many pixels, in screens
constexpr double LONGEST = 4096;  // ... and no side longer than this
constexpr int MOST_PAGES = 64;    // Back is remembered so deep
constexpr int MOST_GHOSTS = 5;    // windows that have closed and are still on their way out
}
}
}
