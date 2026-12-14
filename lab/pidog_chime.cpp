// SPDX-License-Identifier: MIT
#include <cmath>
#include <cstdint>
#include <fstream>
#include <iostream>
#include <algorithm>
#include <stdexcept>
#include <string>

namespace {
constexpr unsigned rate = 16000;
constexpr unsigned frames = rate / 5;

void little_endian(std::ostream& out, std::uint32_t value, unsigned bytes)
{
    for (unsigned i = 0; i < bytes; ++i) {
        out.put(static_cast<char>((value >> (8 * i)) & 0xff));
    }
}

void write_chime(std::ostream& out)
{
    out.write("RIFF", 4);
    little_endian(out, 36 + 2 * frames, 4);
    out.write("WAVEfmt ", 8);
    little_endian(out, 16, 4);
    little_endian(out, 1, 2); // PCM
    little_endian(out, 1, 2); // mono
    little_endian(out, rate, 4);
    little_endian(out, 2 * rate, 4);
    little_endian(out, 2, 2);
    little_endian(out, 16, 2);
    out.write("data", 4);
    little_endian(out, 2 * frames, 4);

    constexpr double pi = 3.141592653589793;
    for (unsigned i = 0; i < frames; ++i) {
        const double envelope = std::sin(pi * i / (frames - 1));
        const double wave = std::sin(2 * pi * 660 * i / rate);
        const auto pcm = static_cast<std::int16_t>(6000 * envelope * wave);
        little_endian(out, static_cast<std::uint16_t>(pcm), 2);
    }
}

std::uint32_t read_le(std::istream& in, unsigned count)
{
    std::uint32_t result = 0;
    for (unsigned i = 0; i < count; ++i)
        result |= static_cast<std::uint32_t>(in.get()) << (8 * i);
    return result;
}

int peak(const char* path)
{
    std::ifstream in;
    in.exceptions(std::ios::failbit | std::ios::badbit);
    in.open(path, std::ios::binary);
    auto tag = [&]() {
        char bytes[4];
        in.read(bytes, 4);
        return std::string(bytes, 4);
    };
    if (tag() != "RIFF") throw std::runtime_error("expected RIFF");
    const auto size = read_le(in, 4);
    if (tag() != "WAVE" || size < 4) throw std::runtime_error("expected WAVE");
    bool pcm = false;
    for (auto left = size - 4; left >= 8;) {
        const auto chunk = tag();
        const auto bytes = read_le(in, 4);
        left -= 8;
        if (bytes > left || bytes + (bytes & 1) > left) break;
        const auto padded = bytes + (bytes & 1);
        if (chunk == "fmt " && bytes >= 16) {
            pcm = read_le(in, 2) == 1 && read_le(in, 2) == 1;
            if (!pcm) throw std::runtime_error("expected mono PCM");
            in.ignore(10);
            if (read_le(in, 2) != 16) throw std::runtime_error("expected 16-bit samples");
            in.ignore(padded - 16);
        } else if (chunk == "data" && pcm && bytes && !(bytes & 1)) {
            int maximum = 0;
            for (unsigned i = 0; i < bytes / 2; ++i) {
                const int word = read_le(in, 2);
                const int sample = word >= 0x8000 ? word - 0x10000 : word;
                maximum = std::max(maximum, std::abs(sample));
            }
            return maximum;
        } else in.ignore(padded);
        left -= padded;
    }
    throw std::runtime_error("missing or invalid PCM data");
}
} // namespace

int main(int argc, char** argv)
{
    const bool inspect = argc >= 2 && std::string(argv[1]) == "--peak";
    if (argc != (inspect ? 3 : 2)) {
        std::cerr << "usage: pidog-chime OUTPUT.wav | --peak INPUT.wav\n";
        return 2;
    }
    try {
        if (inspect) {
            const auto maximum = peak(argv[2]);
            std::cout << argv[2] << " peak=" << maximum << '\n';
            return 0;
        }
        std::ofstream file;
        file.exceptions(std::ios::failbit | std::ios::badbit);
        file.open(argv[1], std::ios::binary);
        write_chime(file);
        file.close();
        std::cout << frames << " frames, " << rate << " Hz, mono S16_LE\n";
    } catch (const std::exception& error) {
        std::cerr << argv[argc - 1] << ": " << error.what() << '\n';
        return 1;
    }
}
