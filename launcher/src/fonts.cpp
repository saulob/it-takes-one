#include "fonts.h"

#include <system_error>

#include "updater/update_paths.h"

namespace ito {
namespace {

#ifndef _WIN32
// DejaVu Sans fills its size more than Segoe UI, for which the pages are laid out: this gives both the same letter height.
constexpr float kDejaVuScale = 0.8f, kSemiboldScale = 0.74f;

bool LoadDejaVu(const std::filesystem::path& folder, trg::Fonts& fonts) {
    const std::filesystem::path regular = folder / "DejaVuSans.ttf", bold = folder / "DejaVuSans-Bold.ttf";
    std::error_code ignored;
    if (!std::filesystem::is_regular_file(regular, ignored) || !std::filesystem::is_regular_file(bold, ignored)) return false;
    ImFontAtlas& atlas = *ImGui::GetIO().Fonts;
    ImFontConfig config;
    config.ExtraSizeScale = kDejaVuScale;
    fonts.size = trg::layout::kTextBody;
    fonts.regular = atlas.AddFontFromFileTTF(trg::update::Utf8Path(regular).c_str(), fonts.size, &config);
    fonts.bold = atlas.AddFontFromFileTTF(trg::update::Utf8Path(bold).c_str(), fonts.size, &config);
    config.ExtraSizeScale = kSemiboldScale;
    fonts.semibold = atlas.AddFontFromFileTTF(trg::update::Utf8Path(bold).c_str(), fonts.size, &config);
    ImGui::GetIO().FontDefault = fonts.regular;
    return fonts.regular && fonts.bold && fonts.semibold;
}
#endif

}  // namespace

trg::Fonts LoadFonts([[maybe_unused]] const std::filesystem::path& resources) {
#ifndef _WIN32
    trg::Fonts fonts;
    for (const std::filesystem::path& folder : {resources / "fonts", std::filesystem::path("/usr/share/fonts/truetype/dejavu"), std::filesystem::path("/usr/share/fonts/TTF")}) {
        if (LoadDejaVu(folder, fonts)) return fonts;
    }
#endif
    return trg::LoadSystemFonts(trg::layout::kTextBody);
}

}  // namespace ito
