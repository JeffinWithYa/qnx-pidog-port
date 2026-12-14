// SPDX-License-Identifier: MIT
#include "dog_lab.hpp"

#include <cerrno>
#include <cstdlib>
#include <fcntl.h>
#include <stdexcept>
#include <sys/iomgr.h>
#include <sys/iomsg.h>
#include <sys/neutrino.h>
#include <system_error>
#include <thread>
#include <unistd.h>

extern "C" {
int pidog_i2c_speed(int, unsigned);
int pidog_i2c_send(int, unsigned, const std::uint8_t*, unsigned);
int pidog_i2c_recv(int, unsigned, std::uint8_t*, unsigned);
int pidog_i2c_read_register(int, unsigned, std::uint8_t, std::uint8_t*, unsigned);
int pidog_spi_configure(int, unsigned);
int pidog_spi_exchange(int, std::uint8_t*, unsigned);
}

namespace dog {
namespace {
using namespace std::chrono_literals;
void check(int status, const char* operation)
{
    if (status) throw std::system_error(status, std::generic_category(), operation);
}

void bound_transfer()
{
    const std::uint64_t wait_ns = 20'000'000;
    if (TimerTimeout(CLOCK_MONOTONIC, _NTO_TIMEOUT_SEND | _NTO_TIMEOUT_REPLY,
                     nullptr, &wait_ns, nullptr) == -1) check(errno, "TimerTimeout");
}

class Device {
public:
    Device(const char* setting, const char* fallback) : setting_(setting), fallback_(fallback) {}
    ~Device() { if (fd_ != -1) close(fd_); }
    Device(const Device&) = delete;
    Device& operator=(const Device&) = delete;
    int get()
    {
        if (fd_ == -1) {
            const char* path = std::getenv(setting_);
            if (!path) path = fallback_;
            fd_ = open(path, O_RDWR | O_CLOEXEC);
            if (fd_ == -1) check(errno, path);
        }
        return fd_;
    }
private:
    const char* setting_;
    const char* fallback_;
    int fd_ = -1;
};

// Pi Quick Start GPIO message ABI, documented in QNX's Raspberry-Pi-Hardware-Component-Samples.
enum GpioOp { select_function = 0, write_level = 2, read_level = 3, set_pull = 7 };
struct GpioMessage { _io_msg header; unsigned pin; unsigned value; };
constexpr unsigned rear = 27, front = 22, trigger = 4, echo = 17, busy = 6;

class QnxBoard final : public Board {
public:
    ~QnxBoard() override
    {
        for (unsigned pin : {rear, front, trigger, echo, busy}) {
            if (!used_[pin]) continue;
            try { gpio(select_function, pin, 0); gpio(set_pull, pin, 0); }
            catch (const std::system_error&) {} // continue releasing other GPIOs
        }
    }
    Pads touch() override
    {
        if (!used_[rear]) input(rear, 2); // BCM pull-up, both pads active low
        if (!used_[front]) input(front, 2);
        return {!gpio(read_level, rear), !gpio(read_level, front)};
    }

    std::optional<double> range_cm() override
    {
        if (!used_[echo]) input(echo);
        if (!used_[trigger]) {
            used_[trigger] = true;
            gpio(select_function, trigger, 1);
            gpio(write_level, trigger, 0);
        }
        std::this_thread::sleep_until(next_ping_);
        if (!wait_echo(false)) return std::nullopt;
        gpio(write_level, trigger, 1);
        const auto pulse_end = Clock::now() + 10us;
        while (Clock::now() < pulse_end) {} // shorter than a typical timer tick
        gpio(write_level, trigger, 0);
        const auto rise = wait_echo(true);
        const auto fall = rise ? wait_echo(false) : std::nullopt;
        next_ping_ = Clock::now() + 60ms;
        if (!rise || !fall) return std::nullopt;
        return std::chrono::duration<double>(*fall - *rise).count() * 17'150;
    }

    unsigned battery_adc() override
    {
        const int fd = i2c();
        const unsigned address = hat_address();
        const std::uint8_t request[]{0x13, 0, 0};
        bound_transfer();
        check(pidog_i2c_send(fd, address, request, 3), "request battery ADC");
        std::uint8_t high, low;
        bound_transfer();
        check(pidog_i2c_recv(fd, address, &high, 1), "battery high byte");
        bound_transfer();
        check(pidog_i2c_recv(fd, address, &low, 1), "battery low byte");
        return (high << 8) | low;
    }
    std::uint8_t imu_id() override
    {
        std::uint8_t id;
        read_register(0x36, 0x0f, &id, 1);
        return id;
    }
    ImuPacket imu_sample() override
    {
        ImuPacket sample{};
        read_register(0x36, 0x00, sample.data(), sample.size());
        return sample;
    }
    std::optional<EarPacket> ears() override
    {
        const int fd = spi_.get();
        bound_transfer();
        check(pidog_spi_configure(fd, 10'000'000), "DCMD_SPI_SET_CONFIG");
        reset_ears();
        const auto end = Clock::now() + 2s;
        while (gpio(read_level, busy)) {
            if (Clock::now() >= end) return std::nullopt;
            pause(10ms);
        }
        EarPacket packet{};
        bound_transfer();
        check(pidog_spi_exchange(fd, packet.data(), packet.size()), "DCMD_SPI_DATA_XCHNG");
        reset_ears();
        return packet;
    }
    unsigned hat_address() override { return find_hat(i2c()); }
    void write(unsigned address, const std::uint8_t* data, unsigned size) override
    {
        const int fd = i2c();
        bound_transfer();
        check(pidog_i2c_send(fd, address, data, size), "I2C write");
    }
    void read_register(unsigned address, std::uint8_t reg, std::uint8_t* data, unsigned size) override
    {
        const int fd = i2c();
        bound_transfer();
        check(pidog_i2c_read_register(fd, address, reg, data, size), "I2C register read");
    }
    void pause(std::chrono::milliseconds duration) override { std::this_thread::sleep_for(duration); }
private:
    unsigned gpio(GpioOp operation, unsigned pin, unsigned value = 0)
    {
        GpioMessage message{};
        message.header.type = _IO_MSG;
        message.header.mgrid = _IOMGR_PRIVATE_BASE + 35;
        message.header.subtype = operation;
        message.pin = pin;
        const bool reads = operation == read_level;
        message.value = reads ? 1u : value;
        const int fd = gpio_.get();
        bound_transfer();
        if (MsgSend(fd, &message, sizeof(message), reads ? &message : nullptr,
                    reads ? sizeof(message) : 0) == -1) check(errno, "GPIO MsgSend");
        return message.value;
    }
    void input(unsigned pin, unsigned pull = 0)
    {
        used_[pin] = true;
        gpio(select_function, pin, 0);
        gpio(set_pull, pin, pull);
    }
    std::optional<Clock::time_point> wait_echo(bool high)
    {
        const auto end = Clock::now() + 17ms;
        while (Clock::now() < end) {
            if (static_cast<bool>(gpio(read_level, echo)) == high) {
                const auto sampled = Clock::now();
                if (sampled <= end) return sampled;
                break;
            }
        }
        return std::nullopt;
    }
    void reset_ears()
    {
        used_[busy] = true;
        gpio(select_function, busy, 1);
        gpio(write_level, busy, 1);
        pause(10ms);
        input(busy);
    }
    int i2c()
    {
        const int fd = bus_.get();
        if (!bus_ready_) {
            bound_transfer();
            check(pidog_i2c_speed(fd, 100'000), "DCMD_I2C_SET_BUS_SPEED");
            bus_ready_ = true;
        }
        return fd;
    }
    unsigned find_hat(int fd)
    {
        if (const char* setting = std::getenv("PIDOG_HAT_ADDRESS")) {
            char* end;
            const long address = std::strtol(setting, &end, 0);
            if (end == setting || *end || address < 0 || address > 0x7f)
                throw std::runtime_error("expected a 7-bit PIDOG_HAT_ADDRESS");
            return static_cast<unsigned>(address);
        }
        for (unsigned address : {0x14, 0x15, 0x16}) {
            const std::uint8_t probe = 0;
            bound_transfer();
            const int status = pidog_i2c_send(fd, address, &probe, 1);
            if (!status) return address;
            if (status != ENXIO && status != ENODEV && status != EIO) check(status, "probe HAT");
        }
        throw std::runtime_error("Robot HAT did not respond");
    }
    Device gpio_{"PIDOG_GPIO", "/dev/gpio/msg"};
    Device bus_{"PIDOG_I2C", "/dev/i2c1"};
    Device spi_{"PIDOG_SPI", "/dev/io-spi/spi0/dev0"};
    std::array<bool, 28> used_{};
    bool bus_ready_ = false;
    Clock::time_point next_ping_{};
};
} // namespace
std::unique_ptr<Board> qnx_board() { return std::make_unique<QnxBoard>(); }
} // namespace dog
