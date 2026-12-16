#include "../src/tricksurf/credit.h"
#include "../deps/json11/json11.hpp"
#include <cassert>
#include <fstream>
#include <iostream>

namespace fs = std::filesystem;
int main(int argc, char **argv)
{
    if (argc < 2) return 1;
    auto root = fs::path(argv[1]);
    fs::create_directories(root);
    auto plain = tricksurf::replay_credit(root / "First.run.REPLAY");
    assert(plain.title == "First.run" && plain.player.empty());

    auto dir = root / "Tier 8" / "The Trick [37]" / "Surfer [7]";
    fs::create_directories(dir);
    auto file = dir / "0123456789abcdef0123456789abcdef.replay";
    auto sidecar = dir / "record.json";
    fs::remove(sidecar);
    auto folders = tricksurf::replay_credit(file);
    assert(folders.title == "The Trick" && folders.player == "Surfer");

    std::ofstream(sidecar) << R"({"trick":"A: \"B\"","player":"\u041c","replay_path":"catalog/0123456789abcdef0123456789abcdef.replay"})";
    auto exact = tricksurf::replay_credit(file);
    assert(exact.title == "A: \"B\"" && exact.player == "\xd0\x9c");
    auto other = tricksurf::replay_credit(dir / "Other.replay");
    assert(other.title == "Other" && other.player.empty());
    std::ofstream(sidecar) << "{";
    assert(tricksurf::replay_credit(file).title == file.stem().string());

    if (argc == 3)
    {
        auto collection = fs::u8path(argv[2]);
        std::ifstream in(collection / "records.json");
        std::string json{std::istreambuf_iterator<char>(in), {}}, error;
        auto index = json11::Json::parse(json, error);
        assert(error.empty() && index.is_array());
        unsigned checked = 0;
        for (const auto &row : index.array_items())
        {
            if (row["status"].string_value() != "downloaded") continue;
            auto replay = collection / fs::u8path(row["replay_path"].string_value());
            auto credit = tricksurf::replay_credit(replay);
            assert(credit.title == row["trick"].string_value() && credit.player == row["player"].string_value());
            ++checked;
        }
        assert(checked);
        std::cout << "Verified " << checked << " trick and surfer credits\n";
    }
}
