#pragma once

#include <bit>
#include <cstring>

#include <semu/memory/memory_service.hpp>

namespace semu::mem {

inline bool valid_width(std::uint64_t bytes) {
    return std::has_single_bit(bytes) && bytes <= sizeof(MemValue);
}

inline void extend(MemValue& value, MemWidthInfo width) {
    if (width.bytes >= 4) return;
    const auto bits = 8 * width.bytes;
    const std::uint32_t sign = width.sign_extend ? 1u << (bits - 1) : 0;
    value[0] = ((value[0] & ((1u << bits) - 1)) ^ sign) - sign;
}

inline MemValue load(const std::uint8_t* src, std::uint64_t bytes) {
    MemValue value{};
    if constexpr (std::endian::native == std::endian::little) {
        std::memcpy(value.data(), src, bytes);
    } else {
        for (unsigned i = 0; i < bytes; ++i)
            value[i / 4] |= std::uint32_t{src[i]} << (8 * (i % 4));
    }
    return value;
}

inline void store(std::uint8_t* dst, const MemValue& value, std::uint64_t bytes) {
    if constexpr (std::endian::native == std::endian::little) {
        std::memcpy(dst, value.data(), bytes);
    } else {
        for (unsigned i = 0; i < bytes; ++i)
            dst[i] = static_cast<std::uint8_t>(value[i / 4] >> (8 * (i % 4)));
    }
}

Status validate(AtomicOperation operation, std::uint64_t width, const MemValue* compare);
MemValue reduce(AtomicOperation operation, std::uint64_t width, const MemValue& previous,
                const MemValue& operand, const MemValue* compare);

}  // namespace semu::mem
