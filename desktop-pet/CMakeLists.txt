cmake_minimum_required(VERSION 3.19)
project(DesktopPet VERSION 0.1.0 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_AUTOMOC ON)
set(CMAKE_AUTORCC ON)

find_package(Qt6 6.10.0  REQUIRED COMPONENTS Core Gui Widgets Network Multimedia WebEngineWidgets WebChannel)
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
    src/webchatwindow.cpp
    src/webchatwindow.h
    src/chathttpserver.cpp
    src/chathttpserver.h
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
    Qt6::WebEngineWidgets
    Qt6::WebChannel
    # Qt6::SerialPort
    # Qt6::Bluetooth
)

# Vue dist 源目录（相对于本 CMakeLists.txt）
set(DIST_SOURCE_DIR "${CMAKE_CURRENT_SOURCE_DIR}/dist")

# 将源码路径注入编译期宏，用于开发模式下直接读取 dist/
target_compile_definitions(DesktopPet PRIVATE
    DIST_SOURCE_DIR="${DIST_SOURCE_DIR}"
)

# macOS specific
if(APPLE)
    set_target_properties(DesktopPet PROPERTIES
        MACOSX_BUNDLE TRUE
        MACOSX_BUNDLE_GUI_IDENTIFIER "com.mooi.desktoppet"
        MACOSX_BUNDLE_BUNDLE_NAME "DesktopPet"
    )
    # 将整个 dist/ 目录复制进 app bundle 的 Resources/dist/
    add_custom_command(TARGET DesktopPet POST_BUILD
        COMMAND ${CMAKE_COMMAND} -E copy_directory
            "${DIST_SOURCE_DIR}"
            "$<TARGET_BUNDLE_DIR:DesktopPet>/Contents/Resources/dist"
        COMMENT "Copying Vue dist into app bundle Resources/dist"
    )
else()
    # 非 bundle：将 dist/ 复制到可执行文件同级目录
    add_custom_command(TARGET DesktopPet POST_BUILD
        COMMAND ${CMAKE_COMMAND} -E copy_directory
            "${DIST_SOURCE_DIR}"
            "$<TARGET_FILE_DIR:DesktopPet>/dist"
        COMMENT "Copying Vue dist next to executable"
    )
endif()
