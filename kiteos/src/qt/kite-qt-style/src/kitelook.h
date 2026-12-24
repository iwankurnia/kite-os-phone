// KiteOS's colours for Qt apps, and the few shapes every control is made of.
//
// The colours come from ~/.config/kite/qt-colours.conf, which kite-accent
// writes with the GTK theme copy (the accent, light or dark). They become
// the app's palette; every control is then drawn from the palette it is
// given, so an app that sets colours of its own stays readable.
#pragma once

#include <QColor>
#include <QPainter>
#include <QPainterPath>
#include <QPalette>
#include <QString>

struct KiteColours {
    bool dark = false, contrast = false;    // contrast: Settings > Accessibility > High contrast
    QColor page{0xF0, 0xF2, 0xF3};      // windows
    QColor surface{0xFF, 0xFF, 0xFF};   // fields, lists, cards
    QColor raised{0xFF, 0xFF, 0xFF};    // menus, tool tips
    QColor text{0x21, 0x21, 0x21};
    QColor accent{0x1A, 0x73, 0xE8};
    QColor onAccent{0xFF, 0xFF, 0xFF};
    QString font, fontFixed, icons;     // "Inter 10", "JetBrains Mono 10", "KiteOS"

    static QString path();
    static KiteColours read();
    QPalette palette() const;
    bool operator==(const KiteColours &o) const
    {
        return palette() == o.palette() && contrast == o.contrast && font == o.font && fontFixed == o.fontFixed && icons == o.icons;
    }
};

namespace Kite {
QColor alpha(QColor c, qreal a);                    // C at A of its own opacity
QColor mix(const QColor &a, const QColor &b, qreal t);  // A with T of B, opaque
QColor shade(const QColor &c, qreal k);             // GTK's shade(): lightness and saturation times K
bool isDark(const QPalette &p);
bool strong();                                      // high contrast: lines and muted words in the text's full colour
bool saving();                                      // Battery saver is on (/run/kite/power)

void fillRound(QPainter *p, const QRectF &r, qreal radius, const QBrush &b);
void lineRound(QPainter *p, const QRectF &r, qreal radius, const QColor &c, qreal width = 1);
// a tab: rounded at the side away from its page
QPainterPath tabShape(const QRectF &r, qreal radius, Qt::Edge page);

enum Glyph { Tick, Dash, Dot, ChevronDown, ChevronUp, ChevronLeft, ChevronRight, Plus, Minus, Cross };
void glyph(QPainter *p, Glyph g, const QRectF &r, const QColor &c, qreal width = 1.2);
}
