#include "icons.h"

#include <SDL3/SDL.h>

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <utility>

#include "header_art.h"

namespace ito {

extern const uint8_t kHeartPng[];
extern const size_t kHeartPngSize;
extern const uint8_t kHeaderArtPng[];
extern const size_t kHeaderArtPngSize;

namespace {

constexpr float kGrid = 24.0f, kStroke = 1.0f;  // half of a line's width

float Line(float x, float y, float x0, float y0, float x1, float y1) {
    const float dx = x1 - x0, dy = y1 - y0;
    const float t = std::clamp(((x - x0) * dx + (y - y0) * dy) / std::max(dx * dx + dy * dy, 0.001f), 0.0f, 1.0f);
    return std::hypot(x - x0 - t * dx, y - y0 - t * dy) - kStroke;
}

float Ring(float x, float y, float cx, float cy, float radius) { return std::abs(std::hypot(x - cx, y - cy) - radius) - kStroke; }

// Below zero inside the drawing, on a grid of 24.
float Distance(PageIcon icon, float x, float y) {
    if (icon == PageIcon::kPlay) return std::min({Line(x, y, 6, 4, 19, 12), Line(x, y, 19, 12, 6, 20), Line(x, y, 6, 20, 6, 4)});
    if (icon == PageIcon::kAbout) return std::min({Ring(x, y, 12, 12, 9.5f), Line(x, y, 12, 11, 12, 16.5f), std::hypot(x - 12, y - 7.5f) - 1.4f});
    const float side = std::abs(x - 12);
    const float body = std::abs(std::hypot((x - 12) / 5.0f, (y - 14) / 7.0f) - 1.0f) * 5.5f - kStroke;
    return std::min({body, Line(side, y, 0, 8, 0, 20), Line(side, y, 5, 14, 9.5f, 14), Line(side, y, 4.4f, 10.5f, 8.5f, 7), Line(side, y, 4.4f, 17.5f, 8.5f, 21),
                     Line(side, y, 1.5f, 7, 4, 3)});
}

SDL_Texture* Upload(SDL_Renderer* renderer, SDL_Surface* surface) {
    if (!surface) return nullptr;
    SDL_Texture* texture = SDL_CreateTextureFromSurface(renderer, surface);
    SDL_DestroySurface(surface);
    return texture;
}

SDL_Surface* Decode(const uint8_t* png, size_t size) {
    SDL_Surface* decoded = SDL_LoadPNG_IO(SDL_IOFromConstMem(png, size), true);
    SDL_Surface* surface = decoded ? SDL_ConvertSurface(decoded, SDL_PIXELFORMAT_RGBA32) : nullptr;
    SDL_DestroySurface(decoded);
    return surface;
}

Picture Pixels(SDL_Surface* surface) {
    Picture picture;
    if (!surface) return picture;
    picture.width = surface->w;
    picture.height = surface->h;
    for (int y = 0; y < surface->h; ++y) {
        const uint8_t* row = static_cast<const uint8_t*>(surface->pixels) + y * surface->pitch;
        picture.rgba.insert(picture.rgba.end(), row, row + surface->w * 4);
    }
    SDL_DestroySurface(surface);
    return picture;
}

ImTextureID Id(SDL_Texture* texture) { return reinterpret_cast<ImTextureID>(texture); }

}  // namespace

Icons::~Icons() { Forget(); }

void Icons::Forget() {
    if (heart_) SDL_DestroyTexture(std::exchange(heart_, nullptr));
    if (header_) SDL_DestroyTexture(std::exchange(header_, nullptr));
    header_width_ = header_height_ = 0;
    for (const auto& [key, texture] : pages_) {
        if (texture) SDL_DestroyTexture(texture);
    }
    pages_.clear();
}

ImTextureID Icons::Heart() {
    if (heart_) return Id(heart_);
    SDL_Surface* surface = Decode(kHeartPng, kHeartPngSize);
    // Transparent texels are white too, so linear filtering does not darken the heart's edge.
    for (int y = 0; surface && y < surface->h; ++y) {
        uint8_t* row = static_cast<uint8_t*>(surface->pixels) + y * surface->pitch;
        for (int x = 0; x < surface->w; ++x, row += 4) {
            if (row[3] == 0) row[0] = row[1] = row[2] = 255;
        }
    }
    return Id(heart_ = Upload(renderer_, surface));
}

ImTextureID Icons::HeaderArt(int width, int height) {
    if (width == header_width_ && height == header_height_) return Id(header_);
    if (header_) SDL_DestroyTexture(std::exchange(header_, nullptr));
    header_width_ = width;
    header_height_ = height;
    if (!art_) art_ = Pixels(Decode(kHeaderArtPng, kHeaderArtPngSize));
    std::vector<uint8_t> scaled = ScaleArtRgba(art_->rgba.data(), art_->width, art_->height, width, height);
    if (!scaled.empty()) header_ = Upload(renderer_, SDL_CreateSurfaceFrom(width, height, SDL_PIXELFORMAT_RGBA32, scaled.data(), width * 4));
    return Id(header_);
}

ImTextureID Icons::Page(PageIcon icon, int pixels) {
    pixels = std::clamp(pixels, 8, 256);
    const auto [found, added] = pages_.try_emplace({icon, pixels}, nullptr);
    if (!added) return Id(found->second);
    SDL_Surface* surface = SDL_CreateSurface(pixels, pixels, SDL_PIXELFORMAT_RGBA32);
    const float unit = kGrid / static_cast<float>(pixels);
    for (int y = 0; surface && y < pixels; ++y) {
        uint8_t* row = static_cast<uint8_t*>(surface->pixels) + y * surface->pitch;
        for (int x = 0; x < pixels; ++x, row += 4) {
            const float distance = Distance(icon, (static_cast<float>(x) + 0.5f) * unit, (static_cast<float>(y) + 0.5f) * unit);
            row[0] = row[1] = row[2] = 255;
            row[3] = static_cast<uint8_t>(std::clamp(0.5f - distance / unit, 0.0f, 1.0f) * 255.0f + 0.5f);
        }
    }
    return Id(found->second = Upload(renderer_, surface));
}

}  // namespace ito
