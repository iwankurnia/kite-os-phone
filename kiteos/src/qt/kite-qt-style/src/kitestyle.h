// KiteOS's style for Qt Widgets apps (docs/DESKTOP2.md, "One look for every
// toolkit"). Built on Qt's own Fusion style: what is not drawn here is
// Fusion's, in KiteOS's colours.
#pragma once

#include <QElapsedTimer>
#include <QFileSystemWatcher>
#include <QPointer>
#include <QProxyStyle>

#include "kitelook.h"

class KiteStyle : public QProxyStyle
{
    Q_OBJECT

public:
    KiteStyle();

    void polish(QApplication *app) override;
    void polish(QPalette &palette) override;
    void polish(QWidget *widget) override;
    void unpolish(QWidget *widget) override;
    using QProxyStyle::unpolish;
    QPalette standardPalette() const override;

    void drawPrimitive(PrimitiveElement pe, const QStyleOption *o, QPainter *p, const QWidget *w) const override;
    void drawControl(ControlElement ce, const QStyleOption *o, QPainter *p, const QWidget *w) const override;
    void drawComplexControl(ComplexControl cc, const QStyleOptionComplex *o, QPainter *p,
                            const QWidget *w) const override;
    QSize sizeFromContents(ContentsType ct, const QStyleOption *o, const QSize &size, const QWidget *w) const override;
    QRect subElementRect(SubElement se, const QStyleOption *o, const QWidget *w) const override;
    QRect subControlRect(ComplexControl cc, const QStyleOptionComplex *o, SubControl sc,
                         const QWidget *w) const override;
    int pixelMetric(PixelMetric pm, const QStyleOption *o, const QWidget *w) const override;
    int styleHint(StyleHint h, const QStyleOption *o, const QWidget *w, QStyleHintReturn *r) const override;

protected:
    bool eventFilter(QObject *object, QEvent *event) override;

private:
    void watch();
    void coloursChanged();
    void kinds();
    void refresh();
    bool fromTheme(const QPalette &palette) const;
    bool drawMenuItem(const QStyleOption *o, QPainter *p, const QWidget *w) const;
    void drawProgress(const QStyleOption *o, QPainter *p, const QWidget *w) const;
    void drawTab(const QStyleOption *o, QPainter *p, const QWidget *w) const;

    KiteColours colours;
    QFileSystemWatcher *watcher = nullptr;
    QElapsedTimer clock;
    QColor themeWindow, themeText;
    bool kindsDue = false, settingKinds = false;
    bool altDown = false;
};
