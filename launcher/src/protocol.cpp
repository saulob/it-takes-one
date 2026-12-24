#include "protocol.h"

#include <charconv>

namespace ito {

std::string Event::Text(std::string_view key) const {
    const auto found = values.find(key);
    return found == values.end() ? std::string() : found->second;
}

long long Event::Number(std::string_view key) const {
    const std::string text = Text(key);
    long long value = 0;
    const auto [end, error] = std::from_chars(text.data(), text.data() + text.size(), value);
    return error == std::errc() && end == text.data() + text.size() ? value : 0;
}

std::string Unescape(std::string_view text) {
    std::string out;
    out.reserve(text.size());
    for (size_t i = 0; i < text.size(); ++i) {
        const std::string_view code = text[i] == '%' ? text.substr(i, 3) : std::string_view();
        const char decoded = code == "%25" ? '%' : code == "%09" ? '\t' : code == "%0A" ? '\n' : code == "%0D" ? '\r' : '\0';
        out += decoded ? decoded : text[i];
        if (decoded) i += 2;
    }
    return out;
}

std::optional<Event> ParseEvent(std::string_view line) {
    constexpr std::string_view kPrefix = "@ito\t";
    while (!line.empty() && (line.back() == '\r' || line.back() == '\n')) line.remove_suffix(1);
    if (!line.starts_with(kPrefix)) return std::nullopt;
    line.remove_prefix(kPrefix.size());
    Event event;
    for (bool first = true; !line.empty() || first; first = false) {
        const size_t end = line.find('\t');
        const std::string_view field = line.substr(0, end);
        line.remove_prefix(end == std::string_view::npos ? line.size() : end + 1);
        if (first) {
            event.name = field;
            continue;
        }
        const size_t equals = field.find('=');
        if (equals != std::string_view::npos) event.values.insert_or_assign(std::string(field.substr(0, equals)), Unescape(field.substr(equals + 1)));
    }
    if (event.name.empty()) return std::nullopt;
    return event;
}

}  // namespace ito
