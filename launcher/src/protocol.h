// Lines printed by tools/launcher_backend.py: "@ito\t<event>\tkey=value...", values with %25 %09 %0A %0D escapes.
#pragma once

#include <map>
#include <optional>
#include <string>
#include <string_view>

namespace ito {

struct Event {
    std::string name;
    std::map<std::string, std::string, std::less<>> values;

    std::string Text(std::string_view key) const;
    long long Number(std::string_view key) const;  // 0 when missing or not a number
};

std::string Unescape(std::string_view text);
std::optional<Event> ParseEvent(std::string_view line);  // nullopt for any other output

}  // namespace ito
