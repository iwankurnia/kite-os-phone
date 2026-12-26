"""The sums behind movement and layout, without GTK, so that they are tested
on their own (tests/mobile/test_curves.py)."""
import math

# A fling slows down by what it has left (friction) and by a fixed amount
# (drag): v' = -(FRICTION * v + DRAG). GTK 3 has only the first, and twice as
# much of it, so its lists stop short and then creep. The fixed part ends the
# last slow stretch, where a list at three pixels to the unit would visibly
# step instead of glide.
FRICTION = 1.9                  # 1/s
DRAG = 260.0                    # px/s²
FLING_MIN = 60.0                # px/s, slower is a stop
FLING_MAX = 7000.0
WINDOW = 0.10                   # s of a finger's last movement that count for its speed
RUBBER = 0.5                    # how much a page gives past its end
SPRING_RESPONSE = 0.30          # s, back from past the end, no overshoot


class Fling:
    """Where a page is T seconds after it was let go at VELOCITY px/s."""

    def __init__(self, velocity, friction=FRICTION, drag=DRAG):
        self.sign = -1.0 if velocity < 0 else 1.0
        self.v0 = min(abs(velocity), FLING_MAX)
        self.k, self.c = friction, drag
        self.duration = math.log(1.0 + self.v0 * self.k / self.c) / self.k
        self.stretch = 1.0
        self.distance = self.sign * self._at(self.duration)

    def _at(self, t):
        a = self.v0 + self.c / self.k
        return a / self.k * (1.0 - math.exp(-self.k * t)) - self.c / self.k * t

    def to_whole(self, start):
        """From START on it comes to rest on a whole px, where GTK can keep it: nothing shifts when it has stopped."""
        if abs(self.distance) > 1:
            self.stretch = (round(start + self.distance) - start) / self.distance
        return self

    def position(self, t):
        return self.sign * self._at(min(max(t, 0.0), self.duration)) * self.stretch

    def velocity(self, t):
        if t >= self.duration:
            return 0.0
        return self.sign * ((self.v0 + self.c / self.k) * math.exp(-self.k * t) - self.c / self.k)


class Spring:
    """From X with speed V to END, critically damped: no overshoot unless the
    speed carries it out first."""

    def __init__(self, x, v=0.0, end=0.0, response=SPRING_RESPONSE):
        self.w = 2.0 * math.pi / response
        self.end = end
        self.x, self.b = x - end, v + self.w * (x - end)

    def position(self, t):
        return self.end + (self.x + self.b * t) * math.exp(-self.w * t)

    def settled(self, t):
        return t > 0.05 and all(abs(self.position(u) - self.end) < 0.5 for u in (t, t + 0.05))


class Speed:
    """The speed of a finger from its last WINDOW seconds: the slope of a
    straight line through the points, so one late or doubled event does not
    throw a page across the screen."""

    def __init__(self):
        self.points = []

    def add(self, t, x):
        if self.points and t <= self.points[-1][0]:
            self.points[-1] = (self.points[-1][0], x)
            return
        self.points.append((t, x))
        while self.points[0][0] < t - WINDOW:
            self.points.pop(0)

    def value(self, now=None):
        points = self.points
        if now is not None:
            if points and now - points[-1][0] > 0.05:
                return 0.0                       # it rested before it was lifted
            points = [p for p in points if p[0] >= now - WINDOW]
        if len(points) < 2 or points[-1][0] - points[0][0] < 0.004:
            return 0.0
        n = float(len(points))
        mt, mx = sum(p[0] for p in points) / n, sum(p[1] for p in points) / n
        over = sum((p[0] - mt) ** 2 for p in points)
        return sum((p[0] - mt) * (p[1] - mx) for p in points) / over if over else 0.0


def rubber(over, room, give=RUBBER):
    """How far a page moves when it is pulled OVER px past its end, in a view
    ROOM px long: half as far at first, never more than ROOM * give."""
    if room <= 0:
        return 0.0
    sign = -1.0 if over < 0 else 1.0
    return sign * room * give * (1.0 - 1.0 / (abs(over) / room + 1.0))


def unrubber(shown, room, give=RUBBER):
    """The pull that shows as SHOWN (rubber the other way round)."""
    if room <= 0:
        return 0.0
    sign = -1.0 if shown < 0 else 1.0
    part = min(0.98, abs(shown) / (room * give))
    return sign * room * (1.0 / (1.0 - part) - 1.0)


def projected(position, velocity, ahead=0.15):
    """Where a released finger was going (PHONE-UX: position + speed x 0.15 s)."""
    return position + velocity * ahead


PILL_BESIDE, PILL_EDGE = 12, 4      # beside a tab's words in its highlight; from the highlight to the pill's edge


def pill_places(words, room, first=None):
    """[(x, width)] of the highlights of tabs whose words are WORDS wide, in a
    pill with ROOM px inside: 4 from both ends, 12 beside each word, the same
    gap of up to 4 between all of them, and what is left shared out evenly.
    Too narrow even without gaps: the names shorten, the tab FIRST last."""
    cells = [w + 2 * PILL_BESIDE for w in words]
    inner, many = room - 2 * PILL_EDGE, len(cells)
    spare = inner - sum(cells)
    if spare < 0:
        cells, spare = share_widths(cells, inner, first, 40), 0
    gap = min(PILL_EDGE, spare // max(1, many - 1))
    left = max(0, inner - sum(cells) - gap * (many - 1))
    out, x = [], PILL_EDGE
    for i, cell in enumerate(cells):
        cell += left // many + (1 if i < left % many else 0)
        out.append((x, cell))
        x += cell + gap
    return out


def pill_size(sizes, measure, room):
    """The first of SIZES (the largest first) at which the words, MEASURE(size)
    wide, stand whole in ROOM px; the last one when none does."""
    for size in sizes:
        if sum(measure(size)) + 2 * PILL_BESIDE * len(measure(size)) + 2 * PILL_EDGE <= room:
            return size
    return sizes[-1]


def share_widths(naturals, room, first=None, smallest=48):
    """Widths for a row of names that together get ROOM px: all as they like
    when they fit; else the item FIRST (the chosen one) keeps its own width
    as long as the others get SMALLEST, and the widest of the others give
    way, down to one common width."""
    total = sum(naturals)
    if total <= room or not naturals:
        return list(naturals)
    widths = list(naturals)
    others = [i for i in range(len(widths)) if i != first]
    if first is not None and others:
        widths[first] = max(smallest, min(naturals[first], room - smallest * len(others)))
        room -= widths[first]
    elif first is not None:
        return [room]
    low, high = 0.0, float(max(naturals[i] for i in others))
    for _ in range(24):
        cap = (low + high) / 2
        if sum(min(naturals[i], cap) for i in others) > room:
            high = cap
        else:
            low = cap
    for i in others:
        widths[i] = int(min(naturals[i], low))
    left = int(room) - sum(widths[i] for i in others)
    for i in others:                              # the pixels lost by rounding
        if left > 0 and widths[i] < naturals[i]:
            widths[i] += 1
            left -= 1
    return widths
