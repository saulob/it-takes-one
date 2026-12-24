// The launcher's own look: warm paper and wood, and the header with its picture.
#pragma once

#include <functional>
#include <string>
#include <vector>

#include <trg/launcher.h>

namespace ito {

inline constexpr char kHeaderTitle[] = "IT TAKES ONE";

trg::Theme LauncherTheme();
ImVec4 TitleColor();
ImVec4 SubtitleColor();
std::vector<trg::SubtitleSegment> HeaderSubtitle(const std::string& version);
// `art` gives the picture's texture at the size asked for; while it gives none, the gradient stands alone.
trg::HeaderPainter LauncherHeader(std::function<ImTextureID(int width, int height)> art);

}  // namespace ito
