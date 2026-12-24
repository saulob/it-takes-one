// The launcher's three pages.
#pragma once

#include <functional>
#include <string>

#include <trg/launcher.h>

#include "bug_report.h"
#include "graphics.h"
#include "model.h"

namespace ito {

struct PageActions {
    std::function<void()> browse;                         // opens the system's folder picker
    std::function<void(const std::string& path)> reveal;  // shows a file or folder in Explorer
    std::function<void(const std::string& path)> open;    // opens a file with its program
};

struct AboutFacts {
    std::string version;      // of the mod
    std::string game;         // the version PLAY starts; empty without an installation
    std::string game_folder;  // of that installation
    std::string renderer;     // of this window, not of the game
};

AboutFacts AboutFactsOf(const std::string& version, const Model& model, const Graphics& graphics);

void DrawPlayPage(trg::Ui& ui, Model& model, const PageActions& actions);
void DrawBugReportPage(trg::Ui& ui, BugReport& report, const PageActions& actions);
void DrawMyReports(trg::Ui& ui, BugReport& report);
void DrawAboutPage(trg::Ui& ui, const AboutFacts& facts, const std::string& licenses, const Folders& folders, const PageActions& actions);

// A line of help size in another colour.
void HelpLine(const ImVec4& color, const std::string& text, bool wrap = false);

}  // namespace ito
