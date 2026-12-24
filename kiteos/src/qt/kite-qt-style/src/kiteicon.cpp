// SVG icons for Qt apps, drawn by librsvg as GTK draws them: KiteOS's icons
// use filters and clips Qt's own SVG module leaves out, and its one-colour
// ("symbolic") icons take the text's colour, light or dark.
//
// A plug-in for the same files as Qt's libqsvgicon.so. Qt takes the first it
// finds, so this one lies in a folder of its own (/usr/lib/kite/qt6) that
// the style puts before Qt's.
#include <QApplication>
#include <QDataStream>
#include <QFile>
#include <QDateTime>
#include <QFileInfo>
#include <QIconEngine>
#include <QIconEnginePlugin>
#include <QPainter>
#include <QPaintDevice>
#include <QPalette>
#include <QPixmapCache>
#include <QVector>

// The few functions used of librsvg (2.48 and later) and cairo, whose C
// interfaces are stable: declared here, so the build needs no headers of
// theirs (and of GLib, Pango and GdkPixbuf with them).
extern "C" {
struct RsvgHandle;
struct RsvgRectangle { double x, y, width, height; };
struct cairo_t;
struct cairo_surface_t;
RsvgHandle *rsvg_handle_new_from_data(const unsigned char *data, size_t len, void **error);
int rsvg_handle_set_stylesheet(RsvgHandle *h, const unsigned char *css, size_t len, void **error);
int rsvg_handle_get_intrinsic_size_in_pixels(RsvgHandle *h, double *w, double *height);
int rsvg_handle_render_document(RsvgHandle *h, cairo_t *cr, const RsvgRectangle *viewport, void **error);
void g_object_unref(void *object);
void g_clear_error(void **error);
cairo_surface_t *cairo_image_surface_create_for_data(unsigned char *data, int format, int w, int h, int stride);
cairo_t *cairo_create(cairo_surface_t *s);
void cairo_destroy(cairo_t *cr);
void cairo_surface_flush(cairo_surface_t *s);
void cairo_surface_destroy(cairo_surface_t *s);
}

namespace {

QImage render(const QByteArray &svg, const QSize &size, const QColor &symbolic)
{
    QImage out(size, QImage::Format_ARGB32_Premultiplied);
    out.fill(Qt::transparent);
    if (svg.isEmpty() || size.isEmpty())
        return out;
    void *error = nullptr;
    RsvgHandle *h = rsvg_handle_new_from_data(reinterpret_cast<const unsigned char *>(svg.constData()), size_t(svg.size()), &error);
    g_clear_error(&error);
    if (!h)
        return out;
    if (symbolic.isValid()) {
        // GTK's own sheet for symbolic icons
        const QByteArray css = "rect,circle,path{fill:" + symbolic.name().toLatin1()
            + " !important;}.warning{fill:#f5793e !important;}.error{fill:#cc0000 !important;}.success{fill:#33d17a !important;}";
        rsvg_handle_set_stylesheet(h, reinterpret_cast<const unsigned char *>(css.constData()), size_t(css.size()), &error);
        g_clear_error(&error);
    }
    double w = 0, t = 0;
    QSizeF box(size);
    if (rsvg_handle_get_intrinsic_size_in_pixels(h, &w, &t) && w > 0 && t > 0)
        box = QSizeF(w, t).scaled(size, Qt::KeepAspectRatio);
    cairo_surface_t *s = cairo_image_surface_create_for_data(out.bits(), 0 /* ARGB32 */, size.width(), size.height(), int(out.bytesPerLine()));
    cairo_t *cr = cairo_create(s);
    const RsvgRectangle view{(size.width() - box.width()) / 2, (size.height() - box.height()) / 2, box.width(), box.height()};
    rsvg_handle_render_document(h, cr, &view, &error);
    g_clear_error(&error);
    cairo_destroy(cr);
    cairo_surface_flush(s);
    cairo_surface_destroy(s);
    g_object_unref(h);
    return out;
}

struct Entry {
    QString file;
    QPixmap pixmap;
    QIcon::Mode mode = QIcon::Normal;
    QIcon::State state = QIcon::Off;
    bool symbolic = false;
};

class KiteIconEngine : public QIconEngine
{
public:
    QIconEngine *clone() const override { return new KiteIconEngine(*this); }
    QString key() const override { return QStringLiteral("svg"); }

    void addFile(const QString &name, const QSize &, QIcon::Mode mode, QIcon::State state) override
    {
        if (name.isEmpty())
            return;
        Entry e;
        // (a name of the KiteOS-Qt theme is a link to the symbolic icon)
        const QFileInfo info(name);
        e.file = name.startsWith(QLatin1Char(':')) ? name : info.absoluteFilePath();
        const QString real = name.startsWith(QLatin1Char(':')) ? name : info.canonicalFilePath();
        const bool svg = name.endsWith(QLatin1String(".svg"), Qt::CaseInsensitive)
            || name.endsWith(QLatin1String(".svgz"), Qt::CaseInsensitive) || name.endsWith(QLatin1String(".svg.gz"), Qt::CaseInsensitive);
        e.symbolic = real.endsWith(QLatin1String("-symbolic.svg")) || real.endsWith(QLatin1String("-symbolic-rtl.svg"));
        e.mode = mode;
        e.state = state;
        if (!svg) {
            e.pixmap = QPixmap(name);
            e.file.clear();
            if (e.pixmap.isNull())
                return;
        } else if (!QFile::exists(name)) {
            return;
        }
        put(e);
    }

    void addPixmap(const QPixmap &pixmap, QIcon::Mode mode, QIcon::State state) override
    {
        Entry e;
        e.pixmap = pixmap;
        e.mode = mode;
        e.state = state;
        put(e);
    }

    QSize actualSize(const QSize &size, QIcon::Mode mode, QIcon::State state) override
    {
        const Entry *e = find(mode, state);
        if (e && e->file.isEmpty())
            return e->pixmap.size().boundedTo(e->pixmap.size().scaled(size, Qt::KeepAspectRatio));
        return size;
    }

    QPixmap pixmap(const QSize &size, QIcon::Mode mode, QIcon::State state) override
    {
        const Entry *e = find(mode, state);
        if (!e || size.isEmpty())
            return QPixmap();
        QPixmap out;
        if (e->file.isEmpty()) {
            out = e->pixmap.size() == size ? e->pixmap : e->pixmap.scaled(size, Qt::KeepAspectRatio, Qt::SmoothTransformation);
            return mode == QIcon::Disabled && e->mode != mode ? faded(out) : out;
        }
        const QColor text = e->symbolic ? QApplication::palette().color(QPalette::Active, QPalette::WindowText) : QColor();
        const bool fade = mode == QIcon::Disabled && e->mode != mode;
        const QFileInfo info(e->file);
        const QString name = QStringLiteral("kite-icon:%1:%2:%3x%4:%5:%6").arg(e->file).arg(info.lastModified().toSecsSinceEpoch())
            .arg(size.width()).arg(size.height()).arg(text.isValid() ? text.name() : QString()).arg(fade);
        if (QPixmapCache::find(name, &out))
            return out;
        QFile f(e->file);
        if (!f.open(QIODevice::ReadOnly))
            return QPixmap();
        out = QPixmap::fromImage(render(f.readAll(), size, text));
        if (fade)
            out = faded(out);
        QPixmapCache::insert(name, out);
        return out;
    }

#if QT_VERSION >= QT_VERSION_CHECK(6, 0, 0)
    QPixmap scaledPixmap(const QSize &size, QIcon::Mode mode, QIcon::State state, qreal) override
    {
        return pixmap(size, mode, state);       // SIZE is in the screen's own pixels
    }
    QList<QSize> availableSizes(QIcon::Mode, QIcon::State) override { return {}; }
    bool isNull() override { return entries.isEmpty(); }
#else
    QList<QSize> availableSizes(QIcon::Mode, QIcon::State) const override { return {}; }
    void virtual_hook(int id, void *data) override
    {
        if (id == QIconEngine::IsNullHook)
            *static_cast<bool *>(data) = entries.isEmpty();
        else if (id == QIconEngine::ScaledPixmapHook) {
            auto &a = *static_cast<QIconEngine::ScaledPixmapArgument *>(data);
            a.pixmap = pixmap(a.size, a.mode, a.state);
        } else
            QIconEngine::virtual_hook(id, data);
    }
#endif

    void paint(QPainter *p, const QRect &rect, QIcon::Mode mode, QIcon::State state) override
    {
        qreal ratio = 1;
        if (p->device())
            ratio = p->device()->devicePixelRatioF();
        QPixmap pix = pixmap((QSizeF(rect.size()) * ratio).toSize(), mode, state);
        if (pix.isNull())
            return;
        pix.setDevicePixelRatio(ratio);
        QRectF at(QPointF(), QSizeF(pix.size()) / ratio);
        at.moveCenter(QRectF(rect).center());
        p->drawPixmap(at, pix, QRectF(pix.rect()));
    }

    bool read(QDataStream &in) override
    {
        qint32 n = 0;
        in >> n;
        for (qint32 i = 0; i < n && in.status() == QDataStream::Ok; i++) {
            Entry e;
            qint32 mode, state;
            in >> e.file >> e.pixmap >> mode >> state >> e.symbolic;
            e.mode = QIcon::Mode(mode);
            e.state = QIcon::State(state);
            entries.append(e);
        }
        return in.status() == QDataStream::Ok;
    }

    bool write(QDataStream &out) const override
    {
        out << qint32(entries.size());
        for (const Entry &e : entries)
            out << e.file << e.pixmap << qint32(e.mode) << qint32(e.state) << e.symbolic;
        return true;
    }

private:
    static QPixmap faded(const QPixmap &from)
    {
        QPixmap out(from.size());
        out.fill(Qt::transparent);
        QPainter p(&out);
        p.setOpacity(0.4);
        p.drawPixmap(0, 0, from);
        return out;
    }

    void put(const Entry &e)
    {
        for (Entry &have : entries) {
            if (have.mode == e.mode && have.state == e.state) {
                have = e;
                return;
            }
        }
        entries.append(e);
    }

    const Entry *find(QIcon::Mode mode, QIcon::State state) const
    {
        const Entry *best = nullptr;
        int most = -1;
        for (const Entry &e : entries) {
            const int score = (e.mode == mode ? 4 : (e.mode == QIcon::Normal ? 2 : 0)) + (e.state == state ? 1 : 0);
            if (score > most) {
                most = score;
                best = &e;
            }
        }
        return best;
    }

    QVector<Entry> entries;
};

}

class KiteIconPlugin : public QIconEnginePlugin
{
    Q_OBJECT
    Q_PLUGIN_METADATA(IID "org.qt-project.Qt.QIconEngineFactoryInterface" FILE "kiteicon.json")

public:
    QIconEngine *create(const QString &file) override
    {
        auto *e = new KiteIconEngine;
        if (!file.isNull())
            e->addFile(file, QSize(), QIcon::Normal, QIcon::Off);
        return e;
    }
};

#include "kiteicon.moc"
