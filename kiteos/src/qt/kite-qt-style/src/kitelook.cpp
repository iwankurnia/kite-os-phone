#include "kitelook.h"

#include <QFile>
#include <QStandardPaths>
#include <QTextStream>
#include <QtMath>

static bool strongLook = false;

QString KiteColours::path()
{
    return QStandardPaths::writableLocation(QStandardPaths::GenericConfigLocation)
        + QLatin1String("/kite/qt-colours.conf");
}

KiteColours KiteColours::read()
{
    KiteColours c;
    strongLook = false;
    QFile f(path());
    if (!f.open(QIODevice::ReadOnly | QIODevice::Text))
        return c;
    const QString all = QString::fromUtf8(f.read(16384));
    const QStringList lines = all.split(QLatin1Char('\n'));
    for (const QString &line : lines) {
        const int eq = line.indexOf(QLatin1Char('='));
        if (eq < 1 || line.startsWith(QLatin1Char('#')))
            continue;
        const QString key = line.left(eq).trimmed(), value = line.mid(eq + 1).trimmed();
        auto colour = [&](const char *name, QColor &to) {
            if (key == QLatin1String(name)) {
                const QColor v(value);
                if (v.isValid())
                    to = v;
            }
        };
        colour("page", c.page);
        colour("surface", c.surface);
        colour("raised", c.raised);
        colour("text", c.text);
        colour("accent", c.accent);
        colour("on_accent", c.onAccent);
        if (key == QLatin1String("scheme"))
            c.dark = value == QLatin1String("dark");
        else if (key == QLatin1String("contrast"))
            c.contrast = value == QLatin1String("on");
        else if (key == QLatin1String("font"))
            c.font = value;
        else if (key == QLatin1String("font_fixed"))
            c.fontFixed = value;
        else if (key == QLatin1String("icons"))
            c.icons = value;
    }
    strongLook = c.contrast;
    return c;
}

QPalette KiteColours::palette() const
{
    using Kite::mix;
    QPalette p;
    const QColor off = mix(page, text, 0.40), offOn = mix(surface, text, 0.40);
    const auto all = [&](QPalette::ColorRole r, const QColor &c, const QColor &disabled) {
        p.setColor(QPalette::Active, r, c);
        p.setColor(QPalette::Inactive, r, c);
        p.setColor(QPalette::Disabled, r, disabled);
    };
    all(QPalette::Window, page, page);
    all(QPalette::WindowText, text, off);
    all(QPalette::Base, surface, mix(page, surface, 0.5));
    all(QPalette::AlternateBase, mix(surface, text, 0.025), mix(surface, text, 0.025));
    all(QPalette::Text, text, offOn);
    all(QPalette::Button, mix(page, text, 0.06), mix(page, text, 0.04));
    all(QPalette::ButtonText, text, off);
    all(QPalette::BrightText, dark ? QColor(0xFF, 0x99, 0xA4) : QColor(0xC4, 0x2B, 0x1C), off);
    all(QPalette::Highlight, accent, mix(page, accent, 0.45));
    all(QPalette::HighlightedText, onAccent, onAccent);
    all(QPalette::Link, accent, off);
    all(QPalette::LinkVisited, mix(accent, text, 0.35), off);
    all(QPalette::ToolTipBase, raised, raised);
    all(QPalette::ToolTipText, text, off);
    all(QPalette::PlaceholderText, mix(surface, text, contrast ? 0.75 : 0.55), offOn);
    // what Fusion shades its own bevels from, in the few things it still draws
    all(QPalette::Light, mix(page, surface, 0.6), mix(page, surface, 0.6));
    all(QPalette::Midlight, mix(page, text, 0.06), mix(page, text, 0.06));
    all(QPalette::Mid, mix(page, text, 0.22), mix(page, text, 0.16));
    all(QPalette::Dark, mix(page, text, 0.35), mix(page, text, 0.25));
    all(QPalette::Shadow, QColor(0, 0, 0), QColor(0, 0, 0));
#if QT_VERSION >= QT_VERSION_CHECK(6, 6, 0)
    all(QPalette::Accent, accent, mix(page, accent, 0.45));
#endif
    return p;
}

namespace Kite {

QColor alpha(QColor c, qreal a)
{
    c.setAlphaF(qBound(0.0, double(c.alphaF() * a), 1.0));
    return c;
}

QColor mix(const QColor &a, const QColor &b, qreal t)
{
    return QColor::fromRgbF(a.redF() + (b.redF() - a.redF()) * t, a.greenF() + (b.greenF() - a.greenF()) * t,
                            a.blueF() + (b.blueF() - a.blueF()) * t);
}

QColor shade(const QColor &c, qreal k)
{
    const QColor h = c.toHsl();
    return QColor::fromHslF(qMax(0.0, double(h.hslHueF())), qBound(0.0, double(h.hslSaturationF() * k), 1.0),
                            qBound(0.0, double(h.lightnessF() * k), 1.0), c.alphaF());
}

bool isDark(const QPalette &p)
{
    return p.color(QPalette::Window).lightnessF() < p.color(QPalette::WindowText).lightnessF();
}

bool strong()
{
    return strongLook;
}

bool saving()
{
    QFile f(QStringLiteral("/run/kite/power"));
    return f.open(QIODevice::ReadOnly) && f.read(64).startsWith("saving");
}

void fillRound(QPainter *p, const QRectF &r, qreal radius, const QBrush &b)
{
    p->save();
    p->setRenderHint(QPainter::Antialiasing);
    p->setPen(Qt::NoPen);
    p->setBrush(b);
    p->drawRoundedRect(r, radius, radius);
    p->restore();
}

void lineRound(QPainter *p, const QRectF &r, qreal radius, const QColor &c, qreal width)
{
    p->save();
    p->setRenderHint(QPainter::Antialiasing);
    p->setPen(QPen(c, width));
    p->setBrush(Qt::NoBrush);
    const qreal h = width / 2;
    p->drawRoundedRect(r.adjusted(h, h, -h, -h), qMax(0.0, radius - h), qMax(0.0, radius - h));
    p->restore();
}

QPainterPath tabShape(const QRectF &r, qreal radius, Qt::Edge page)
{
    // a rounded rectangle that runs on past the page's edge, cut off there
    QRectF big = r;
    switch (page) {
    case Qt::BottomEdge: big.setBottom(r.bottom() + 2 * radius); break;
    case Qt::TopEdge: big.setTop(r.top() - 2 * radius); break;
    case Qt::RightEdge: big.setRight(r.right() + 2 * radius); break;
    case Qt::LeftEdge: big.setLeft(r.left() - 2 * radius); break;
    }
    QPainterPath a, b;
    a.addRoundedRect(big, radius, radius);
    b.addRect(r);
    return a.intersected(b);
}

void glyph(QPainter *p, Glyph g, const QRectF &r, const QColor &c, qreal width)
{
    p->save();
    p->setRenderHint(QPainter::Antialiasing);
    if (g == Dot) {
        p->setPen(Qt::NoPen);
        p->setBrush(c);
        p->drawEllipse(r);
        p->restore();
        return;
    }
    p->setPen(QPen(c, width, Qt::SolidLine, Qt::RoundCap, Qt::RoundJoin));
    p->setBrush(Qt::NoBrush);
    // points on a 16 x 16 sheet, as KiteOS's own pictures (kite-check.svg ...)
    const auto at = [&](qreal x, qreal y) {
        return QPointF(r.x() + x * r.width() / 16, r.y() + y * r.height() / 16);
    };
    switch (g) {
    case Tick: p->drawPolyline(QPolygonF(QVector<QPointF>{at(3.1, 8.4), at(6.4, 11.7), at(12.9, 4.7)})); break;
    case Dash: p->drawLine(at(3.6, 8), at(12.4, 8)); break;
    case ChevronDown: p->drawPolyline(QPolygonF(QVector<QPointF>{at(3.5, 6), at(8, 10.5), at(12.5, 6)})); break;
    case ChevronUp: p->drawPolyline(QPolygonF(QVector<QPointF>{at(3.5, 10), at(8, 5.5), at(12.5, 10)})); break;
    case ChevronLeft: p->drawPolyline(QPolygonF(QVector<QPointF>{at(10, 3.5), at(5.5, 8), at(10, 12.5)})); break;
    case ChevronRight: p->drawPolyline(QPolygonF(QVector<QPointF>{at(6, 3.5), at(10.5, 8), at(6, 12.5)})); break;
    case Plus: p->drawLine(at(3, 8), at(13, 8)); p->drawLine(at(8, 3), at(8, 13)); break;
    case Minus: p->drawLine(at(3, 8), at(13, 8)); break;
    case Cross: p->drawLine(at(3.5, 3.5), at(12.5, 12.5)); p->drawLine(at(12.5, 3.5), at(3.5, 12.5)); break;
    case Dot: break;
    }
    p->restore();
}

}
