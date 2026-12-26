#include "graphics.h"

#ifdef _WIN32
#include <windows.h>

#include <d3d11.h>
#include <dxgi.h>
#endif

#include <SDL3/SDL.h>

#include "process.h"

namespace ito {
#ifdef _WIN32
namespace {

constexpr UINT kMicrosoft = 0x1414, kBasicRender = 0x8C;

}  // namespace

bool ReadAdapter(SDL_Renderer* renderer, std::string* name) {
    auto* device = static_cast<ID3D11Device*>(SDL_GetPointerProperty(SDL_GetRendererProperties(renderer), SDL_PROP_RENDERER_D3D11_DEVICE_POINTER, nullptr));
    IDXGIDevice* dxgi = nullptr;
    if (!device || FAILED(device->QueryInterface(IID_PPV_ARGS(&dxgi)))) return false;
    IDXGIAdapter* adapter = nullptr;
    DXGI_ADAPTER_DESC description{};
    const bool read = SUCCEEDED(dxgi->GetAdapter(&adapter)) && SUCCEEDED(adapter->GetDesc(&description));
    if (adapter) adapter->Release();
    dxgi->Release();
    if (!read) return false;
    *name = Narrow(description.Description);
    return description.VendorId != kMicrosoft || description.DeviceId != kBasicRender;
}
#else
bool ReadAdapter(SDL_Renderer* renderer, std::string* name) {
    const std::string kind = SDL_GetRendererName(renderer);
    if (kind != "opengl" && kind != "opengles2") return false;
    constexpr unsigned kGlRenderer = 0x1F01;
    const auto text = reinterpret_cast<const unsigned char* (*)(unsigned)>(SDL_GL_GetProcAddress("glGetString"));
    const unsigned char* found = text ? text(kGlRenderer) : nullptr;
    if (!found) return false;
    *name = reinterpret_cast<const char*>(found);
    return name->find("llvmpipe") == std::string::npos && name->find("softpipe") == std::string::npos;
}
#endif

std::string RendererName(const Graphics& graphics) {
    if (graphics.selected == SDL_SOFTWARE_RENDERER) return graphics.fallback.empty() ? "Software (CPU)" : "Software (CPU fallback)";
    return graphics.selected == "direct3d11" ? "Direct3D 11" : graphics.selected == "opengl" ? "OpenGL" : graphics.selected == "opengles2" ? "OpenGL ES 2" : graphics.selected;
}

std::string Describe(const Graphics& graphics) {
    std::string text = "2D interface: renderer requested " + graphics.requested + ", selected " + graphics.selected + ", hardware acceleration " + (graphics.accelerated ? "yes" : "no");
    text += ", GPU " + (graphics.adapter.empty() ? std::string("none") : graphics.adapter);
    text += ", VSync " + std::string(graphics.vsync ? "on" : "off");
    text += ", software fallback " + (graphics.fallback.empty() ? std::string("no") : "yes: " + graphics.fallback);
    return text;
}

}  // namespace ito
