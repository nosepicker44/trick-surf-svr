#pragma once
#include <filesystem>
#include <string>

namespace tricksurf
{
struct Credit
{
    std::string title, player;
};
Credit replay_credit(const std::filesystem::path &file);
}
