cmake_minimum_required(VERSION 3.19)
project(DesktopPet VERSION 0.1.0 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_AUTOMOC ON)
set(CMAKE_AUTORCC ON)

find_package(Qt6 6.10.0  REQUIRED COMPONENTS Core Gui Widgets Network Multimedia)
# Uncomment when hardware integration is needed:
# find_package(Qt6 REQUIRED COMPONENTS SerialPort Bluetooth)

qt_add_executable(DesktopPet
    src/main.cpp
    src/petwidget.cpp
    src/petwidget.h
    src/petanimation.cpp
    src/petanimation.h
    src/chatdialog.cpp
    src/chatdialog.h
    src/minibar.cpp
    src/minibar.h
    src/lockscreen.cpp
    src/lockscreen.h
    src/alertbubble.cpp
    src/alertbubble.h
    src/speechbubble.cpp
    src/speechbubble.h
    src/gameoverlay.cpp
    src/gameoverlay.h
    src/agentclient.cpp
    src/agentclient.h
    src/audiorecorder.cpp
    src/audiorecorder.h
    resources/resources.qrc
)

target_link_libraries(DesktopPet PRIVATE
    Qt6::Core
    Qt6::Gui
    Qt6::Widgets
    Qt6::Network
    Qt6::Multimedia
    # Qt6::SerialPort
    # Qt6::Bluetooth
)

# macOS specific
if(APPLE)
    set_target_properties(DesktopPet PROPERTIES
        MACOSX_BUNDLE TRUE
        MACOSX_BUNDLE_GUI_IDENTIFIER "com.mooi.desktoppet"
        MACOSX_BUNDLE_BUNDLE_NAME "DesktopPet"
    )
endif()
