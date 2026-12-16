#include "credit.h"
#include "replay.h"
#include "../../deps/json11/json11.hpp"
#include <fstream>

namespace tricksurf
{
namespace
{
std::string without_folder_id(const std::filesystem::path &dir)
{
    auto s = utf8_path(dir.filename());
    auto bracket = s.rfind(" [");
    if (bracket == std::string::npos || !bracket || s.back() != ']' || bracket + 3 >= s.size() ||
        s.find_first_not_of("0123456789", bracket + 2) != s.size() - 1)
        return {};
    return s.substr(0, bracket);
}
}

Credit replay_credit(const std::filesystem::path &file)
{
    auto name = utf8_path(file.filename());
    auto ext = utf8_path(file.extension());
    for (auto &c : ext)
        if (c >= 'A' && c <= 'Z') c += 'a' - 'A';
    Credit fallback{ext == ".replay" ? utf8_path(file.stem()) : name, {}};
    auto player_dir = file.parent_path();
    auto record = player_dir / "record.json";
    std::error_code ec;
    auto bytes = std::filesystem::file_size(record, ec);
    if (!ec)
    {
        // A sibling replay can share this directory. Only its own record may supply a credit.
        if (bytes > 65536) return fallback;
        std::string json(static_cast<size_t>(bytes), '\0'), error;
        std::ifstream input(record, std::ios::binary);
        if (!input.read(json.data(), static_cast<std::streamsize>(bytes))) return fallback;
        if (json.compare(0, 3, "\xEF\xBB\xBF") == 0) json.erase(0, 3);
        auto row = json11::Json::parse(json, error);
        const auto &path = row["replay_path"].string_value();
        const auto &title = row["trick"].string_value(), &player = row["player"].string_value();
        if (error.empty() && path.substr(path.find_last_of("/\\") + 1) == name &&
            !title.empty() && !player.empty() && title.find('\0') == title.npos && player.find('\0') == player.npos)
            return {title, player};
        return fallback;
    }
    // Recover the collection's display names if a record sidecar was omitted on export.
    auto trick_dir = player_dir.parent_path();
    auto tier = utf8_path(trick_dir.parent_path().filename());
    if (ec == std::errc::no_such_file_or_directory && tier.rfind("Tier ", 0) == 0 &&
        tier.size() > 5 && tier.find_first_not_of("0123456789", 5) == tier.npos &&
        fallback.title.size() == 32 && fallback.title.find_first_not_of("0123456789abcdefABCDEF") == name.npos)
    {
        auto title = without_folder_id(trick_dir), player = without_folder_id(player_dir);
        if (!title.empty() && !player.empty()) return {title, player};
    }
    return fallback;
}
}
