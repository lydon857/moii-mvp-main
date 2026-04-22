cmake_minimum_required(VERSION 3.19)
project(DesktopPet VERSION 0.1.0 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_AUTOMOC ON)
set(CMAKE_AUTORCC ON)

find_package(Qt6 6.10.0 REQUIRED COMPONENTS
    Core Gui Widgets Network WebEngineWidgets WebChannel)

qt_add_executable(DesktopPet
    WIN32
    src/main.cpp
    src/petwidget.cpp
    src/petwidget.h
    src/webchatwindow.cpp
    src/webchatwindow.h
    src/chathttpserver.cpp
    src/chathttpserver.h
    src/applauncher.cpp
    src/applauncher.h
    resources/resources.qrc
)

target_link_libraries(DesktopPet PRIVATE
    Qt6::Core
    Qt6::Gui
    Qt6::Widgets
    Qt6::Network
    Qt6::WebEngineWidgets
    Qt6::WebChannel
)

if(WIN32)
    target_link_libraries(DesktopPet PRIVATE shell32)
endif()

# Vue dist 源目录
set(DIST_SOURCE_DIR "${CMAKE_CURRENT_SOURCE_DIR}/dist")

# 日志目录（项目根目录下的 log/）
set(LOG_DIR "${CMAKE_CURRENT_SOURCE_DIR}/log")

# 文字输入 Web dist 目录（chatmoii 构建产物）
set(TEXT_DIST_SOURCE_DIR "${CMAKE_CURRENT_SOURCE_DIR}/../chatmoii/dist")

target_compile_definitions(DesktopPet PRIVATE
    DIST_SOURCE_DIR="${DIST_SOURCE_DIR}"
    LOG_DIR="${LOG_DIR}"
    TEXT_DIST_SOURCE_DIR="${TEXT_DIST_SOURCE_DIR}"
)

if(APPLE)
    set_target_properties(DesktopPet PROPERTIES
        MACOSX_BUNDLE                 TRUE
        MACOSX_BUNDLE_GUI_IDENTIFIER  "com.mooi.desktoppet"
        MACOSX_BUNDLE_BUNDLE_NAME     "DesktopPet"
    )
    add_custom_command(TARGET DesktopPet POST_BUILD
        COMMAND ${CMAKE_COMMAND} -E copy_directory
            "${DIST_SOURCE_DIR}"
            "$<TARGET_BUNDLE_DIR:DesktopPet>/Contents/Resources/dist"
        COMMENT "Copying Vue dist into app bundle"
    )
else()
    add_custom_command(TARGET DesktopPet POST_BUILD
        COMMAND ${CMAKE_COMMAND} -E copy_directory
            "${DIST_SOURCE_DIR}"
            "$<TARGET_FILE_DIR:DesktopPet>/dist"
        COMMENT "Copying Vue dist next to executable"
    )
endif()

# C:\Qt\6.10.0\msvc2022_64\bin\windeployqt6.exe D:\PCProJect\moii-mvp\desktop-pet\cmake-build-release-visual-studio\DesktopPet.exe
# copy D:\vcpkg\vcpkg\installed\x64-windows\bin\*.dll D:\PCProJect\moii-mvp\desktop-pet\cmake-build-release-visual-studio