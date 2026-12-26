// What the launcher says about the mod: installation, shortcuts, links and credits. tests/test_launcher_info.py compares them with the mod's
// real bindings and with the licenses the package ships.
#pragma once

namespace ito {

struct Shortcut {
    const char *action, *keyboard, *xbox, *playstation;  // empty: none
};

inline constexpr Shortcut kShortcuts[] = {
    {"Open Mod Menu", "F10", "Hold LS + RS", "Hold L3 + R3"},
    {"Recall Companion", "F6", "LB", "L1"},
    {"Switch Character", "F7", "View", "Touchpad"},
    {"Assist Puzzle", "", "LB + View", "L1 + Touchpad"},
    {"Bug Report", "F5", "Mod Menu", "Mod Menu"},
};

inline constexpr const char* kInstallSteps[] = {
    "1.  Locate your game or select its installation folder",
    "2.  Click Install Mod",
    "3.  Click PLAY to start your solo adventure",
};
inline constexpr const char* kInstallFacts[] = {
    "A full installation of It Takes Two is required",
    "The mod uses your existing game installation without copying it",
    "Your original game files remain unchanged",
    "Your mod saves are stored separately",
};

#ifdef _WIN32
inline constexpr char kPlatform[] = "Windows x64";
inline constexpr char kWaitingForStart[] = "Waiting for Windows to start it.";
#else
inline constexpr char kPlatform[] = "Linux x86_64 (experimental)";
inline constexpr char kWaitingForStart[] = "Waiting for Proton to start it.";
#endif

// Turning off the compatibility setting that makes Windows ask for administrator permission.
inline constexpr const char* kAdminSteps[] = {
    "Right-click ItTakesTwo.exe",
    "Select Properties",
    "Open the Compatibility tab",
    "Uncheck Run this program as an administrator",
    "Click Apply and OK",
};
inline constexpr char kAllUsersStep[] = "Click Change settings for all users and uncheck it there too";

inline constexpr char kProjectUrl[] = "https://github.com/saulob/it-takes-one";
inline constexpr char kDeveloper[] = "saulob";
inline constexpr char kDeveloperUrl[] = "https://github.com/saulob";
inline constexpr char kSponsorUrl[] = "https://github.com/sponsors/saulob";

struct Credit {
    const char *name, *author, *license;
};

inline constexpr Credit kCredits[] = {
    {"TRG Launcher", "TekRantGaming", "MIT"},
    {"Dear ImGui", "Omar Cornut", "MIT"},
    {"SDL3", "Sam Lantinga", "Zlib"},
#ifdef _WIN32
    {"LLVM libraries", "The LLVM Project", "Apache 2.0 with LLVM exception"},
    {"mingw-w64, winpthreads", "mingw-w64 project", "MIT and others"},
#else
    {"DejaVu fonts", "DejaVu project", "Bitstream Vera and public domain"},
#endif
    {"Python", "Python Software Foundation", "PSF"},
    {"miniz", "Rich Geldreich", "MIT"},
    {"Heart icon", "SVG Repo", "CC0"},
};

}  // namespace ito
