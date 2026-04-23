cmake_minimum_required(VERSION 3.19)
project(DesktopPet VERSION 0.1.0 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_AUTOMOC ON)
set(CMAKE_AUTORCC ON)

# MSVC 默认用系统本地编码(GBK)解析源文件，导致中文字符串乱码
if(MSVC)
    add_compile_options(/utf-8)
endif()

find_package(Qt6 6.10.0 REQUIRED COMPONENTS
    Core Gui Widgets Network WebEngineWidgets WebChannel Multimedia)

qt_add_executable(DesktopPet
#    WIN32
    src/main.cpp
    src/petwidget.cpp
    src/petwidget.h
    src/webchatwindow.cpp
    src/webchatwindow.h
    src/chathttpserver.cpp
    src/chathttpserver.h
    src/applauncher.cpp
    src/applauncher.h
    src/kwsworker.cpp
    src/kwsworker.h
    resources/resources.qrc
)

target_link_libraries(DesktopPet PRIVATE
    Qt6::Core
    Qt6::Gui
    Qt6::Widgets
    Qt6::Network
    Qt6::WebEngineWidgets
    Qt6::WebChannel
    Qt6::Multimedia
)

# ── sherpa-onnx ──────────────────────────────────────────────────────────────
# 下载地址：https://github.com/k2-fsa/sherpa-onnx/releases
# 解压后将 include/ 和 lib/ 放到项目根目录的 sherpa-onnx/ 下
set(SHERPA_ONNX_DIR "${CMAKE_CURRENT_SOURCE_DIR}/sherpa-onnx")
if(EXISTS "${SHERPA_ONNX_DIR}/include/sherpa-onnx/c-api/c-api.h")
    target_include_directories(DesktopPet PRIVATE "${SHERPA_ONNX_DIR}/include")
    target_link_libraries(DesktopPet PRIVATE
        "${SHERPA_ONNX_DIR}/lib/sherpa-onnx-c-api.lib"
    )
    target_compile_definitions(DesktopPet PRIVATE SHERPA_ONNX_ENABLED)
    message(STATUS "sherpa-onnx found, wake word enabled")
else()
    message(WARNING "sherpa-onnx not found at ${SHERPA_ONNX_DIR}, wake word disabled")
endif()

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

    # 自动复制 sherpa-onnx DLL 到输出目录，打包时不会漏
    if(EXISTS "${SHERPA_ONNX_DIR}/lib")
        add_custom_command(TARGET DesktopPet POST_BUILD
            COMMAND ${CMAKE_COMMAND} -E copy_directory
                "${SHERPA_ONNX_DIR}/lib"
                "$<TARGET_FILE_DIR:DesktopPet>"
            COMMENT "Copying sherpa-onnx DLLs next to executable"
        )
    endif()

    # 自动复制 kws 模型目录到输出目录
    set(KWS_SOURCE_DIR "${CMAKE_CURRENT_SOURCE_DIR}/kws")
    if(EXISTS "${KWS_SOURCE_DIR}")
        add_custom_command(TARGET DesktopPet POST_BUILD
            COMMAND ${CMAKE_COMMAND} -E copy_directory
                "${KWS_SOURCE_DIR}"
                "$<TARGET_FILE_DIR:DesktopPet>/kws"
            COMMENT "Copying kws models next to executable"
        )
    endif()

    # 自动复制 config.json 到输出目录
    add_custom_command(TARGET DesktopPet POST_BUILD
        COMMAND ${CMAKE_COMMAND} -E copy_if_different
            "${CMAKE_CURRENT_SOURCE_DIR}/config.json"
            "$<TARGET_FILE_DIR:DesktopPet>/config.json"
        COMMENT "Copying config.json next to executable"
    )
endif()

# C:\Qt\6.10.0\msvc2022_64\bin\windeployqt6.exe D:\PCProJect\moii-mvp\desktop-pet\cmake-build-release-visual-studio\DesktopPet.exe
# copy D:\vcpkg\vcpkg\installed\x64-windows\bin\*.dll D:\PCProJect\moii-mvp\desktop-pet\cmake-build-release-visual-studio