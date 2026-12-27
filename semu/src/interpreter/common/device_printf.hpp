#pragma once

// Device printf formatting is independent of host ABI pointers and locale.
// The only read operation accepts a simulated base, byte offset and width.
// A device-supplied string is never used as a host format string.
#include <semu/core/status.hpp>

#include <algorithm>
#include <array>
#include <bit>
#include <charconv>
#include <cmath>
#include <cstdint>
#include <optional>
#include <string>
#include <string_view>
#include <utility>

namespace semu::device_printf {

inline constexpr std::size_t kOutputLimit = 1u << 20;
inline constexpr unsigned kStringLimit = 4096;
inline constexpr unsigned kMaxArguments = 32;
inline constexpr unsigned kFloatPrecisionLimit = 1024;

inline Status unsupported(std::string message) {
    return Status::failure(Error(ErrorCode::kNotSupported, "vprintf " + std::move(message)));
}

struct Field {
    bool alternate = false, space = false, plus = false, left = false, zero = false;
    unsigned width = 0;
    std::optional<unsigned> precision;
    unsigned bits = 32;
    char type = 0;
};

// Keep a bounded prefix. Padding can be much larger than host memory.
struct Output {
    std::size_t limit;
    std::string bytes;
    bool truncated = false;

    void append(std::string_view text) {
        const auto n = std::min(text.size(), limit - bytes.size());
        if (n) bytes.append(text.substr(0, n));
        truncated |= n < text.size();
    }
    void repeat(char c, std::size_t count) {
        const auto n = std::min(count, limit - bytes.size());
        if (n) bytes.append(n, c);
        truncated |= n < count;
    }
    void emit(const Field& f, std::string_view digits, std::string_view prefix = {},
              bool numeric = false, unsigned precision_zeros = 0) {
        const auto size = prefix.size() + digits.size() + precision_zeros;
        const auto pad = f.width > size ? f.width - size : 0;
        const bool zeros = numeric && f.zero && !f.left;
        if (!f.left && !zeros) repeat(' ', pad);
        append(prefix);
        if (zeros) repeat('0', pad);
        repeat('0', precision_zeros);
        append(digits);
        if (f.left) repeat(' ', pad);
    }
    void integer(const Field& f, std::uint64_t raw) {
        const char type = f.type;
        const bool sign = type == 'd' || type == 'i';
        const bool pointer = type == 'p';
        const auto base = type == 'o' ? 8 : (type == 'x' || type == 'X' || pointer) ? 16 : 10;
        const auto mask = UINT64_MAX >> (64 - f.bits);
        raw &= mask;
        const bool negative = sign && (raw >> (f.bits - 1));
        if (negative) raw = (-raw) & mask;
        if (pointer && !raw) return emit(f, "(nil)");
        std::array<char, 24> text{};
        const auto end = std::to_chars(text.data(), text.data() + text.size(), raw, base).ptr;
        if (type == 'X')
            for (auto p = text.data(); p != end; ++p)
                if (*p >= 'a' && *p <= 'f') *p -= 'a' - 'A';
        std::string_view digits{text.data(), static_cast<std::size_t>(end - text.data())};
        if (f.precision == 0 && !raw) digits = {};
        const auto precision = f.precision.value_or(0);
        const auto zeros = precision > digits.size() ? precision - digits.size() : 0;
        std::string_view prefix;
        if (sign) prefix = negative ? "-" : f.plus ? "+" : f.space ? " " : "";
        if (base == 16 && raw && (f.alternate || pointer)) prefix = type == 'X' ? "0X" : "0x";
        if (base == 8 && f.alternate && !zeros && (raw || digits.empty())) prefix = "0";
        emit(f, digits, prefix, !f.precision, zeros);
    }
    Status floating(const Field& f, double value) {
        if (f.precision.value_or(0) > kFloatPrecisionLimit)
            return unsupported("precision exceeds supported conversion range");
        const char type = f.type | 0x20;
        const auto style = type == 'a' ? std::chars_format::hex :
                           type == 'g' ? std::chars_format::general :
                           type == 'e' ? std::chars_format::scientific : std::chars_format::fixed;
        const auto precision = std::max(type == 'g' ? 1u : 0u, f.precision.value_or(6));
        std::array<char, kFloatPrecisionLimit + 336> buf{};
        auto first = buf.data(), last = first + buf.size();
        const auto result = type == 'a' && !f.precision
            ? std::to_chars(first, last, std::fabs(value), style)
            : std::to_chars(first, last, std::fabs(value), style, static_cast<int>(precision));
        if (result.ec != std::errc{}) return unsupported("floating conversion failed");
        std::string text(first, result.ptr);
        std::string prefix = std::signbit(value) ? "-" : f.plus ? "+" : f.space ? " " : "";
        if (std::isfinite(value)) {
            if (type == 'a') prefix += "0x";
            if (f.alternate) {
                auto end = text.find(type == 'a' ? 'p' : 'e');
                if (end == text.npos) end = text.size();
                if (text.find('.') == text.npos) text.insert(end++, 1, '.');
                if (type == 'g') {
                    unsigned significant = 0;
                    for (std::size_t i = 0; i < end; ++i)
                        if (text[i] != '.' && (significant || text[i] != '0')) ++significant;
                    significant = std::max(significant, 1u);
                    if (precision > significant) text.insert(end, precision - significant, '0');
                }
            }
        }
        if (type != f.type) {
            if (type == 'a' && std::isfinite(value)) prefix.back() = 'X';
            for (auto& c : text)
                if (c >= 'a' && c <= 'z') c -= 'a' - 'A';
        }
        emit(f, text, prefix, std::isfinite(value));
        return Status::success();
    }
};

// Read LP64 variadic arguments from the buffer built by nvcc. Each slot
// is naturally aligned, including a 4-byte hole before an odd double.
template <typename Read>
struct Call {
    Read read;
    std::uint64_t args;
    Output output;
    unsigned count = 0;
    unsigned offset = 0;

    Status string(std::uint64_t address, std::optional<unsigned> precision, std::string& text) {
        for (unsigned i = 0; i < kStringLimit; ++i) {
            if (i == precision) return Status::success();
            std::uint64_t value;
            if (auto st = read(address, i, 1, value); !st.ok()) return st;
            if (!value) return Status::success();
            text.push_back(static_cast<char>(value));
        }
        if (precision == kStringLimit) return Status::success();
        return unsupported("string exceeds 4096 bytes or lacks a terminator");
    }

    Status take(unsigned size, std::uint64_t& value) {
        if (!args) return Status::failure(Error(ErrorCode::kBadAddress, "vprintf missing arguments"));
        offset = (offset + size - 1) & ~(size - 1);
        if (auto st = read(args, offset, size, value); !st.ok()) return st;
        offset += size;
        ++count;
        return Status::success();
    }

    Status convert(Field f) {
        const char type = f.type;
        constexpr std::string_view integers = "diouxX";
        constexpr std::string_view floats = "fFeEgGaA";
        const bool fp = floats.find(type) != floats.npos;
        const bool integer = integers.find(type) != integers.npos;
        if (!integer && !fp && type != 'c' && type != 's' && type != 'p')
            return unsupported("invalid conversion specifier");
        if (!integer && !fp && f.bits != 32) return unsupported("unsupported size modifier");
        if (type == 's' || type == 'p' || fp) f.bits = 64;
        std::uint64_t raw;
        if (auto st = take(f.bits == 64 ? 8 : 4, raw); !st.ok()) return st;
        if (fp) return output.floating(f, std::bit_cast<double>(raw));
        if (type == 's') {
            std::string text;
            if (raw) {
                if (auto st = string(raw, f.precision, text); !st.ok()) return st;
            } else if (f.precision.value_or(6) >= 6) text = "(null)";
            output.emit(f, text);
        } else if (type == 'c') {
            const char c = static_cast<char>(raw);
            output.emit(f, {&c, 1});
        } else output.integer(f, raw);
        return Status::success();
    }

    static unsigned decimal(std::string_view& input) {
        unsigned value = 0;
        while (!input.empty() && input.front() >= '0' && input.front() <= '9') {
            const auto digit = static_cast<unsigned>(input.front() - '0');
            value = value > (UINT32_MAX - digit) / 10 ? UINT32_MAX : value * 10 + digit;
            input.remove_prefix(1);
        }
        return value;
    }

    Status run(std::uint64_t format) {
        std::string text;
        if (auto st = string(format, {}, text); !st.ok()) return st;
        std::string_view input = text;
        while (!input.empty()) {
            const auto start = input.find('%');
            output.append(input.substr(0, start));
            if (start == input.npos) break;
            input.remove_prefix(start);
            if (input.starts_with("%%")) {
                output.append("%");
                input.remove_prefix(2);
                continue;
            }
            const auto original = input;
            input.remove_prefix(1);
            Field f;
            while (!input.empty()) {
                const auto flag = input.front();
                if (flag == '#') f.alternate = true;
                else if (flag == '-') f.left = true;
                else if (flag == '+') f.plus = true;
                else if (flag == ' ') f.space = true;
                else if (flag == '0') f.zero = true;
                else break;
                input.remove_prefix(1);
            }
            const bool width_arg = input.starts_with('*');
            if (width_arg) input.remove_prefix(1);
            else f.width = decimal(input);
            bool precision_arg = false;
            if (input.starts_with('.')) {
                input.remove_prefix(1);
                precision_arg = input.starts_with('*');
                if (precision_arg) input.remove_prefix(1);
                else f.precision = decimal(input);
            }
            if (input.starts_with("hh")) {
                f.bits = 8;
                input.remove_prefix(2);
            } else if (input.starts_with('h')) {
                f.bits = 16;
                input.remove_prefix(1);
            } else if (input.starts_with('l') || input.starts_with('z')) {
                f.bits = 64;
                input.remove_prefix(input.starts_with("ll") ? 2 : 1);
            }
            if (input.empty()) return unsupported("incomplete conversion");
            f.type = input.front();
            input.remove_prefix(1);
            if (count + width_arg + precision_arg + 1 > kMaxArguments) {
                output.append(original.substr(0, original.size() - input.size()));
                continue;
            }
            std::uint64_t raw;
            if (width_arg) {
                if (auto st = take(4, raw); !st.ok()) return st;
                f.width = static_cast<unsigned>(raw);
                if (f.width > INT32_MAX) {
                    f.left = true;
                    f.width = -f.width;
                }
            }
            if (precision_arg) {
                if (auto st = take(4, raw); !st.ok()) return st;
                if (raw <= INT32_MAX) f.precision = static_cast<unsigned>(raw);
            }
            if (auto st = convert(f); !st.ok()) return st;
        }
        return Status::success();
    }
};

}  // namespace semu::device_printf
