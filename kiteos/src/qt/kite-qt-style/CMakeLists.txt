# KiteOS's look for Qt apps: one source, a plug-in for Qt 6 and one for Qt 5.
#   cmake -B build -DKITE_QT=6 && cmake --build build     (or -DKITE_QT=5)
# Only Qt's public API is used, so a plug-in keeps working with later
# updates of the same major version.
cmake_minimum_required(VERSION 3.16)
project(kite-qt-style VERSION 1.0.3 LANGUAGES CXX)
set(KITE_QT 6 CACHE STRING "Qt major version: 5 or 6")
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_AUTOMOC ON)
set(CMAKE_CXX_VISIBILITY_PRESET hidden)
find_package(Qt${KITE_QT} REQUIRED COMPONENTS Widgets)
add_library(kite MODULE src/kitestyle.cpp src/kitestyle.h src/kitelook.cpp src/kitelook.h src/plugin.cpp src/kite.json)
target_include_directories(kite PRIVATE src)
target_link_libraries(kite PRIVATE Qt${KITE_QT}::Widgets)
target_compile_options(kite PRIVATE -Wall -Wextra -Wno-deprecated-declarations)
target_compile_definitions(kite PRIVATE QT_NO_KEYWORDS)
set_target_properties(kite PROPERTIES OUTPUT_NAME kitestyle PREFIX "lib")
# the icon engine: librsvg and cairo by their run-time names (every KiteOS has
# them), so their development packages are not needed
add_library(kiteicon MODULE src/kiteicon.cpp src/kiteicon.json)
target_link_libraries(kiteicon PRIVATE Qt${KITE_QT}::Widgets -l:librsvg-2.so.2 -l:libcairo.so.2 -l:libgobject-2.0.so.0 -l:libglib-2.0.so.0)
target_compile_options(kiteicon PRIVATE -Wall -Wextra)
set_target_properties(kiteicon PROPERTIES PREFIX "lib")
if(NOT DEFINED KITE_PLUGIN_DIR)
    include(GNUInstallDirs)
    set(KITE_PLUGIN_DIR ${CMAKE_INSTALL_LIBDIR}/qt${KITE_QT}/plugins)
endif()
install(TARGETS kite LIBRARY DESTINATION ${KITE_PLUGIN_DIR}/styles)
# not beside Qt's own SVG engine: of two for the same files Qt takes the one the
# folder lists first. The style puts this folder before Qt's (addLibraryPath).
set(KITE_ICON_DIR lib/kite/qt${KITE_QT} CACHE STRING "Folder of the icon engine, under the prefix")
install(TARGETS kiteicon LIBRARY DESTINATION ${KITE_ICON_DIR}/iconengines)
target_compile_definitions(kite PRIVATE KITE_ICON_PATH="/usr/${KITE_ICON_DIR}")
