#include "kitestyle.h"

#include <QAbstractItemView>
#include <QAbstractScrollArea>
#include <QAbstractSpinBox>
#include <QApplication>
#include <QBoxLayout>
#include <QComboBox>
#include <QDateTimeEdit>
#include <QDialogButtonBox>
#include <QGroupBox>
#include <QIcon>
#include <QKeyEvent>
#include <QLabel>
#include <QLineEdit>
#include <QListView>
#include <QMenu>
#include <QPushButton>
#include <QScrollBar>
#include <QStackedWidget>
#include <QStyleFactory>
#include <QStyleOption>
#include <QStyledItemDelegate>
#include <QTabBar>
#include <QTabWidget>
#include <QTableView>
#include <QTimer>
#include <QToolTip>
#include <QTreeView>
#include <QtAlgorithms>
#include <QtMath>

using namespace Kite;

namespace {

// The steps of "radius by size" (docs/DESKTOP2.md, kite-ui.css)
constexpr qreal S = 4, M = 5, PANEL = 8;
constexpr int CONTROL = 32;             // buttons, fields, combo boxes: KiteOS's compact height
constexpr int BOX = 20;                 // check boxes and radio buttons
constexpr int CHEVRON = 12;

struct Look {
    bool enabled, hover, down, on, focus, keyFocus, dark;
    QColor text, base, window, accent, onAccent;

    explicit Look(const QStyleOption *o)
        : enabled(o->state & QStyle::State_Enabled)
        , hover(enabled && (o->state & QStyle::State_MouseOver))
        , down(enabled && (o->state & QStyle::State_Sunken))
        , on(o->state & QStyle::State_On)
        , focus(o->state & QStyle::State_HasFocus)
        , keyFocus(focus && (o->state & QStyle::State_KeyboardFocusChange))
        , dark(isDark(o->palette))
    {
        const auto g = enabled ? QPalette::Active : QPalette::Disabled;
        text = o->palette.color(g, QPalette::WindowText);
        base = o->palette.color(g, QPalette::Base);
        window = o->palette.color(g, QPalette::Window);
        accent = o->palette.color(QPalette::Active, QPalette::Highlight);
        onAccent = o->palette.color(QPalette::Active, QPalette::HighlightedText);
    }
    // the hair line round fields and cards
    QColor line() const { return alpha(text, strong() ? 1 : (dark ? 0.09 : 0.12)); }
    QColor muted(qreal a) const { return alpha(text, strong() ? 1 : a); }
    // a button's fill at rest, under the pointer, pressed (or switched on)
    QColor fill() const
    {
        if (!enabled)
            return alpha(text, 0.06);
        if (strong())
            return alpha(text, down || on ? 0.28 : (hover ? 0.20 : 0.12));
        if (down || on)
            return alpha(text, dark ? (down ? 0.05 : 0.11) : 0.15);
        return alpha(text, hover ? 0.10 : 0.06);
    }
    // a flat thing: nothing until the pointer is on it
    QColor flatFill() const
    {
        if (down)
            return alpha(text, 0.10);
        if (on)
            return alpha(text, hover ? 0.18 : (dark ? 0.12 : 0.15));
        return hover ? alpha(text, 0.08) : QColor(Qt::transparent);
    }
};

// The slight light from the top that KiteOS's buttons have
QLinearGradient sheen(const QRectF &r, bool dark)
{
    QLinearGradient g(r.topLeft(), r.bottomLeft());
    g.setColorAt(0, QColor(255, 255, 255, dark ? 9 : 102));
    g.setColorAt(1, QColor(255, 255, 255, dark ? 0 : 13));
    return g;
}

void focusRing(QPainter *p, const QRectF &r, qreal radius, const QColor &accent)
{
    lineRound(p, r, radius, accent, 2);
}

void drawButton(QPainter *p, const QRectF &r, const Look &s, bool isDefault, bool flat, qreal radius = S)
{
    if (flat) {
        const QColor f = s.flatFill();
        if (f.alpha())
            fillRound(p, r, radius, f);
    } else if (isDefault && s.enabled) {
        const qreal k = s.down ? 0.90 : (s.hover ? 0.95 : 1.0);        // never lighter than the accent: white words need 4.5:1
        QLinearGradient g(r.topLeft(), r.bottomLeft());
        g.setColorAt(0, shade(s.accent, k));
        g.setColorAt(1, shade(s.accent, 0.95 * k));
        fillRound(p, r, radius, g);
    } else {
        fillRound(p, r, radius, s.fill());
        if (s.enabled)
            fillRound(p, r, radius, sheen(r, s.dark));
        if (strong())
            lineRound(p, r, radius, s.enabled ? s.text : alpha(s.text, 0.6));
    }
    if (s.keyFocus && s.enabled) {
        // inside the button (Qt clips at its edge): the ring, then a gap in
        // the surface's colour so it shows on an accent button too
        focusRing(p, r, radius, s.accent);
        if (isDefault && !flat)
            lineRound(p, r.adjusted(2, 2, -2, -2), qMax(1.0, radius - 2), s.base, 1);
    }
}

// A field: the surface, a hair line, an accent line when it has the focus
// A box's outline; with the focus its bottom edge is 2 px of the accent, cut by
// the round corners, as in Windows 11 (owner, 2026-12-24).
void drawFieldLine(QPainter *p, const QRectF &r, const Look &s, bool focus, qreal radius = S)
{
    lineRound(p, r, radius, s.line());
    if (focus && s.enabled) {
        p->save();
        p->setClipRect(QRectF(r.left(), r.bottom() - 2, r.width(), 2));
        fillRound(p, r, radius, s.accent);
        p->restore();
    }
}

void drawField(QPainter *p, const QRectF &r, const Look &s, bool focus, qreal radius = S)
{
    fillRound(p, r, radius, s.base);
    if (focus && s.enabled) {
        drawFieldLine(p, r, s, true, radius);
    } else {
        lineRound(p, r, radius, s.hover && !strong() ? alpha(s.text, 0.26) : s.line());
    }
}

void drawCheck(QPainter *p, const QRectF &rect, const Look &s, Qt::CheckState state)
{
    const qreal side = qMin<qreal>(BOX, qMin(rect.width(), rect.height()));
    const QRectF r(rect.x() + (rect.width() - side) / 2, rect.y() + (rect.height() - side) / 2, side, side);
    const qreal radius = side >= 18 ? S : 3;
    if (state != Qt::Unchecked) {
        const QColor fill = s.enabled ? shade(s.accent, s.down ? 0.84 : (s.hover ? 0.92 : 1.0)) : alpha(s.accent, 0.45);
        fillRound(p, r, radius, fill);
        glyph(p, state == Qt::Checked ? Tick : Dash, r.adjusted(1, 1, -1, -1), s.onAccent, 2.3 * side / 18);
        return;
    }
    if (s.dark)
        fillRound(p, r, radius, s.hover ? alpha(s.text, 0.06) : QColor(0, 0, 0, 26));
    else
        fillRound(p, r, radius, s.down ? shade(s.base, 0.91) : (s.hover ? shade(s.base, 0.96) : s.base));
    const QColor text = s.enabled ? s.text : mix(s.base, s.text, 0.5);
    lineRound(p, r, radius, alpha(text, !s.enabled ? 0.5 : (strong() ? 1 : (s.dark ? 0.60 : (s.hover ? 0.55 : 0.45)))));
}

void drawRadio(QPainter *p, const QRectF &rect, const Look &s)
{
    const qreal side = qMin<qreal>(BOX, qMin(rect.width(), rect.height()));
    const QRectF r(rect.x() + (rect.width() - side) / 2, rect.y() + (rect.height() - side) / 2, side, side);
    if (s.on) {
        const QColor fill = s.enabled ? shade(s.accent, s.down ? 0.84 : (s.hover ? 0.92 : 1.0)) : alpha(s.accent, 0.45);
        fillRound(p, r, side / 2, fill);
        const qreal d = side * 0.40;
        glyph(p, Dot, QRectF(r.center().x() - d / 2, r.center().y() - d / 2, d, d), s.onAccent);
        return;
    }
    const qreal t = !s.enabled ? 0.12 : (s.dark ? 0.235 : 0.19) + (s.down ? 0.12 : (s.hover ? 0.06 : 0));
    fillRound(p, r, side / 2, mix(s.base, s.text, t));
    if (strong() && s.enabled)
        lineRound(p, r, side / 2, s.text);
}

void drawChevron(QPainter *p, Glyph g, const QRect &r, const QColor &c, qreal size = CHEVRON)
{
    const qreal side = qMin(size, qreal(qMin(r.width(), r.height())));
    const QPointF m = QRectF(r).center();
    glyph(p, g, QRectF(m.x() - side / 2, m.y() - side / 2, side, side), c, 1.3);
}

// the chosen rows of lists, trees and tables: the accent, softly
QColor softAccent(const QPalette &p)
{
    return mix(p.color(QPalette::Active, QPalette::Base), p.color(QPalette::Active, QPalette::Highlight),
               strong() ? 0.25 : (isDark(p) ? 0.24 : 0.14));
}

bool isComboPopup(const QWidget *w)
{
    return w && w->inherits("QComboBoxPrivateContainer");
}

// Pages that sit on a white card (a tab's page, a group box) are told so by
// their palette, so whatever in them fills itself with the window's colour
// (a scroll area) fills with the card's
bool isCard(const QWidget *w)
{
    if (const auto *g = qobject_cast<const QGroupBox *>(w))
        return !g->isFlat();
    if (qobject_cast<const QStackedWidget *>(w)) {
        const auto *t = qobject_cast<const QTabWidget *>(w->parentWidget());
        return t && !t->documentMode();
    }
    return false;
}

void tintCard(QWidget *w)
{
    QPalette p = w->palette();
    const QPalette app = QApplication::palette();
    for (auto g : {QPalette::Active, QPalette::Inactive, QPalette::Disabled})
        p.setColor(g, QPalette::Window, app.color(QPalette::Active, QPalette::Base));
    if (w->palette().color(QPalette::Window) != p.color(QPalette::Window))
        w->setPalette(p);
}

QFont semiBold(QFont f)
{
    if (f.weight() < QFont::DemiBold)
        f.setWeight(QFont::DemiBold);
    return f;
}

QFont fontFrom(const QString &name)         // "Inter 10", as GTK writes it
{
    const int cut = name.lastIndexOf(QLatin1Char(' '));
    bool ok = false;
    const qreal size = name.mid(cut + 1).toDouble(&ok);
    QFont f(ok ? name.left(cut) : name);
    if (ok && size > 0)
        f.setPointSizeF(size);
    return f;
}

constexpr char CARD[] = "_kite_card";

#if QT_VERSION < QT_VERSION_CHECK(6, 0, 0)
// Qt 5 sizes and draws a combo box's rows with its old item delegate, which
// asks no style for their height; Qt 6 uses this kind by itself
class ComboRows : public QStyledItemDelegate
{
public:
    using QStyledItemDelegate::QStyledItemDelegate;
    static bool separator(const QModelIndex &i)     // QComboBox::insertSeparator's mark
    {
        return i.data(Qt::AccessibleDescriptionRole).toString() == QLatin1String("separator");
    }
    QSize sizeHint(const QStyleOptionViewItem &o, const QModelIndex &i) const override
    {
        return separator(i) ? QSize(10, 9) : QStyledItemDelegate::sizeHint(o, i).expandedTo(QSize(0, 30));
    }
    void paint(QPainter *p, const QStyleOptionViewItem &o, const QModelIndex &i) const override
    {
        if (separator(i))
            p->fillRect(QRect(o.rect.left() + 4, o.rect.center().y(), o.rect.width() - 8, 1),
                        alpha(o.palette.color(QPalette::Text), 0.12));
        else
            QStyledItemDelegate::paint(p, o, i);
    }
};
#endif

}

KiteStyle::KiteStyle()
    : QProxyStyle(QStringLiteral("fusion"))
    , colours(KiteColours::read())
{
    setObjectName(QStringLiteral("kite"));
    // the icon engine (kiteicon.cpp), before the app asks for its first icon
    QCoreApplication::addLibraryPath(QStringLiteral(KITE_ICON_PATH));
    clock.start();
}

QPalette KiteStyle::standardPalette() const
{
    return colours.palette();
}

// Qt hands palettes over in three cases, told apart by what is set in them:
// * the one an app starts with: KiteOS's takes its place;
// * the platform theme's palettes for kinds of widgets (Qt 6's GTK theme
//   gives every text field the window's grey): they have the starting one's
//   colours, and are taken away (kinds());
// * a palette an app made for a kind of widget: left alone.
// An app's own palette for everything is laid over ours by Qt itself.
void KiteStyle::polish(QPalette &palette)
{
    if (settingKinds)
        return;
#if QT_VERSION >= QT_VERSION_CHECK(6, 0, 0)
    if (palette.resolveMask() != 0) {
        if (fromTheme(palette) && qApp && !kindsDue) {
            kindsDue = true;
            QTimer::singleShot(0, this, [this] { refresh(); });
        }
        return;
    }
    themeWindow = palette.color(QPalette::Window);
    themeText = palette.color(QPalette::WindowText);
#else
    // Qt 5 asks no style for the palette it starts with: Fusion's, as it is
    const QPalette fusion = QProxyStyle::standardPalette();
    if (palette.color(QPalette::Window) != fusion.color(QPalette::Window)
        || palette.color(QPalette::Highlight) != fusion.color(QPalette::Highlight))
        return;
#endif
    colours = KiteColours::read();
    palette = colours.palette();
}

bool KiteStyle::fromTheme(const QPalette &palette) const
{
#if QT_VERSION >= QT_VERSION_CHECK(6, 0, 0)
    return themeWindow.isValid() && qPopulationCount(quint64(palette.resolveMask())) > 30
        && palette.color(QPalette::Window) == themeWindow && palette.color(QPalette::WindowText) == themeText;
#else
    Q_UNUSED(palette)
    return false;
#endif
}

// The kinds of widgets whose colours differ from the app's: none of the
// platform theme's, and soft chosen rows in lists
void KiteStyle::kinds()
{
    kindsDue = false;
    settingKinds = true;
    for (const char *kind : {"QToolButton", "QAbstractButton", "QPushButton", "QCheckBox", "QRadioButton", "QHeaderView",
                             "QAbstractItemView", "QMessageBoxLabel", "QTabBar", "QLabel", "QGroupBox", "QMenu",
                             "QMenuBar", "QTextEdit", "QTextControl", "QLineEdit", "QWidgetLineControl", "QComboBox",
                             "QComboMenuItem", "QComboLineEdit", "QAbstractSpinBox", "QTipLabel"}) {
        if (fromTheme(QApplication::palette(kind)))
            QApplication::setPalette(QPalette(), kind);
    }
    const QPalette now = QApplication::palette();
    QPalette rows;
    for (auto g : {QPalette::Active, QPalette::Inactive}) {
        rows.setColor(g, QPalette::Highlight, softAccent(now));
        rows.setColor(g, QPalette::HighlightedText, now.color(QPalette::Active, QPalette::Text));
    }
    QApplication::setPalette(rows, "QAbstractItemView");
    settingKinds = false;
}

// After a change of colours, once Qt has handed all its palettes round (it
// does so in steps, and draws in between): what was worked out from them
void KiteStyle::refresh()
{
    kinds();
    const auto all = QApplication::allWidgets();
    for (QWidget *w : all) {
        if (w->property(CARD).toBool())
            tintCard(w);
        // a label's links keep the colour they were first laid out in
        if (auto *l = qobject_cast<QLabel *>(w)) {
            const QString text = l->text();
            if (text.contains(QLatin1String("<a "), Qt::CaseInsensitive)) {
                l->setText(QString());
                l->setText(text);
            }
        }
        w->update();
    }
}

void KiteStyle::polish(QApplication *app)
{
    QProxyStyle::polish(app);
#if QT_VERSION >= QT_VERSION_CHECK(6, 0, 0)
    const bool own = QApplication::font().resolveMask();
#else
    const bool own = QApplication::font().resolve();
#endif
    // (or the one this style set before a change of the text size)
    static QFont ours;
    if ((!own || QApplication::font() == ours) && !colours.font.isEmpty()) {
        ours = fontFrom(colours.font);
        QApplication::setFont(ours);
        ours = QApplication::font();
    }
    // KiteOS's icons, through the theme that has them under the names Qt apps
    // use (icons.py); another icon theme chosen in Settings is left as it is
    if (QIcon::themeName().isEmpty() || QIcon::themeName() == QLatin1String("hicolor") || QIcon::themeName() == colours.icons) {
        const bool ours = colours.icons.isEmpty() || colours.icons == QLatin1String("KiteOS");
        QIcon::setThemeName(ours ? QStringLiteral("KiteOS-Qt") : colours.icons);
    }
    if (QIcon::fallbackThemeName().isEmpty())
        QIcon::setFallbackThemeName(QStringLiteral("Adwaita"));

    kinds();
    QPalette tip = QApplication::palette();
    tip.setColor(QPalette::Window, colours.raised);
    tip.setColor(QPalette::WindowText, colours.text);
    QToolTip::setPalette(tip);
    QFont small = QApplication::font();
    if (small.pointSizeF() > 8)
        small.setPointSizeF(small.pointSizeF() * 0.9);
    QToolTip::setFont(small);

    app->installEventFilter(this);
    watch();
}

// kite-accent writes the colours anew when the accent or the mode changes: a
// file watch (inotify), nothing that runs meanwhile
void KiteStyle::watch()
{
    if (!watcher) {
        watcher = new QFileSystemWatcher(this);
        connect(watcher, &QFileSystemWatcher::fileChanged, this,
                [this] { QTimer::singleShot(120, this, [this] { coloursChanged(); }); });
    }
    if (watcher->files().isEmpty())
        watcher->addPath(KiteColours::path());
}

void KiteStyle::coloursChanged()
{
    watch();                                // the file was replaced: watch the new one
    const KiteColours now = KiteColours::read();
    if (now == colours)
        return;
    // a new style of the same kind: Qt then works out the palette again and
    // polishes every window (this one is deleted by it)
    auto *next = new KiteStyle;
    QApplication::setStyle(next);
    QTimer::singleShot(60, next, [next] { next->refresh(); });
}

void KiteStyle::polish(QWidget *w)
{
    QProxyStyle::polish(w);
    // Qt makes an ordinary window of a pop-up that no click or key opened
    // (Wayland allows only those to be pop-ups): without this the compositor
    // would give such a menu a title bar (kite-decor, undecided_t)
    if (w->isWindow() && !w->windowHandle()
        && (w->windowType() == Qt::Popup || w->windowType() == Qt::ToolTip || w->windowType() == Qt::SplashScreen))
        w->overrideWindowFlags(w->windowFlags() | Qt::FramelessWindowHint);
    if (qobject_cast<QMenu *>(w) || isComboPopup(w) || w->inherits("QTipLabel")) {
        // round corners need a window with an alpha channel, asked for
        // before it is made
        if (!w->testAttribute(Qt::WA_WState_Created) || !w->windowHandle())
            w->setAttribute(Qt::WA_TranslucentBackground);
        if (isComboPopup(w))
            w->setContentsMargins(4, 4, 4, 4);
    }
#if QT_VERSION < QT_VERSION_CHECK(6, 0, 0)
    if (auto *c = qobject_cast<QComboBox *>(w)) {
        QAbstractItemView *v = c->view();
        if (v && v->itemDelegate() && v->itemDelegate()->inherits("QComboBoxDelegate"))
            v->setItemDelegate(new ComboRows(v));
    }
#endif
    if (qobject_cast<QScrollBar *>(w)) {
        w->setAttribute(Qt::WA_OpaquePaintEvent, false);
        w->setAttribute(Qt::WA_Hover);
    }
    if (qobject_cast<QPushButton *>(w) || qobject_cast<QComboBox *>(w) || qobject_cast<QAbstractSpinBox *>(w)
        || qobject_cast<QLineEdit *>(w) || qobject_cast<QTabBar *>(w) || w->inherits("QHeaderView")
        || w->inherits("QAbstractSlider") || w->inherits("QAbstractButton"))
        w->setAttribute(Qt::WA_Hover);
    if (isCard(w) && !w->testAttribute(Qt::WA_StyleSheet)) {
        w->setProperty(CARD, true);
        tintCard(w);
    }
}

void KiteStyle::unpolish(QWidget *w)
{
    if (qobject_cast<QScrollBar *>(w))
        w->setAttribute(Qt::WA_OpaquePaintEvent);
    if (w->property(CARD).toBool()) {
        w->setProperty(CARD, QVariant());
        w->setPalette(QPalette());
    }
    QProxyStyle::unpolish(w);
}

bool KiteStyle::eventFilter(QObject *object, QEvent *event)
{
    switch (event->type()) {
    case QEvent::ApplicationPaletteChange:
        if (object->isWidgetType() && object->property(CARD).toBool())
            tintCard(static_cast<QWidget *>(object));
        break;
    case QEvent::KeyPress:
    case QEvent::KeyRelease:
        // the underlined letters show while Alt is held, as everywhere in KiteOS
        if (static_cast<QKeyEvent *>(event)->key() == Qt::Key_Alt) {
            const bool now = event->type() == QEvent::KeyPress;
            if (now != altDown) {
                altDown = now;
                if (QWidget *a = QApplication::activeWindow())
                    a->update();
            }
        }
        break;
    case QEvent::ApplicationDeactivate:
        altDown = false;
        break;
    default:
        break;
    }
    return QProxyStyle::eventFilter(object, event);
}

// ---------------------------------------------------------------- parts --

void KiteStyle::drawPrimitive(PrimitiveElement pe, const QStyleOption *o, QPainter *p, const QWidget *w) const
{
    const Look s(o);
    const QRectF r(o->rect);
    switch (pe) {
    case PE_PanelButtonCommand: {
        bool isDefault = false, flat = false;
        if (const auto *b = qstyleoption_cast<const QStyleOptionButton *>(o)) {
            isDefault = b->features & QStyleOptionButton::DefaultButton;
            flat = b->features & QStyleOptionButton::Flat;
        }
        drawButton(p, r, s, isDefault, flat);
        return;
    }
    case PE_PanelButtonTool: {
        const bool flat = o->state & State_AutoRaise;
        drawButton(p, r, s, false, flat);
        return;
    }
    case PE_FrameDefaultButton:
    case PE_FrameStatusBarItem:
    case PE_PanelMenuBar:
    case PE_FrameMenu:
    case PE_PanelToolBar:
    case PE_PanelScrollAreaCorner:
    case PE_IndicatorTabTear:
        return;
    case PE_FrameFocusRect:
        if (s.keyFocus)
            lineRound(p, r, S, s.accent, qobject_cast<const QAbstractItemView *>(w) ? 1 : 2);
        return;
    case PE_PanelLineEdit: {
        if (w && (qobject_cast<const QComboBox *>(w->parentWidget())
                  || qobject_cast<const QAbstractSpinBox *>(w->parentWidget())))
            return;
        const auto *f = qstyleoption_cast<const QStyleOptionFrame *>(o);
        if (f && f->lineWidth <= 0) {
            p->fillRect(o->rect, o->palette.brush(QPalette::Base));
            return;
        }
        drawField(p, r, s, s.focus);
        return;
    }
    case PE_FrameLineEdit:
        drawFieldLine(p, r, s, s.focus);
        return;
    case PE_Frame: {
        if (isComboPopup(w)) {
            proxy()->drawPrimitive(PE_PanelMenu, o, p, w);
            return;
        }
        if (const auto *a = qobject_cast<const QAbstractScrollArea *>(w)) {
            // fill behind the view, so its corners are the frame's
            const QWidget *v = a->viewport();
            if (v && v->backgroundRole() != QPalette::Window && v->backgroundRole() != QPalette::NoRole)
                fillRound(p, r, S, v->palette().color(v->backgroundRole()));
            const bool focus = s.focus && s.enabled && !qobject_cast<const QAbstractItemView *>(w)
                && (a->inherits("QTextEdit") || a->inherits("QPlainTextEdit"));
            drawFieldLine(p, r, s, focus);
            return;
        }
        lineRound(p, r, S, s.line());
        return;
    }
    case PE_FrameGroupBox:
        if (const auto *f = qstyleoption_cast<const QStyleOptionFrame *>(o)) {
            if (f->features & QStyleOptionFrame::Flat) {
                p->fillRect(QRectF(r.left(), r.top(), r.width(), 1), s.line());
                return;
            }
        }
        fillRound(p, r, PANEL, s.base);
        lineRound(p, r, PANEL, s.line());
        return;
    case PE_FrameTabWidget: {
        fillRound(p, r, PANEL, QApplication::palette(w).color(QPalette::Active, QPalette::Base));
        lineRound(p, r, PANEL, s.line());
        return;
    }
    case PE_FrameTabBarBase:
        if (const auto *t = qstyleoption_cast<const QStyleOptionTabBarBase *>(o)) {
            const bool side = t->shape == QTabBar::RoundedEast || t->shape == QTabBar::RoundedWest
                || t->shape == QTabBar::TriangularEast || t->shape == QTabBar::TriangularWest;
            p->fillRect(side ? QRect(o->rect.left(), o->rect.top(), 1, o->rect.height())
                             : QRect(o->rect.left(), o->rect.top(), o->rect.width(), 1), s.line());
        }
        return;
    case PE_PanelMenu: {
        // an opaque line: it lies on the window's outer edge, where a
        // see-through one picks up what is behind while the menu fades in
        const QColor raised = o->palette.color(QPalette::Active, QPalette::ToolTipBase);
        const QColor fill = isDark(o->palette) == colours.dark ? raised : s.base;
        fillRound(p, r, PANEL, fill);
        lineRound(p, r, PANEL, mix(fill, s.text, strong() ? 1 : 0.14));
        return;
    }
    case PE_PanelTipLabel: {
        const QColor fill = o->palette.color(QPalette::Active, QPalette::ToolTipBase);
        fillRound(p, r, M, fill);
        lineRound(p, r, M, mix(fill, o->palette.color(QPalette::Active, QPalette::ToolTipText), strong() ? 1 : 0.14));
        return;
    }
    case PE_IndicatorCheckBox:
    case PE_IndicatorItemViewItemCheck:
        drawCheck(p, r, s, (o->state & State_NoChange) ? Qt::PartiallyChecked
                  : (o->state & State_On) ? Qt::Checked : Qt::Unchecked);
        return;
    case PE_IndicatorRadioButton:
        drawRadio(p, r, s);
        return;
    case PE_IndicatorArrowDown:
    case PE_IndicatorArrowUp:
    case PE_IndicatorArrowLeft:
    case PE_IndicatorArrowRight: {
        const Glyph g = pe == PE_IndicatorArrowDown ? ChevronDown : pe == PE_IndicatorArrowUp ? ChevronUp
            : pe == PE_IndicatorArrowLeft ? ChevronLeft : ChevronRight;
        drawChevron(p, g, o->rect, alpha(s.text, 0.75));
        return;
    }
    case PE_IndicatorHeaderArrow:
        if (const auto *h = qstyleoption_cast<const QStyleOptionHeader *>(o)) {
            if (h->sortIndicator != QStyleOptionHeader::None)
                drawChevron(p, h->sortIndicator == QStyleOptionHeader::SortUp ? ChevronUp : ChevronDown, o->rect,
                            alpha(s.text, 0.6), 10);
        }
        return;
    case PE_IndicatorButtonDropDown: {
        // the menu half of a split button
        if (s.hover || s.down || !(o->state & State_AutoRaise))
            p->fillRect(QRectF(r.left(), r.top() + 6, 1, r.height() - 12), alpha(s.text, 0.16));
        return;
    }
    case PE_IndicatorBranch:
        if (o->state & State_Children)
            drawChevron(p, (o->state & State_Open) ? ChevronDown
                        : (o->direction == Qt::RightToLeft ? ChevronLeft : ChevronRight), o->rect, alpha(s.text, 0.6), 11);
        return;
    case PE_PanelItemViewRow:
        if (const auto *v = qstyleoption_cast<const QStyleOptionViewItem *>(o)) {
            if (v->features & QStyleOptionViewItem::Alternate)
                p->fillRect(o->rect, o->palette.brush(QPalette::AlternateBase));
            // a tree's chosen row from its edge, the branches' part too
            if (o->state & State_Selected)
                p->fillRect(o->rect, o->palette.color(s.enabled ? QPalette::Active : QPalette::Disabled, QPalette::Highlight));
        }
        return;
    case PE_PanelItemViewItem: {
        const auto *v = qstyleoption_cast<const QStyleOptionViewItem *>(o);
        if (v && v->backgroundBrush.style() != Qt::NoBrush) {
            const QPointF keep = p->brushOrigin();
            p->setBrushOrigin(o->rect.topLeft());
            p->fillRect(o->rect, v->backgroundBrush);
            p->setBrushOrigin(keep);
        }
        const bool chosen = o->state & State_Selected;
        if (!chosen && !s.hover)
            return;
        QColor c = chosen ? o->palette.color(s.enabled ? QPalette::Active : QPalette::Disabled, QPalette::Highlight)
                          : alpha(s.text, 0.05);
        if (chosen && s.hover)
            c = mix(c, s.text, 0.04);
        const bool rows = qobject_cast<const QTreeView *>(w) || qobject_cast<const QTableView *>(w) || !w;
        if (rows)
            p->fillRect(o->rect, c);
        else
            fillRound(p, r, S, c);
        return;
    }
    case PE_IndicatorTabClose: {
        if (s.hover || s.down)
            fillRound(p, r, 3, alpha(s.text, s.down ? 0.16 : 0.10));
        const qreal side = 8;
        glyph(p, Cross, QRectF(r.center().x() - side / 2, r.center().y() - side / 2, side, side),
              alpha(s.text, s.hover || s.down || (o->state & State_Selected) ? 0.85 : 0.5), 1.1);
        return;
    }
    case PE_IndicatorToolBarSeparator: {
        const QColor c = alpha(s.text, 0.14);
        if (o->state & State_Horizontal)
            p->fillRect(QRect(o->rect.center().x(), o->rect.top() + 5, 1, o->rect.height() - 10), c);
        else
            p->fillRect(QRect(o->rect.left() + 5, o->rect.center().y(), o->rect.width() - 10, 1), c);
        return;
    }
    case PE_IndicatorToolBarHandle: {
        const QPointF m = r.center();
        const bool h = o->state & State_Horizontal;
        const qreal len = qMin<qreal>(16, (h ? r.height() : r.width()) - 8);
        if (len > 4)
            fillRound(p, h ? QRectF(m.x() - 1, m.y() - len / 2, 2, len) : QRectF(m.x() - len / 2, m.y() - 1, len, 2), 1,
                      alpha(s.text, 0.22));
        return;
    }
    case PE_IndicatorItemViewItemDrop:
        if (o->rect.height() <= 2)
            p->fillRect(QRect(o->rect.left(), o->rect.top(), o->rect.width(), 2), s.accent);
        else
            lineRound(p, r, S, s.accent, 2);
        return;
    case PE_FrameDockWidget:
        lineRound(p, r, S, s.line());
        return;
    default:
        QProxyStyle::drawPrimitive(pe, o, p, w);
    }
}

// --------------------------------------------------------------- controls --

bool KiteStyle::drawMenuItem(const QStyleOption *o, QPainter *p, const QWidget *w) const
{
    const auto *m = qstyleoption_cast<const QStyleOptionMenuItem *>(o);
    if (!m)
        return false;
    const Look s(o);
    const QColor text = o->palette.color(s.enabled ? QPalette::Active : QPalette::Disabled, QPalette::WindowText);
    const QRect r = o->rect;
    const bool rtl = o->direction == Qt::RightToLeft;
    const auto visual = [&](const QRect &q) { return visualRect(o->direction, r, q); };

    if (m->menuItemType == QStyleOptionMenuItem::Separator) {
        int left = r.left() + 6;
        if (!m->text.isEmpty()) {
            p->save();
            QFont f = m->font;
            f.setPointSizeF(qMax(7.0, f.pointSizeF() * 0.9));
            p->setFont(semiBold(f));
            const QRect t = r.adjusted(10, 0, -10, 0);
            p->setPen(alpha(text, 0.62));
            p->drawText(visual(t), (rtl ? Qt::AlignRight : Qt::AlignLeft) | Qt::AlignVCenter | Qt::TextSingleLine, m->text);
            left += QFontMetrics(p->font()).horizontalAdvance(m->text) + 12;
            p->restore();
        }
        p->fillRect(visual(QRect(left, r.center().y(), r.right() - 6 - left + 1, 1)), alpha(text, 0.12));
        return true;
    }
    if ((o->state & State_Selected) && s.enabled)
        fillRound(p, r, S, alpha(text, s.down ? 0.12 : 0.08));

    int x = r.left() + 10;
    if (m->menuHasCheckableItems || m->checkType != QStyleOptionMenuItem::NotCheckable) {
        // as in Files: an accent tick or dot, nothing for what is off
        const QRect c = visual(QRect(x - 2, r.center().y() - 7, 16, 16));
        if (m->checkType != QStyleOptionMenuItem::NotCheckable && m->checked) {
            const QColor a = s.enabled ? s.accent : alpha(s.accent, 0.45);
            if (m->checkType == QStyleOptionMenuItem::Exclusive)
                glyph(p, Dot, QRectF(c.center().x() - 2, c.center().y() - 2, 6, 6), a);
            else
                glyph(p, Tick, QRectF(c).adjusted(1, 1, -1, -1), a, 1.8);
        }
        x += 20;
    }
    if (m->maxIconWidth > 0) {
        if (!m->icon.isNull()) {
            const int side = proxy()->pixelMetric(PM_SmallIconSize, o, w);
            const QRect i = visual(QRect(x, r.center().y() - side / 2, side, side));
            m->icon.paint(p, i, Qt::AlignCenter, s.enabled ? QIcon::Normal : QIcon::Disabled,
                          m->checked ? QIcon::On : QIcon::Off);
        }
        x += 16 + 8;
    }
    const int tab = m->text.indexOf(QLatin1Char('\t'));
    const QString label = tab < 0 ? m->text : m->text.left(tab);
    const bool sub = m->menuItemType == QStyleOptionMenuItem::SubMenu;
    const QRect area(x, r.top(), r.right() - 10 - x - (sub ? 16 : 0), r.height());
    p->save();
    QFont f = m->font;
    if (m->menuItemType == QStyleOptionMenuItem::DefaultItem)
        f = semiBold(f);
    p->setFont(f);
    p->setPen(text);
    int flags = Qt::AlignVCenter | Qt::TextSingleLine | Qt::TextDontClip
        | (proxy()->styleHint(SH_UnderlineShortcut, o, w) ? Qt::TextShowMnemonic : Qt::TextHideMnemonic);
    p->drawText(visual(area), flags | (rtl ? Qt::AlignRight : Qt::AlignLeft), label);
    if (tab >= 0) {
        p->setPen(alpha(text, strong() ? 1 : 0.62));
        p->drawText(visual(area), flags | (rtl ? Qt::AlignLeft : Qt::AlignRight), m->text.mid(tab + 1));
    }
    p->restore();
    if (sub)
        drawChevron(p, rtl ? ChevronLeft : ChevronRight, visual(QRect(r.right() - 10 - 10, r.top(), 12, r.height())),
                    alpha(text, 0.6), 11);
    return true;
}

void KiteStyle::drawProgress(const QStyleOption *o, QPainter *p, const QWidget *w) const
{
    const auto *b = qstyleoption_cast<const QStyleOptionProgressBar *>(o);
    if (!b)
        return;
    const Look s(o);
    const bool horizontal = o->state & State_Horizontal;
    const bool busy = b->minimum == 0 && b->maximum == 0;
    const double done = busy || b->maximum <= b->minimum ? 0
        : qBound(0.0, (double(b->progress) - b->minimum) / (double(b->maximum) - b->minimum), 1.0);
    const QColor track = alpha(s.text, 0.14), accent = s.enabled ? s.accent : alpha(s.text, 0.3);
    QRectF r(o->rect);
    const bool rtl = o->direction == Qt::RightToLeft;

    if (horizontal && b->textVisible && !b->text.isEmpty() && !busy) {
        // the words beside the thin bar, with room kept for the widest
        // number; long ones over a tall soft bar
        const int wide = qMax(b->fontMetrics.horizontalAdvance(b->text), b->fontMetrics.horizontalAdvance(QStringLiteral("100%")));
        if (wide + 10 > r.width() * 0.45) {
            fillRound(p, r, S, alpha(s.text, 0.07));
            if (done > 0) {
                p->save();
                QPainterPath clip;
                clip.addRoundedRect(r, S, S);
                p->setClipPath(clip, Qt::IntersectClip);
                const qreal len = r.width() * done;
                p->fillRect(QRectF(rtl != b->invertedAppearance ? r.right() - len : r.left(), r.top(), len, r.height()),
                            alpha(accent, 0.30));
                p->restore();
            }
            p->setPen(s.text);
            p->drawText(r, Qt::AlignCenter | Qt::TextSingleLine, b->fontMetrics.elidedText(b->text, Qt::ElideRight, int(r.width()) - 6));
            return;
        }
        const QRectF t(rtl ? r.left() : r.right() - wide, r.top(), wide, r.height());
        p->setPen(s.text);
        p->drawText(t, Qt::AlignVCenter | Qt::TextSingleLine | (rtl ? Qt::AlignLeft : Qt::AlignRight), b->text);
        r.adjust(rtl ? wide + 10 : 0, 0, rtl ? 0 : -wide - 10, 0);
    }
    constexpr qreal T = 6;
    const qreal thick = qMin(T, horizontal ? r.height() : r.width());
    const QRectF bar = horizontal ? QRectF(r.left(), r.center().y() - thick / 2, r.width(), thick)
                                  : QRectF(r.center().x() - thick / 2, r.top(), thick, r.height());
    fillRound(p, bar, thick / 2, track);
    const qreal full = horizontal ? bar.width() : bar.height();
    qreal from = 0, len = full * done;
    if (busy) {
        len = qMax<qreal>(full * 0.28, 24);
        const qreal turn = (clock.elapsed() % 1800) / 1800.0;
        from = -len + (full + len) * turn;
        // the next picture: asked for only when this one was drawn, so a bar
        // nobody can see costs nothing; slower in Battery saver
        if (w)
            QTimer::singleShot(saving() ? 125 : 33, w, [bar = QPointer<QWidget>(const_cast<QWidget *>(w))] {
                if (bar)
                    bar->update();
            });
    }
    if (len <= 0)
        return;
    const bool back = horizontal ? (rtl != b->invertedAppearance) : !b->invertedAppearance;
    if (back)
        from = full - from - len;
    p->save();
    QPainterPath clip;
    clip.addRoundedRect(bar, thick / 2, thick / 2);
    p->setClipPath(clip, Qt::IntersectClip);
    fillRound(p, horizontal ? QRectF(bar.left() + from, bar.top(), len, thick) : QRectF(bar.left(), bar.top() + from, thick, len),
              thick / 2, accent);
    p->restore();
}

void KiteStyle::drawTab(const QStyleOption *o, QPainter *p, const QWidget *w) const
{
    const auto *t = qstyleoption_cast<const QStyleOptionTab *>(o);
    if (!t)
        return;
    const Look s(o);
    const bool chosen = o->state & State_Selected;
    Qt::Edge page = Qt::BottomEdge;
    switch (t->shape) {
    case QTabBar::RoundedSouth: case QTabBar::TriangularSouth: page = Qt::TopEdge; break;
    case QTabBar::RoundedWest: case QTabBar::TriangularWest: page = Qt::RightEdge; break;
    case QTabBar::RoundedEast: case QTabBar::TriangularEast: page = Qt::LeftEdge; break;
    default: break;
    }
    QRectF r(o->rect);
    if (!chosen) {
        if (s.hover)
            fillRound(p, r.adjusted(2, 3, -2, -3), S, alpha(s.text, 0.06));
        return;
    }
    const QColor surface = QApplication::palette(w).color(QPalette::Active, QPalette::Base);
    const QPainterPath shape = tabShape(r, PANEL, page);
    p->save();
    p->setRenderHint(QPainter::Antialiasing);
    p->fillPath(shape, surface);
    // the hair line round three sides: the fourth is open to the page
    p->setClipRect(r);
    QRectF big = r;
    if (page == Qt::BottomEdge) big.setBottom(r.bottom() + 20);
    if (page == Qt::TopEdge) big.setTop(r.top() - 20);
    if (page == Qt::RightEdge) big.setRight(r.right() + 20);
    if (page == Qt::LeftEdge) big.setLeft(r.left() - 20);
    lineRound(p, big, PANEL, s.line());
    p->restore();
}

void KiteStyle::drawControl(ControlElement ce, const QStyleOption *o, QPainter *p, const QWidget *w) const
{
    const Look s(o);
    switch (ce) {
    case CE_PushButtonLabel:
        if (const auto *b = qstyleoption_cast<const QStyleOptionButton *>(o)) {
            QStyleOptionButton c = *b;
            if ((b->features & QStyleOptionButton::DefaultButton) && !(b->features & QStyleOptionButton::Flat) && s.enabled)
                c.palette.setColor(QPalette::ButtonText, s.onAccent);
            p->save();
            QFont f = p->font();
            if (f.weight() < QFont::Medium)
                f.setWeight(QFont::Medium);
            p->setFont(f);
            QProxyStyle::drawControl(ce, &c, p, w);
            p->restore();
            return;
        }
        break;
    case CE_MenuItem:
        if (drawMenuItem(o, p, w))
            return;
        break;
    case CE_MenuEmptyArea:
    case CE_MenuBarEmptyArea:
    case CE_MenuHMargin:
    case CE_MenuVMargin:
    case CE_ToolBar:
    case CE_SizeGrip:
        return;
    case CE_MenuScroller:
        drawChevron(p, (o->state & State_DownArrow) ? ChevronDown : ChevronUp, o->rect, alpha(s.text, 0.6));
        return;
    case CE_MenuBarItem:
        if (const auto *m = qstyleoption_cast<const QStyleOptionMenuItem *>(o)) {
            if ((o->state & State_Selected) && s.enabled)
                fillRound(p, QRectF(o->rect).adjusted(1, 2, -1, -2), S, alpha(s.text, (o->state & State_Sunken) ? 0.12 : 0.07));
            const int flags = Qt::AlignCenter | Qt::TextSingleLine | Qt::TextDontClip
                | (proxy()->styleHint(SH_UnderlineShortcut, o, w) ? Qt::TextShowMnemonic : Qt::TextHideMnemonic);
            if (m->text.isEmpty() && !m->icon.isNull()) {
                const int side = proxy()->pixelMetric(PM_SmallIconSize, o, w);
                m->icon.paint(p, alignedRect(o->direction, Qt::AlignCenter, QSize(side, side), o->rect));
            } else {
                proxy()->drawItemText(p, o->rect, flags, m->palette, s.enabled, m->text, QPalette::WindowText);
            }
            return;
        }
        break;
    case CE_ProgressBar:
        drawProgress(o, p, w);
        return;
    case CE_TabBarTabShape:
        drawTab(o, p, w);
        return;
    case CE_HeaderSection:
    case CE_HeaderEmptyArea: {
        const auto *h = qstyleoption_cast<const QStyleOptionHeader *>(o);
        const QColor base = o->palette.color(QPalette::Base);
        p->fillRect(o->rect, base);
        if (ce == CE_HeaderSection && (s.hover || s.down))
            p->fillRect(o->rect, alpha(s.text, s.down ? 0.10 : 0.05));
        const QRect r = o->rect;
        p->fillRect(QRect(r.left(), r.bottom(), r.width(), 1), s.line());
        if (ce == CE_HeaderSection && h) {
            const bool last = h->position == QStyleOptionHeader::End || h->position == QStyleOptionHeader::OnlyOneSection;
            if (h->orientation == Qt::Vertical)
                p->fillRect(QRect(r.right(), r.top(), 1, r.height()), s.line());
            else if (!last)
                p->fillRect(QRect(o->direction == Qt::RightToLeft ? r.left() : r.right(), r.top() + 6, 1, r.height() - 12), s.line());
        }
        return;
    }
    case CE_HeaderLabel:
        if (const auto *h = qstyleoption_cast<const QStyleOptionHeader *>(o)) {
            QStyleOptionHeader c = *h;
            c.palette.setColor(QPalette::ButtonText, s.hover || s.down ? s.text : s.muted(0.68));
            c.state &= ~State_On;           // not bold for the chosen cell's column
            QProxyStyle::drawControl(ce, &c, p, w);
            return;
        }
        break;
    case CE_ShapedFrame:
        if (const auto *f = qstyleoption_cast<const QStyleOptionFrame *>(o)) {
            const QColor c = s.line();
            switch (f->frameShape) {
            case QFrame::HLine:
                p->fillRect(QRect(o->rect.left(), o->rect.center().y(), o->rect.width(), 1), c);
                return;
            case QFrame::VLine:
                p->fillRect(QRect(o->rect.center().x(), o->rect.top(), 1, o->rect.height()), c);
                return;
            case QFrame::Box:
            case QFrame::Panel:
            case QFrame::WinPanel:
                if (f->lineWidth > 0)
                    proxy()->drawPrimitive(PE_Frame, o, p, w);
                return;
            default:
                break;
            }
        }
        break;
    case CE_Splitter: {
        const bool h = o->state & State_Horizontal;         // the panes stand side by side
        const QColor c = s.hover || s.down ? alpha(s.accent, 0.8) : s.line();
        if (h)
            p->fillRect(QRect(o->rect.center().x(), o->rect.top(), 1, o->rect.height()), c);
        else
            p->fillRect(QRect(o->rect.left(), o->rect.center().y(), o->rect.width(), 1), c);
        return;
    }
    case CE_RubberBand:
        fillRound(p, QRectF(o->rect), 3, alpha(s.accent, 0.14));
        lineRound(p, QRectF(o->rect), 3, alpha(s.accent, 0.8));
        return;
    case CE_DockWidgetTitle:
        if (const auto *d = qstyleoption_cast<const QStyleOptionDockWidget *>(o)) {
            if (!d->verticalTitleBar) {
                const QRect t = proxy()->subElementRect(SE_DockWidgetTitleBarText, o, w);
                p->save();
                p->setFont(semiBold(p->font()));
                proxy()->drawItemText(p, t.adjusted(4, 0, 0, 0), Qt::AlignLeft | Qt::AlignVCenter | Qt::TextShowMnemonic, o->palette,
                                      s.enabled, p->fontMetrics().elidedText(d->title, Qt::ElideRight, t.width() - 4),
                                      QPalette::WindowText);
                p->restore();
                return;
            }
        }
        break;
    case CE_ComboBoxLabel:
        if (const auto *c = qstyleoption_cast<const QStyleOptionComboBox *>(o)) {
            if (!c->editable) {
                QStyleOptionComboBox copy = *c;
                p->save();
                QFont f = p->font();
                if (f.weight() < QFont::Medium)
                    f.setWeight(QFont::Medium);
                p->setFont(f);
                QProxyStyle::drawControl(ce, &copy, p, w);
                p->restore();
                return;
            }
        }
        break;
    default:
        break;
    }
    QProxyStyle::drawControl(ce, o, p, w);
}

// -------------------------------------------------------- complex controls --

void KiteStyle::drawComplexControl(ComplexControl cc, const QStyleOptionComplex *o, QPainter *p,
                                   const QWidget *w) const
{
    Look s(o);
    switch (cc) {
    case CC_ComboBox:
        if (const auto *c = qstyleoption_cast<const QStyleOptionComboBox *>(o)) {
            const QRectF r(o->rect);
            if (c->editable) {
                if (c->frame)
                    drawField(p, r, s, s.focus);
                else
                    p->fillRect(o->rect, o->palette.brush(QPalette::Base));
            } else {
                s.on = false;
                drawButton(p, r, s, false, !c->frame);
            }
            if (c->subControls & SC_ComboBoxArrow)
                drawChevron(p, ChevronDown, proxy()->subControlRect(CC_ComboBox, o, SC_ComboBoxArrow, w), alpha(s.text, 0.75));
            return;
        }
        break;
    case CC_SpinBox:
        if (const auto *b = qstyleoption_cast<const QStyleOptionSpinBox *>(o)) {
            if (b->frame)
                drawField(p, QRectF(o->rect), s, s.focus);
            else
                p->fillRect(o->rect, o->palette.brush(QPalette::Base));
            if (b->buttonSymbols == QAbstractSpinBox::NoButtons)
                return;
            const QRect up = proxy()->subControlRect(CC_SpinBox, o, SC_SpinBoxUp, w);
            const QRect down = proxy()->subControlRect(CC_SpinBox, o, SC_SpinBoxDown, w);
            const bool beside = up.top() == down.top();
            const bool numbers = beside && !qobject_cast<const QDateTimeEdit *>(w);
            const auto part = [&](const QRect &r, SubControl sc, QAbstractSpinBox::StepEnabledFlag step, Glyph g) {
                const bool can = s.enabled && (b->stepEnabled & step), here = can && (o->activeSubControls == sc);
                if (here && s.hover)
                    fillRound(p, QRectF(r).adjusted(1, beside ? 3 : 1, -1, beside ? -3 : 0), 3,
                              alpha(s.text, s.down ? 0.14 : 0.08));
                drawChevron(p, g, r, alpha(s.text, can ? 0.7 : 0.3), beside ? 11 : 9);
            };
            part(up, SC_SpinBoxUp, QAbstractSpinBox::StepUpEnabled, numbers ? Plus : ChevronUp);
            part(down, SC_SpinBoxDown, QAbstractSpinBox::StepDownEnabled, numbers ? Minus : ChevronDown);
            return;
        }
        break;
    case CC_Slider:
        if (const auto *b = qstyleoption_cast<const QStyleOptionSlider *>(o)) {
            const bool h = b->orientation == Qt::Horizontal;
            const QRectF groove(proxy()->subControlRect(CC_Slider, o, SC_SliderGroove, w));
            const QRectF handle(proxy()->subControlRect(CC_Slider, o, SC_SliderHandle, w));
            const QPointF at = handle.center();
            const QColor accent = s.enabled ? s.accent : alpha(s.text, 0.30);
            constexpr qreal T = 4;
            if (o->subControls & SC_SliderTickmarks && b->tickPosition != QSlider::NoTicks) {
                const int len = proxy()->pixelMetric(PM_SliderLength, o, w);
                const int room = proxy()->pixelMetric(PM_SliderSpaceAvailable, o, w);
                int step = b->tickInterval > 0 ? b->tickInterval : qMax(b->pageStep, 1);
                while (step > 0 && sliderPositionFromValue(b->minimum, b->maximum, b->minimum + step, room) < 4)
                    step *= 2;
                for (qint64 v = b->minimum; step > 0 && v <= b->maximum; v += step) {
                    const int pos = sliderPositionFromValue(b->minimum, b->maximum, int(v), room, b->upsideDown) + len / 2;
                    const QColor c = alpha(s.text, 0.35);
                    for (int side : {QSlider::TicksAbove, QSlider::TicksBelow}) {
                        if (!(b->tickPosition & side))
                            continue;
                        const qreal off = side == QSlider::TicksAbove ? -14 : 11;
                        p->fillRect(h ? QRectF(o->rect.left() + pos, at.y() + off, 1, 3)
                                      : QRectF(at.x() + off, o->rect.top() + pos, 3, 1), c);
                    }
                }
            }
            if (o->subControls & SC_SliderGroove) {
                const QRectF t = h ? QRectF(groove.left() + 2, at.y() - T / 2, groove.width() - 4, T)
                                   : QRectF(at.x() - T / 2, groove.top() + 2, T, groove.height() - 4);
                fillRound(p, t, T / 2, alpha(s.text, 0.22));
                QRectF f = t;
                // the filled side runs from the low end to the knob
                if (h)
                    b->upsideDown ? f.setLeft(at.x()) : f.setRight(at.x());
                else
                    b->upsideDown ? f.setTop(at.y()) : f.setBottom(at.y());
                fillRound(p, f, T / 2, accent);
            }
            if (o->subControls & SC_SliderHandle) {
                const bool here = s.enabled && (o->activeSubControls & SC_SliderHandle);
                const QRectF disc(at.x() - 9.5, at.y() - 9.5, 19, 19);
                fillRound(p, disc, 9.5, s.dark ? QColor(0x45, 0x45, 0x45) : QColor(0xFF, 0xFF, 0xFF));
                lineRound(p, disc, 9.5, alpha(s.text, 0.18));
                const qreal d = here && s.down ? 8 : (here && s.hover ? 7 : 6);
                glyph(p, Dot, QRectF(at.x() - d, at.y() - d, 2 * d, 2 * d), accent);
                if (s.keyFocus)
                    focusRing(p, disc.adjusted(-0.5, -0.5, 0.5, 0.5), 10, s.accent);
            }
            return;
        }
        break;
    case CC_ScrollBar:
        if (const auto *b = qstyleoption_cast<const QStyleOptionSlider *>(o)) {
            if (b->minimum == b->maximum)
                return;
            const bool h = b->orientation == Qt::Horizontal;
            const QRectF r(proxy()->subControlRect(CC_ScrollBar, o, SC_ScrollBarSlider, w));
            const bool here = s.hover || s.down;
            const qreal t = qMin<qreal>(here ? 8 : 6, (h ? r.height() : r.width()) - 2);
            const QRectF bar = h ? QRectF(r.left() + 2, r.center().y() - t / 2, r.width() - 4, t)
                                 : QRectF(r.center().x() - t / 2, r.top() + 2, t, r.height() - 4);
            const bool held = s.down && (o->activeSubControls & SC_ScrollBarSlider);
            fillRound(p, bar, t / 2, alpha(s.text, held ? 0.52 : (here ? 0.42 : 0.30)));
            return;
        }
        break;
    case CC_GroupBox:
        if (const auto *g = qstyleoption_cast<const QStyleOptionGroupBox *>(o)) {
            if (g->subControls & SC_GroupBoxFrame) {
                QStyleOptionFrame f;
                f.QStyleOption::operator=(*g);
                f.features = g->features;
                f.lineWidth = g->lineWidth;
                f.rect = proxy()->subControlRect(CC_GroupBox, o, SC_GroupBoxFrame, w);
                proxy()->drawPrimitive(PE_FrameGroupBox, &f, p, w);
            }
            if ((g->subControls & SC_GroupBoxLabel) && !g->text.isEmpty()) {
                p->save();
                p->setFont(semiBold(p->font()));
                const QColor c = g->textColor.isValid() && g->textColor.alpha() ? g->textColor : s.text;
                p->setPen(s.enabled ? c : s.text);
                p->drawText(proxy()->subControlRect(CC_GroupBox, o, SC_GroupBoxLabel, w),
                            Qt::AlignVCenter | Qt::TextSingleLine | Qt::TextDontClip
                                | (proxy()->styleHint(SH_UnderlineShortcut, o, w) ? Qt::TextShowMnemonic : Qt::TextHideMnemonic)
                                | int(visualAlignment(o->direction, Qt::AlignLeft)),
                            g->text);
                p->restore();
            }
            if (g->subControls & SC_GroupBoxCheckBox) {
                QStyleOptionButton c;
                c.QStyleOption::operator=(*g);
                c.rect = proxy()->subControlRect(CC_GroupBox, o, SC_GroupBoxCheckBox, w);
                proxy()->drawPrimitive(PE_IndicatorCheckBox, &c, p, w);
            }
            return;
        }
        break;
    default:
        break;
    }
    QProxyStyle::drawComplexControl(cc, o, p, w);
}

QRect KiteStyle::subControlRect(ComplexControl cc, const QStyleOptionComplex *o, SubControl sc,
                                const QWidget *w) const
{
    const QRect r = o->rect;
    switch (cc) {
    case CC_ComboBox:
        if (const auto *c = qstyleoption_cast<const QStyleOptionComboBox *>(o)) {
            const int arrow = r.width() < 60 ? 18 : 28;
            switch (sc) {
            case SC_ComboBoxFrame:
            case SC_ComboBoxListBoxPopup:
                return r;
            case SC_ComboBoxArrow:
                return visualRect(o->direction, r, QRect(r.right() - arrow + 1, r.top(), arrow, r.height()));
            case SC_ComboBoxEditField: {
                const int left = c->editable ? 6 : (r.width() < 60 ? 6 : 10);
                return visualRect(o->direction, r, QRect(r.left() + left, r.top() + 2, r.width() - left - arrow, r.height() - 4));
            }
            default:
                break;
            }
        }
        break;
    case CC_SpinBox:
        if (const auto *b = qstyleoption_cast<const QStyleOptionSpinBox *>(o)) {
            const bool none = b->buttonSymbols == QAbstractSpinBox::NoButtons;
            // side by side as in GTK; one over the other where an app gave
            // the box little room
            const int text = o->fontMetrics.horizontalAdvance(QLatin1Char('0')) * 4;
            const bool beside = r.width() >= text + 14 + 56;
            const int each = beside ? 28 : 18, all = none ? 0 : (beside ? 2 * each : each);
            switch (sc) {
            case SC_SpinBoxFrame:
                return r;
            case SC_SpinBoxEditField:
                return visualRect(o->direction, r, QRect(r.left() + 6, r.top() + 2, r.width() - 6 - all - (none ? 6 : 0), r.height() - 4));
            case SC_SpinBoxUp:
                if (none)
                    return QRect();
                return visualRect(o->direction, r, beside ? QRect(r.right() - each, r.top(), each, r.height())
                                                          : QRect(r.right() - each, r.top() + 2, each, r.height() / 2 - 2));
            case SC_SpinBoxDown:
                if (none)
                    return QRect();
                return visualRect(o->direction, r, beside ? QRect(r.right() - 2 * each, r.top(), each, r.height())
                                                          : QRect(r.right() - each, r.top() + r.height() / 2, each, r.height() / 2 - 2));
            default:
                break;
            }
        }
        break;
    case CC_ScrollBar:
        if (const auto *b = qstyleoption_cast<const QStyleOptionSlider *>(o)) {
            const bool h = b->orientation == Qt::Horizontal;
            const int full = h ? r.width() : r.height();
            int len = full, pos = 0;
            if (b->maximum > b->minimum) {
                const qint64 range = qint64(b->maximum) - b->minimum;
                len = int(qint64(b->pageStep) * full / (range + b->pageStep));
                len = qBound(qMin(proxy()->pixelMetric(PM_ScrollBarSliderMin, o, w), full), len, full);
                pos = sliderPositionFromValue(b->minimum, b->maximum, b->sliderPosition, full - len, b->upsideDown);
            }
            QRect q;
            switch (sc) {
            case SC_ScrollBarSubLine:
            case SC_ScrollBarAddLine:
            case SC_ScrollBarFirst:
            case SC_ScrollBarLast:
                return QRect();             // no arrows, as everywhere in KiteOS
            case SC_ScrollBarGroove: q = r; break;
            case SC_ScrollBarSlider: q = h ? QRect(r.left() + pos, r.top(), len, r.height()) : QRect(r.left(), r.top() + pos, r.width(), len); break;
            case SC_ScrollBarSubPage: q = h ? QRect(r.left(), r.top(), pos, r.height()) : QRect(r.left(), r.top(), r.width(), pos); break;
            case SC_ScrollBarAddPage:
                q = h ? QRect(r.left() + pos + len, r.top(), full - pos - len, r.height())
                      : QRect(r.left(), r.top() + pos + len, r.width(), full - pos - len);
                break;
            default: return r;
            }
            return visualRect(o->direction, r, q);
        }
        break;
    case CC_GroupBox:
        if (const auto *g = qstyleoption_cast<const QStyleOptionGroupBox *>(o)) {
            const bool box = g->subControls & SC_GroupBoxCheckBox;
            const bool head = box || !g->text.isEmpty();
            const QFontMetrics fm(semiBold(w ? w->font() : QApplication::font()));
            const int top = head ? qMax(fm.height(), box ? BOX : 0) + 6 : 0;
            const bool flat = g->features & QStyleOptionFrame::Flat;
            switch (sc) {
            case SC_GroupBoxFrame:
                return r.adjusted(0, top, 0, 0);
            case SC_GroupBoxContents:
                return flat ? r.adjusted(0, top + 2, 0, 0) : r.adjusted(2, top + 2, -2, -2);
            case SC_GroupBoxCheckBox:
                return visualRect(o->direction, r, QRect(r.left() + 2, r.top() + (top - 6 - BOX) / 2, BOX, BOX));
            case SC_GroupBoxLabel: {
                const int left = r.left() + 2 + (box ? BOX + 8 : 0);
                const int wide = qMin(fm.horizontalAdvance(g->text) + 4, r.right() - left);
                return visualRect(o->direction, r, QRect(left, r.top(), wide, qMax(0, top - 6)));
            }
            default:
                break;
            }
        }
        break;
    default:
        break;
    }
    return QProxyStyle::subControlRect(cc, o, sc, w);
}

QRect KiteStyle::subElementRect(SubElement se, const QStyleOption *o, const QWidget *w) const
{
    switch (se) {
    case SE_LineEditContents: {
        const auto *f = qstyleoption_cast<const QStyleOptionFrame *>(o);
        if (f && f->lineWidth > 0)
            return visualRect(o->direction, o->rect, o->rect.adjusted(6, 1, -6, -1));
        break;
    }
    case SE_ProgressBarGroove:
    case SE_ProgressBarContents:
    case SE_ProgressBarLabel:
        return o->rect;
    case SE_PushButtonFocusRect:
        return o->rect;
    default:
        break;
    }
    return QProxyStyle::subElementRect(se, o, w);
}

// ---------------------------------------------------------------- sizes --

QSize KiteStyle::sizeFromContents(ContentsType ct, const QStyleOption *o, const QSize &size, const QWidget *w) const
{
    switch (ct) {
    case CT_PushButton:
        if (const auto *b = qstyleoption_cast<const QStyleOptionButton *>(o)) {
            QSize z = size + QSize(b->text.isEmpty() ? 16 : 28, 12);
            if (b->features & QStyleOptionButton::HasMenu)
                z.rwidth() += 16;
            if (!b->text.isEmpty())
                z.rwidth() = qMax(z.width(), b->text.size() < 4 ? 40 : 72);
            return QSize(z.width(), qMax(z.height(), CONTROL));
        }
        break;
    case CT_LineEdit:
        return QSize(size.width() + 8, qMax(size.height() + 6, CONTROL));
    case CT_ComboBox:
        return QSize(size.width() + 10 + 28 + 4, qMax(size.height() + 8, CONTROL));
    case CT_SpinBox:
        if (const auto *b = qstyleoption_cast<const QStyleOptionSpinBox *>(o)) {
            const int text = o->fontMetrics.horizontalAdvance(QLatin1Char('0')) * 4;
            const int buttons = b->buttonSymbols == QAbstractSpinBox::NoButtons ? 6 : 56;
            return QSize(qMax(size.width(), text) + 14 + buttons, qMax(size.height() + 2, CONTROL));
        }
        break;
    case CT_CheckBox:
    case CT_RadioButton: {
        const QSize z = QProxyStyle::sizeFromContents(ct, o, size, w);
        return QSize(z.width(), qMax(z.height(), 24));
    }
    case CT_MenuBarItem:
        return size.isEmpty() ? size : QSize(size.width() + 18, qMax(size.height() + 8, 28));
    case CT_MenuItem:
        if (const auto *m = qstyleoption_cast<const QStyleOptionMenuItem *>(o)) {
            if (m->menuItemType == QStyleOptionMenuItem::Separator)
                return QSize(10, m->text.isEmpty() ? 9 : m->fontMetrics.height() + 10);
            int wide = size.width() + 20 + 6;
            if (m->menuHasCheckableItems || m->checkType != QStyleOptionMenuItem::NotCheckable)
                wide += 20;
            if (m->maxIconWidth > 0)
                wide += 24;
            if (m->text.contains(QLatin1Char('\t')))
                wide += 24;
            if (m->menuItemType == QStyleOptionMenuItem::SubMenu)
                wide += 16;
            return QSize(qMax(wide, 120), qMax(size.height(), qMax(m->fontMetrics.height() + 10, 30)));
        }
        break;
    case CT_ToolButton: {
        const QSize z = QProxyStyle::sizeFromContents(ct, o, size, w);
        return z + QSize(4, 4);
    }
    case CT_TabBarTab: {
        const auto *t = qstyleoption_cast<const QStyleOptionTab *>(o);
        const bool side = t && (t->shape == QTabBar::RoundedEast || t->shape == QTabBar::RoundedWest
                                || t->shape == QTabBar::TriangularEast || t->shape == QTabBar::TriangularWest);
        return side ? QSize(qMax(size.width(), CONTROL), size.height()) : QSize(size.width(), qMax(size.height(), CONTROL));
    }
    case CT_HeaderSection: {
        const auto *h = qstyleoption_cast<const QStyleOptionHeader *>(o);
        const QSize z = QProxyStyle::sizeFromContents(ct, o, size, w);
        return h && h->orientation == Qt::Horizontal ? QSize(z.width() + 4, qMax(z.height(), 28)) : z;
    }
    case CT_ItemViewItem: {
        const QSize z = QProxyStyle::sizeFromContents(ct, o, size, w);
        const bool popup = w && isComboPopup(w->parentWidget());
        return QSize(z.width() + (popup ? 8 : 0), qMax(z.height(), popup ? 30 : 24));
    }
    case CT_ProgressBar:
        return QSize(size.width(), qMax(size.height() - 4, 18));
    case CT_SizeGrip:
        return QSize(0, 0);
    default:
        break;
    }
    return QProxyStyle::sizeFromContents(ct, o, size, w);
}

int KiteStyle::pixelMetric(PixelMetric pm, const QStyleOption *o, const QWidget *w) const
{
    switch (pm) {
    case PM_DefaultFrameWidth:
        // 2: the hair line and one pixel more, so a view's square corners
        // stay inside the frame's round ones
        return 2;
    case PM_ComboBoxFrameWidth:
    case PM_SpinBoxFrameWidth:
        return 1;
    case PM_IndicatorWidth:
    case PM_IndicatorHeight:
    case PM_ExclusiveIndicatorWidth:
    case PM_ExclusiveIndicatorHeight:
        return BOX;
    case PM_CheckBoxLabelSpacing:
    case PM_RadioButtonLabelSpacing:
        return 8;
    case PM_ButtonShiftHorizontal:
    case PM_ButtonShiftVertical:
    case PM_ButtonDefaultIndicator:
    case PM_TabBarTabShiftHorizontal:
    case PM_TabBarTabShiftVertical:
    case PM_ToolBarFrameWidth:
    case PM_MenuBarPanelWidth:
    case PM_ScrollView_ScrollBarSpacing:
    case PM_ScrollView_ScrollBarOverlap:
        return 0;
    case PM_MenuButtonIndicator:
        return 18;
    case PM_ButtonIconSize:
    case PM_SmallIconSize:
        return 16;
    case PM_ToolBarIconSize:
        return 20;
    case PM_ToolBarItemSpacing:
        return 2;
    case PM_ToolBarItemMargin:
        return 4;
    case PM_ToolBarSeparatorExtent:
        return 9;
    case PM_ToolBarHandleExtent:
        return 10;
    case PM_MenuPanelWidth:
        return 1;
    case PM_MenuHMargin:
    case PM_MenuVMargin:
        return 4;
    case PM_SubMenuOverlap:
        return -2;
    case PM_MenuBarItemSpacing:
        return 0;
    case PM_MenuBarHMargin:
        return 4;
    case PM_MenuBarVMargin:
        return 1;
    case PM_ScrollBarExtent:
        return 14;
    case PM_ScrollBarSliderMin:
        return 32;
    case PM_SliderThickness:
    case PM_SliderControlThickness:
    case PM_SliderLength:
        return 20;
    case PM_TabBarTabHSpace:
        return 24;
    case PM_TabBarTabVSpace:
        return 14;
    case PM_TabBarBaseOverlap:
        return 1;
    case PM_TabBarTabOverlap:
        return 0;
    case PM_TabBarBaseHeight:
        return 0;
    case PM_TabCloseIndicatorWidth:
    case PM_TabCloseIndicatorHeight:
        return 18;
    case PM_SplitterWidth:
        return 7;
    case PM_HeaderMargin:
        return 6;
    case PM_HeaderMarkSize:
        return 10;
    case PM_ToolTipLabelFrameWidth:
        return 6;
    case PM_DockWidgetTitleMargin:
        return 5;
    case PM_DockWidgetFrameWidth:
        return 1;
    case PM_SizeGripSize:
        return 0;
    default:
        return QProxyStyle::pixelMetric(pm, o, w);
    }
}

int KiteStyle::styleHint(StyleHint h, const QStyleOption *o, const QWidget *w, QStyleHintReturn *ret) const
{
    switch (h) {
    case SH_UnderlineShortcut:
        return altDown;
    case SH_EtchDisabledText:
    case SH_DialogButtonBox_ButtonsHaveIcons:
    case SH_ComboBox_Popup:
    case SH_MessageBox_CenterButtons:
    case SH_ScrollBar_Transient:
    case SH_Widget_Animation_Duration:
        return 0;
    case SH_DialogButtonLayout:
        return QDialogButtonBox::GnomeLayout;
    case SH_ItemView_ShowDecorationSelected:
    case SH_MenuBar_MouseTracking:
    case SH_Menu_MouseTracking:
    case SH_ComboBox_ListMouseTracking:
    case SH_ScrollBar_MiddleClickAbsolutePosition:
        return 1;
    case SH_ToolTipLabel_Opacity:
        return 255;
    case SH_TabBar_Alignment:
        return Qt::AlignLeft;
    case SH_Slider_AbsoluteSetButtons:
        return Qt::LeftButton | Qt::MiddleButton;
    case SH_Slider_PageSetButtons:
        return 0;
    case SH_Table_GridLineColor: {
        const QPalette p = o ? o->palette : QApplication::palette();
        return int(mix(p.color(QPalette::Active, QPalette::Base), p.color(QPalette::Active, QPalette::Text), 0.10).rgb());
    }
    case SH_GroupBox_TextLabelColor:
        return int((o ? o->palette : QApplication::palette()).color(QPalette::Active, QPalette::WindowText).rgba());
    default:
        return QProxyStyle::styleHint(h, o, w, ret);
    }
}
