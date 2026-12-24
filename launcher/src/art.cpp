#include "art.h"

#include <algorithm>
#include <cmath>
#include <utility>

#include <trg/headers.h>

#include "header_art.h"
#include "info.h"

namespace ito {
namespace {

constexpr ImU32 kCream = IM_COL32(255, 252, 223, 255);
constexpr ImU32 kYellow = IM_COL32(255, 216, 74, 255);
constexpr ImU32 kGold = IM_COL32(246, 171, 32, 255);
constexpr ImU32 kRed = IM_COL32(186, 48, 32, 255);
constexpr ImU32 kDeepRed = IM_COL32(146, 34, 22, 255);
constexpr ImU32 kBrown = IM_COL32(112, 43, 22, 255);

ImVec4 Color(ImU32 color) { return ImGui::ColorConvertU32ToFloat4(color); }

}  // namespace

trg::Theme LauncherTheme() {
    trg::Theme theme;
    theme.bg = Color(kCream);
    theme.panel = Color(IM_COL32(255, 248, 208, 255));
    theme.frame = Color(IM_COL32(255, 232, 143, 255));
    theme.frame_hot = Color(kYellow);
    theme.frame_active = Color(kGold);
    theme.popup = Color(kCream);
    theme.accent = Color(kRed);
    theme.accent_hot = Color(IM_COL32(206, 58, 40, 255));
    theme.on_accent = Color(kCream);
    theme.text = Color(kBrown);
    theme.dim = Color(IM_COL32(134, 70, 42, 255));
    theme.border_row = Color(IM_COL32(243, 218, 142, 255));
    theme.border_panel = Color(IM_COL32(246, 206, 104, 255));
    theme.good = Color(IM_COL32(255, 224, 110, 255));
    theme.warn = Color(IM_COL32(250, 214, 190, 255));
    theme.good_dot = Color(kBrown);
    theme.warn_dot = Color(kRed);
    theme.accent_active = Color(kDeepRed);
    theme.focus = Color(kDeepRed);
    return theme;
}

ImVec4 TitleColor() { return Color(kBrown); }
ImVec4 SubtitleColor() { return Color(kDeepRed); }

std::vector<trg::SubtitleSegment> HeaderSubtitle(const std::string& version) {
    return {{"SOLO CAMPAIGN MOD   \xC2\xB7   ", ""}, {"v" + version + "   \xC2\xB7   ", ""}, {"BY SAULOB", kDeveloperUrl}};
}

trg::HeaderPainter LauncherHeader(std::function<ImTextureID(int width, int height)> art) {
    const trg::HeaderPainter gradient = trg::headers::Gradient(IM_COL32(255, 248, 214, 255), IM_COL32(255, 214, 84, 255),
                                                               IM_COL32(249, 190, 56, 255), IM_COL32(255, 232, 146, 255));
    return [gradient, art = std::move(art)](const trg::HeaderContext& c) {
        gradient(c);
        if (art) {
            const HeaderArtRect rect = PlaceHeaderArt(c.min.y, c.max.x - c.reserved_right, c.max.y, kHeaderArtAspect);
            const float density = std::max(ImGui::GetIO().DisplayFramebufferScale.x, 1.0f);
            const ImTextureID texture = art(static_cast<int>((rect.max_x - rect.min_x) * density + 0.5f),
                                            static_cast<int>((rect.max_y - rect.min_y) * density + 0.5f));
            if (texture != ImTextureID{}) {
                for (const HeaderArtStrip& strip : SplitHeaderArt(rect))
                    c.draw->AddImage(ImTextureRef(texture), ImVec2(strip.min_x, rect.min_y), ImVec2(strip.max_x, rect.max_y),
                                     ImVec2(strip.min_u, 0.0f), ImVec2(strip.max_u, 1.0f));
            }
        }
        const float band = std::max(1.0f, std::floor(4.0f * c.scale));
        c.draw->AddRectFilled(ImVec2(c.min.x, c.max.y - band), c.max, kGold);
    };
}

}  // namespace ito
