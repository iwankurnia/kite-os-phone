#include <QStylePlugin>

#include "kitestyle.h"

class KiteStylePlugin : public QStylePlugin
{
    Q_OBJECT
    Q_PLUGIN_METADATA(IID "org.qt-project.Qt.QStyleFactoryInterface" FILE "kite.json")

public:
    QStyle *create(const QString &key) override
    {
        return key.compare(QLatin1String("kite"), Qt::CaseInsensitive) == 0 ? new KiteStyle : nullptr;
    }
};

#include "plugin.moc"
