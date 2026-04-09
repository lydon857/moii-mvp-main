#include <QApplication>
#include "petwidget.h"

int main(int argc, char *argv[])
{
    QApplication app(argc, argv);
    app.setApplicationName("DesktopPet");
    app.setOrganizationName("8claw");
    app.setQuitOnLastWindowClosed(false);

    PetWidget pet;
    pet.show();

    return app.exec();
}
