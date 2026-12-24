// Checks kite-pen-rules.hpp: whose a pen's tip is from landing to lifting, on
// what the compositor draws itself. Exit status 0 when every case holds; each
// failure is printed.
#include <cstdio>
#include <cstdlib>

#include "kite-pen-rules.hpp"

namespace
{
using hold_t = kite::pen::hold_t;
using end_t  = hold_t::end_t;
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
    const int one = 1, two = 2; // two tools: only their addresses count
    const void *pen = &one, *other = &two;

    // Nothing taken: every event is somebody else's.
    {
        hold_t h;
        expect(!h.holding(), "holds nothing at the start");
        expect(!h.moves(pen, 5, 5), "a pen moving above the screen is not ours");
        expect(h.lifts(pen) == end_t::NONE, "a lift without a landing is not ours");
        expect(h.leaves(pen) == end_t::NONE, "nor is a pen that leaves");
        expect(h.lands() == end_t::NONE, "a first landing gives nothing up");
        expect(!h.holding(), "a landing is not ours until taken");
        expect(!h.moves(nullptr, 5, 5), "an event without a tool is nobody's");
        expect(h.lifts(nullptr) == end_t::NONE, "nor its lift");
    }

    // A tap, and the pen leaving after it.
    {
        hold_t h;
        h.lands();
        h.take(pen, 10, 20);
        expect(h.holding(), "taken");
        expect(!h.moves(pen, 10, 20), "pressure alone is no movement");
        expect(h.moves(pen, 10.4, 20), "part of a pixel is");
        expect(!h.moves(pen, 10.4, 20), "once");
        expect(h.lifts(pen) == end_t::LIFT, "lifted: a tap");
        expect(h.leaves(pen) == end_t::NONE, "leaving afterwards is nothing");
        expect(!h.moves(pen, 50, 50), "and it moves nothing now");
    }

    // Lost in the middle: out of reach without a lift.
    {
        hold_t h;
        h.lands();
        h.take(pen, 0, 0);
        expect(h.leaves(pen) == end_t::LOST, "gone with the tip down: lost, no tap");
        expect(h.lifts(pen) == end_t::NONE, "a late lift is nothing");
    }

    // Two tools.
    {
        hold_t h;
        h.lands();
        h.take(pen, 0, 0);
        expect(!h.moves(other, 9, 9), "another pen moves nothing of ours");
        expect(h.lifts(other) == end_t::NONE, "nor lifts it");
        expect(h.leaves(other) == end_t::NONE, "nor takes it away");
        expect(h.holding(), "still ours");
        expect(h.lands() == end_t::LOST, "a new tip: the old one is given up, not tapped");
        h.take(other, 3, 3);
        expect(h.lifts(pen) == end_t::NONE, "the old pen's lift is not the new one's");
        expect(h.lifts(other) == end_t::LIFT, "the new one lifts");
    }

    // What it was on is gone.
    {
        hold_t h;
        h.lands();
        h.take(pen, 0, 0);
        expect(h.drop() && !h.drop(), "dropped, once");
        expect(h.lifts(pen) == end_t::NONE, "and its lift is nothing");
    }

    // The tools near: two pens and a puck come and go in any order.
    {
        const int three = 3;
        kite::pen::near_t n;
        expect(!n.any(), "nothing near at the start");
        n.goes(pen);
        expect(!n.any(), "one that was never near leaves nothing");
        n.comes(pen);
        n.comes(other);
        n.goes(pen);
        expect(n.any(), "one of two left: the other is still near");
        n.comes(other);
        n.goes(other);
        expect(!n.any(), "told twice that it is near, it still leaves once");
        n.comes(&three);
        n.goes(pen);
        expect(n.any(), "a puck near stays near when a pen leaves");
        n.goes(&three);
        expect(!n.any(), "all gone");
    }

    // The serials an app may name.
    {
        const kite::pen::serials_t tip{100, 103};
        expect(!tip.has(100), "an earlier press's serial is not this tip's");
        expect(tip.has(101) && tip.has(103), "those given out for the tip are");
        expect(!tip.has(104) && !tip.has(0) && !tip.has(0xffffffffu), "later ones and made-up ones are not");
        const kite::pen::serials_t none{100, 100};
        expect(!none.has(100) && !none.has(101) && !none.has(99), "a tip that gave none out has none");
        const kite::pen::serials_t round{0xfffffffeu, 1};
        expect(round.has(0xffffffffu) && round.has(0) && round.has(1), "the counter starting again");
        expect(!round.has(0xfffffffeu) && !round.has(2), "and its ends");
        expect(!kite::pen::serials_t{}.has(0), "nothing before the first tip");
    }

    // 100,000 random events of two tools: every taken tip ends once, as LIFT
    // or LOST or dropped, and nothing is ours in between.
    {
        std::srand(20261223);
        hold_t h;
        int taken = 0, ended = 0;
        bool ours = false;
        for (int i = 0; i < 100000; i++)
        {
            const void *tool = (std::rand() % 2) ? pen : other;
            bool end = false;
            switch (std::rand() % 5)
            {
              case 0:
                end = h.lands() != end_t::NONE;
                ended += end;
                ours = false;
                if (std::rand() % 2)
                {
                    h.take(tool, 0, 0);
                    taken++;
                    ours = true;
                }

                break;

              case 1:
                end = h.lifts(tool) != end_t::NONE;
                ended += end;
                ours   = ours && !end;
                break;

              case 2:
                end = h.leaves(tool) != end_t::NONE;
                ended += end;
                ours   = ours && !end;
                break;

              case 3:
                expect(!h.moves(tool, std::rand(), std::rand()) || ours, "moves only what is ours");
                break;

              default:
                end = !(std::rand() % 4) && h.drop();
                ended += end;
                ours   = ours && !end;
                break;
            }

            expect(h.holding() == ours, "ours exactly from the landing to the end");
        }

        expect((taken - ended) == (ours ? 1 : 0), "every tip ends once");
        expect(taken > 1000, "the random run took some");
    }

    return failures ? 1 : 0;
}
