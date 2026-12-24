#include "graphics.h"

#include <windows.h>

#include <d3d11.h>
#include <dxgi.h>

#include <SDL3/SDL.h>

#include "process.h"

namespace ito {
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

std::string RendererName(const Graphics& graphics) {
    if (graphics.selected == SDL_SOFTWARE_RENDERER) return graphics.fallback.empty() ? "Software (CPU)" : "Software (CPU fallback)";
    return graphics.selected == "direct3d11" ? "Direct3D 11" : graphics.selected;
}

std::string Describe(const Graphics& graphics) {
    std::string text = "2D interface: renderer requested " + graphics.requested + ", selected " + graphics.selected + ", hardware acceleration " + (graphics.accelerated ? "yes" : "no");
    text += ", GPU " + (graphics.adapter.empty() ? std::string("none") : graphics.adapter);
    text += ", VSync " + std::string(graphics.vsync ? "on" : "off");
    text += ", software fallback " + (graphics.fallback.empty() ? std::string("no") : "yes: " + graphics.fallback);
    return text;
}

}  // namespace ito
