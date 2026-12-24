// What draws the launcher's 2D interface, for the window log.
#pragma once

#include <string>

struct SDL_Renderer;

namespace ito {

struct Graphics {
    std::string requested, selected, adapter, fallback;  // fallback: why the requested one was not used
    bool accelerated = false;
    int vsync = 0;
};

// The adapter behind a Direct3D 11 renderer; false when it is Windows' own software one or there is none.
bool ReadAdapter(SDL_Renderer* renderer, std::string* name);
std::string Describe(const Graphics& graphics);
std::string RendererName(const Graphics& graphics);  // for the About page

}  // namespace ito
