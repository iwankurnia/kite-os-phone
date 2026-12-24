// What kite-edge tells Task view (kite-overview) while a finger that came up
// from the screen's bottom edge is still moving, so that Task view can open
// under it. Emitted on core for every movement of such a swipe, whoever
// listens; a plain struct in a named namespace, as kite-touch-mark.hpp's.
#pragma once

#include <wayfire/output.hpp>

namespace kite
{
namespace overview
{
struct edge_swipe_signal
{
    enum phase_t
    {
        MOVE,
        END,    // the finger lifted
        CANCEL, // a second finger came
    };

    wf::output_t *output = nullptr;
    phase_t phase = MOVE;
    double distance = 0; // px up from where the finger went down
};
}
}
