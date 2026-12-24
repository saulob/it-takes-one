cmake_minimum_required(VERSION 3.24)
project(it_takes_one_launcher LANGUAGES C CXX RC)

if(NOT WIN32)
  message(FATAL_ERROR "The launcher is built for Windows x64.")
endif()
if(NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE Release)
endif()
set(ITO_DEPS_DIR "${CMAKE_CURRENT_SOURCE_DIR}/../build/deps" CACHE PATH "Sources of launcher/deps.txt")
set(ITO_MOD_VERSION "0.0.0" CACHE STRING "MOD_VERSION of tools/common.py")
set(TRG_DIR ${ITO_DEPS_DIR}/trg-launcher)
set(IMGUI_DIR ${ITO_DEPS_DIR}/imgui)
foreach(needed ${TRG_DIR}/include/trg/launcher.h ${IMGUI_DIR}/imgui.h)
  if(NOT EXISTS ${needed})
    message(FATAL_ERROR "Missing ${needed}: run tools\\build.ps1, which fetches it.")
  endif()
endforeach()

set(CMAKE_RUNTIME_OUTPUT_DIRECTORY ${CMAKE_BINARY_DIR}/bin)
set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
add_compile_definitions(UNICODE _UNICODE NOMINMAX WIN32_LEAN_AND_MEAN _WIN32_WINNT=0x0A00)
add_compile_options("-ffile-prefix-map=${CMAKE_SOURCE_DIR}=launcher" "-ffile-prefix-map=${ITO_DEPS_DIR}=deps")
add_link_options(-static)

find_package(SDL3 CONFIG REQUIRED COMPONENTS SDL3-static)

add_library(imgui STATIC ${IMGUI_DIR}/imgui.cpp ${IMGUI_DIR}/imgui_draw.cpp ${IMGUI_DIR}/imgui_tables.cpp ${IMGUI_DIR}/imgui_widgets.cpp)
target_include_directories(imgui PUBLIC ${IMGUI_DIR})
target_link_libraries(imgui PUBLIC imm32)

add_library(trg_launcher STATIC ${TRG_DIR}/src/launcher.cpp ${TRG_DIR}/src/headers.cpp ${TRG_DIR}/src/settings.cpp ${TRG_DIR}/src/platform.cpp ${TRG_DIR}/src/download.cpp)
target_include_directories(trg_launcher PUBLIC ${TRG_DIR}/include)
target_compile_definitions(trg_launcher PRIVATE _CRT_SECURE_NO_WARNINGS)
target_link_libraries(trg_launcher PUBLIC imgui PRIVATE shell32 ole32 comdlg32 winhttp)
# Written for C++17: in C++20 u8string() is a different type.
set_target_properties(trg_launcher PROPERTIES CXX_STANDARD 17)

add_library(miniz STATIC updater/third_party/miniz/miniz.c)
target_include_directories(miniz PUBLIC updater/third_party/miniz)
target_compile_options(miniz PRIVATE -w)
target_compile_definitions(miniz PRIVATE _CRT_SECURE_NO_WARNINGS)

# What the helper needs, without the launcher's libraries; the network and the archive are the launcher's part.
set(ITO_INSTALLER_SOURCES updater/version.cpp updater/sha256.cpp updater/update_paths.cpp updater/update_platform.cpp updater/update_job.cpp updater/install_transaction.cpp)
set(ITO_UPDATER_SOURCES updater/json.cpp updater/github_release.cpp updater/update_zip.cpp updater/update_controller.cpp updater/update_ui.cpp)
add_library(ito_installer STATIC ${ITO_INSTALLER_SOURCES})
target_include_directories(ito_installer PUBLIC ${CMAKE_CURRENT_SOURCE_DIR})
target_link_libraries(ito_installer PUBLIC shell32)
add_library(ito_updater STATIC ${ITO_UPDATER_SOURCES})
target_link_libraries(ito_updater PUBLIC ito_installer trg_launcher PRIVATE miniz)
target_compile_options(ito_installer PRIVATE -Wall -Wextra)
target_compile_options(ito_updater PRIVATE -Wall -Wextra)

set(ITO_SOURCES src/process.cpp src/window_log.cpp src/protocol.cpp src/model.cpp src/bug_report.cpp src/page.cpp src/bug_report_page.cpp src/my_reports_page.cpp src/about_page.cpp src/art.cpp src/header_art.cpp src/icons.cpp
  src/app.cpp src/host.cpp src/graphics.cpp src/handover.cpp)
set(ITO_HEART ${CMAKE_CURRENT_SOURCE_DIR}/assets/sponsor-heart.png)
add_custom_command(OUTPUT heart_png.cpp COMMAND ${CMAKE_COMMAND} -DINPUT=${ITO_HEART} -DOUTPUT=heart_png.cpp -DSYMBOL=kHeartPng -P ${CMAKE_CURRENT_SOURCE_DIR}/embed.cmake
  DEPENDS ${ITO_HEART} embed.cmake VERBATIM)
set(ITO_HEADER_ART ${CMAKE_CURRENT_SOURCE_DIR}/../assets/launcher/header-art.png)
add_custom_command(OUTPUT header_art_png.cpp COMMAND ${CMAKE_COMMAND} -DINPUT=${ITO_HEADER_ART} -DOUTPUT=header_art_png.cpp -DSYMBOL=kHeaderArtPng -P ${CMAKE_CURRENT_SOURCE_DIR}/embed.cmake
  DEPENDS ${ITO_HEADER_ART} embed.cmake VERBATIM)
add_library(ito_core STATIC ${ITO_SOURCES} heart_png.cpp header_art_png.cpp
  ${IMGUI_DIR}/backends/imgui_impl_sdl3.cpp ${IMGUI_DIR}/backends/imgui_impl_sdlrenderer3.cpp)
target_include_directories(ito_core PUBLIC src)
target_link_libraries(ito_core PUBLIC trg_launcher ito_updater SDL3::SDL3-static)
set_source_files_properties(${ITO_SOURCES} PROPERTIES COMPILE_OPTIONS "-Wall;-Wextra")

# The version of a program, for its code and its resources.
function(ito_program_version target version)
  string(REGEX MATCHALL "[0-9]+" numbers "${version}.0.0.0")
  list(SUBLIST numbers 0 4 numbers)
  list(JOIN numbers "," numbers)
  target_compile_definitions(${target} PRIVATE ITO_VERSION_NUMBERS=${numbers} ITO_VERSION=${version} "$<$<COMPILE_LANGUAGE:CXX>:ITO_MOD_VERSION=\"${version}\">")
endfunction()
function(ito_window_program target)
  target_compile_options(${target} PRIVATE $<$<COMPILE_LANGUAGE:CXX>:-Wall$<SEMICOLON>-Wextra> $<$<COMPILE_LANGUAGE:CXX>:-municode>)
  target_link_options(${target} PRIVATE -municode)
endfunction()
set_source_files_properties(src/it_takes_one.rc PROPERTIES OBJECT_DEPENDS "${CMAKE_CURRENT_SOURCE_DIR}/assets/it_takes_one.ico;${CMAKE_CURRENT_SOURCE_DIR}/src/it_takes_one.manifest")
set_source_files_properties(updater/trg-updater.rc PROPERTIES OBJECT_DEPENDS "${CMAKE_CURRENT_SOURCE_DIR}/updater/trg-updater.manifest")

add_executable(it_takes_one WIN32 src/main.cpp src/update_config.cpp src/it_takes_one.rc)
ito_window_program(it_takes_one)
ito_program_version(it_takes_one ${ITO_MOD_VERSION})
target_link_libraries(it_takes_one PRIVATE ito_core)

add_executable(trg-updater WIN32 updater/helper_main.cpp updater/trg-updater.rc)
target_compile_options(trg-updater PRIVATE $<$<COMPILE_LANGUAGE:CXX>:-Wall$<SEMICOLON>-Wextra>)
ito_program_version(trg-updater ${ITO_MOD_VERSION})
target_link_libraries(trg-updater PRIVATE ito_installer)

# main.cpp is there only to compile: the tests start in wmain.
add_executable(ito-launcher-tests EXCLUDE_FROM_ALL tests/launcher_tests.cpp src/main.cpp src/update_config.cpp)
target_compile_options(ito-launcher-tests PRIVATE -Wall -Wextra -municode)
target_link_options(ito-launcher-tests PRIVATE -municode)
ito_program_version(ito-launcher-tests ${ITO_MOD_VERSION})
target_link_libraries(ito-launcher-tests PRIVATE ito_core)

get_filename_component(ito_repository ${CMAKE_CURRENT_SOURCE_DIR}/.. ABSOLUTE)
target_compile_definitions(ito-launcher-tests PRIVATE "ITO_SOURCE_DIR=\"${ito_repository}\"")

add_executable(ito-update-tests EXCLUDE_FROM_ALL tests/update_tests.cpp src/update_config.cpp)
target_compile_options(ito-update-tests PRIVATE -Wall -Wextra)
ito_program_version(ito-update-tests ${ITO_MOD_VERSION})
target_compile_definitions(ito-update-tests PRIVATE "ITO_SOURCE_DIR=\"${ito_repository}\"")
target_link_libraries(ito-update-tests PRIVATE ito_core miniz)

# Run in place of a restarted launcher by the helper tests.
add_executable(ito-update-restart-marker EXCLUDE_FROM_ALL WIN32 tests/update_restart_marker.cpp)
target_link_libraries(ito-update-restart-marker PRIVATE shell32)
target_compile_definitions(ito-update-tests PRIVATE "ITO_MARKER_EXE=\"$<TARGET_FILE:ito-update-restart-marker>\"")
add_dependencies(ito-update-tests ito-update-restart-marker)
add_executable(ito-update-helper-tests EXCLUDE_FROM_ALL tests/update_helper_tests.cpp)
target_compile_options(ito-update-helper-tests PRIVATE -Wall -Wextra)
target_compile_definitions(ito-update-helper-tests PRIVATE "ITO_SOURCE_DIR=\"${ito_repository}\"" "ITO_MARKER_EXE=\"$<TARGET_FILE:ito-update-restart-marker>\""
  "ITO_UPDATER_EXE=\"$<TARGET_FILE:trg-updater>\"")
add_dependencies(ito-update-helper-tests ito-update-restart-marker trg-updater)

# The real launcher with releases from this PC, for tools\test.ps1 -UpdaterUI. Never packaged.
set(ITO_UI_SOURCES src/main.cpp tests/update_ui_config.cpp src/it_takes_one.rc)
add_executable(ito-updater-ui EXCLUDE_FROM_ALL WIN32 ${ITO_UI_SOURCES})
ito_window_program(ito-updater-ui)
ito_program_version(ito-updater-ui ${ITO_MOD_VERSION})
target_link_libraries(ito-updater-ui PRIVATE ito_core)
