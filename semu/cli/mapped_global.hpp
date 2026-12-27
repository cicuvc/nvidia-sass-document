#pragma once

#include <cstdint>
#include <span>

#ifdef __linux__
#include <fcntl.h>
#include <sys/mman.h>
#include <sys/stat.h>
#endif

namespace semu::cli {

// Borrow an inherited memory file for the entire CLI invocation. Never open
// paths for shared writes or trust an image that could shrink while running.
class MappedGlobal {
public:
    MappedGlobal() = default;
    MappedGlobal(const MappedGlobal&) = delete;
    MappedGlobal& operator=(const MappedGlobal&) = delete;
    ~MappedGlobal() {
#ifdef __linux__
        if (!view_.empty()) ::munmap(view_.data(), view_.size());
#endif
    }

    bool attach(int fd) {
#if defined(__linux__) && defined(F_GET_SEALS)
        constexpr int required = F_SEAL_SHRINK | F_SEAL_GROW;
        const int seals = ::fcntl(fd, F_GET_SEALS);
        if (seals < 0 || (seals & required) != required || !view_.empty()) return false;
        struct stat st {};
        if (::fstat(fd, &st) != 0 || st.st_size <= 0 ||
            static_cast<std::uintmax_t>(st.st_size) > SIZE_MAX) return false;
        const auto size = static_cast<std::size_t>(st.st_size);
        void* addr = ::mmap(nullptr, size, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
        if (addr == MAP_FAILED) return false;
        view_ = {static_cast<std::uint8_t*>(addr), size};
        return true;
#else
        (void)fd;
        return false;
#endif
    }

    std::span<std::uint8_t> view() const { return view_; }

private:
    std::span<std::uint8_t> view_;
};

}  // namespace semu::cli
