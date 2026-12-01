// SPDX-License-Identifier: MIT
#include <cmath>
#include <cstdint>
#include <fstream>
#include <iostream>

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
} // namespace

int main(int argc, char** argv)
{
    if (argc != 2) {
        std::cerr << "usage: pidog-chime OUTPUT.wav\n";
        return 2;
    }
    try {
        std::ofstream file;
        file.exceptions(std::ios::failbit | std::ios::badbit);
        file.open(argv[1], std::ios::binary);
        write_chime(file);
        file.close();
        std::cout << frames << " frames, " << rate << " Hz, mono S16_LE\n";
    } catch (const std::ios_base::failure& error) {
        std::cerr << argv[1] << ": " << error.what() << '\n';
        return 1;
    }
}
