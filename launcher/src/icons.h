// The launcher's pictures as textures of one renderer: the sponsor heart, the sidebar's drawings and the header art.
#pragma once

#include <cstdint>
#include <map>
#include <optional>
#include <utility>
#include <vector>

#include <imgui.h>

struct SDL_Renderer;
struct SDL_Texture;

namespace ito {

enum class PageIcon { kPlay, kBug, kAbout };

struct Picture {
    std::vector<uint8_t> rgba;  // empty when it could not be decoded
    int width = 0, height = 0;
};

class Icons {
public:
    explicit Icons(SDL_Renderer* renderer) : renderer_(renderer) {}
    ~Icons();  // before the renderer goes
    Icons(const Icons&) = delete;
    Icons& operator=(const Icons&) = delete;
    void Forget();  // they are made again when they are next drawn

    ImTextureID Heart();
    ImTextureID Page(PageIcon icon, int pixels);  // white, for the sidebar to tint
    ImTextureID HeaderArt(int width, int height);

private:
    SDL_Renderer* renderer_;
    SDL_Texture* heart_ = nullptr;
    SDL_Texture* header_ = nullptr;
    int header_width_ = 0, header_height_ = 0;
    std::optional<Picture> art_;  // decoded once
    std::map<std::pair<PageIcon, int>, SDL_Texture*> pages_;
};

}  // namespace ito
