// Stands in for it_takes_one in a synthetic AppDir: the same libraries and the same terminal commands, and no window.
#include <cstdio>
#include <optional>
#include <string_view>

#include <SDL3/SDL.h>

#include "terminal_linux.h"

extern char** environ;

int main(int argc, char** argv) {
    if (const std::optional<int> code = ito::RunInTerminal(argc, argv, "It Takes One", ITO_MOD_VERSION)) return *code;
    std::printf("SDL %d\n", SDL_GetVersion());
    for (int index = 1; index < argc; ++index) std::printf("argument %s\n", argv[index]);
    for (char** variable = environ; *variable; ++variable) std::printf("variable %s\n", *variable);
    return 0;
}
