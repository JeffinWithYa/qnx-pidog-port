/* SPDX-License-Identifier: MIT */
#include <devctl.h>
#include <errno.h>
#include <hw/i2c.h>
#include <hw/io-spi.h>
#include <stdint.h>
#include <string.h>

enum { MAX_TRANSFER = 256 };

int pidog_i2c_speed(int fd, unsigned hz)
{
    return devctl(fd, DCMD_I2C_SET_BUS_SPEED, &hz, sizeof(hz), NULL);
}

int pidog_i2c_send(int fd, unsigned address, const uint8_t *bytes, unsigned size)
{
    struct { i2c_send_t header; uint8_t data[MAX_TRANSFER]; } message;
    if (address > 0x7f || !bytes || size == 0 || size > MAX_TRANSFER) {
        return EINVAL;
    }
    message.header = (i2c_send_t){ .slave = {address, I2C_ADDRFMT_7BIT},
                                  .len = size, .stop = 1 };
    memcpy(message.data, bytes, size);
    return devctl(fd, DCMD_I2C_SEND, &message, sizeof(message.header) + size, NULL);
}

int pidog_i2c_recv(int fd, unsigned address, uint8_t *bytes, unsigned size)
{
    struct { i2c_recv_t header; uint8_t data[MAX_TRANSFER]; } message = {0};
    if (address > 0x7f || !bytes || size == 0 || size > MAX_TRANSFER) {
        return EINVAL;
    }
    message.header = (i2c_recv_t){ .slave = {address, I2C_ADDRFMT_7BIT},
                                  .len = size, .stop = 1 };
    int status = devctl(fd, DCMD_I2C_RECV, &message, sizeof(message.header) + size, NULL);
    if (status == 0) {
        memcpy(bytes, message.data, size);
    }
    return status;
}

int pidog_i2c_read_register(int fd, unsigned address, uint8_t reg,
                            uint8_t *bytes, unsigned size)
{
    struct { i2c_sendrecv_t header; uint8_t data[MAX_TRANSFER]; } message = {0};
    if (address > 0x7f || !bytes || size == 0 || size > MAX_TRANSFER) {
        return EINVAL;
    }
    message.header = (i2c_sendrecv_t){ .slave = {address, I2C_ADDRFMT_7BIT},
                                      .send_len = 1, .recv_len = size, .stop = 1 };
    message.data[0] = reg;
    int status = devctl(fd, DCMD_I2C_SENDRECV, &message, sizeof(message.header) + size, NULL);
    if (status == 0) {
        memcpy(bytes, message.data, size);
    }
    return status;
}

int pidog_spi_configure(int fd, unsigned hz)
{
    spi_cfg_t config = { .mode = SPI_MODE_WORD_WIDTH_8 | SPI_MODE_BODER_MSB,
                         .clock_rate = hz };
    return devctl(fd, DCMD_SPI_SET_CONFIG, &config, sizeof(config), NULL);
}

int pidog_spi_exchange(int fd, uint8_t *bytes, unsigned size)
{
    /* The SDK declares the header's payload as a zero-length array. */
    _Alignas(spi_xchng_t) uint8_t storage[sizeof(spi_xchng_t) + MAX_TRANSFER];
    if (!bytes || size == 0 || size > MAX_TRANSFER) {
        return EINVAL;
    }
    spi_xchng_t *message = (spi_xchng_t *)storage;
    message->nbytes = size;
    memcpy(message->data, bytes, size);
    int status = devctl(fd, DCMD_SPI_DATA_XCHNG, message, sizeof(*message) + size, NULL);
    if (status == 0) {
        memcpy(bytes, message->data, size);
    }
    return status;
}
