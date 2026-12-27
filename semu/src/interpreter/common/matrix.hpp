#pragma once

#include <array>
#include <cstdint>
#include <memory>
#include <optional>
#include <span>
#include <string>
#include <unordered_map>
#include <vector>

#include <semu/tensor/matrix.hpp>

#include "operands.hpp"

namespace semu {

enum class TmemAccess;

// One vector per logical A row or B column, always in increasing K.
struct MatrixTile {
    std::vector<std::uint32_t> elements;
    unsigned count = 0;

    void resize(unsigned mn, unsigned k) {
        count = k;
        elements.resize(mn * k);
    }
    std::uint32_t& operator()(unsigned mn, unsigned k) {
        return elements[mn * count + k];
    }
    const std::uint32_t& operator()(unsigned mn, unsigned k) const {
        return elements[mn * count + k];
    }
};

// Canonical TMEM view. LDTM and STTM see one partition per warp, but
// UTCCP, UTCSHIFT and UMMA address all four partitions in one issue.
struct TensorMemory {
    static constexpr unsigned kRows = 128;
    static constexpr unsigned kColumns = 512;
    std::vector<std::uint32_t> words = std::vector<std::uint32_t>(kRows * kColumns);

    std::uint32_t& operator()(unsigned row, unsigned col) {
        return words[row * kColumns + col];
    }
    void shift(unsigned col);
};

// CTA-local state. No TMEM buffer is allocated for ordinary warp MMAs.
struct MatrixState {
    struct Group {
        std::uint64_t pc = 0;
        unsigned arrived = 0;
        std::array<unsigned, 2> pending{};
        unsigned fenced = 0;  // ARRIVEs overlapping their immediate SR consumer
        std::vector<MatrixTile> early_b;  // allocated only on an early read
    };
    std::array<Group, 16> groups{};
    std::optional<TensorMemory> tmem;
    // Only allocated for instructions that explicitly request retention.
    std::unordered_map<unsigned, MatrixTile> collectors;
    static constexpr unsigned kActivation = 4;  // B uses slots 0..3
    static constexpr unsigned kSlots = 5;
    static unsigned collector(unsigned warp, unsigned slot) {
        return warp * kSlots + slot;
    }
    // B200 source-erasure probes retain WS B, but lose AS A across a
    // completion wait, an overwrite and a matching async-view fence.
    void forget_activation() {
        std::erase_if(collectors, [](const auto& item) {
            return item.first % kSlots == kActivation;
        });
    }
    std::uint32_t sws = 0;
    TensorMemory& memory() {
        if (!tmem) tmem.emplace();
        return *tmem;
    }
};

// One dynamic matrix instruction. All memory transactions are validated
// before writing a fragment so aliased sources cannot see partial results.
struct MatrixExecutor {
    Interpreter& sim;
    WarpState& warp;
    const WarpState& issuer;
    const DecodedInstruction& inst;
    std::uint64_t pc;
    std::uint32_t mask;
    std::optional<Fault>* fault;
    CtaState& cta;
    Operands ops;

    MatrixExecutor(Interpreter& interpreter, WarpState& w, std::uint32_t active,
                   const DecodedInstruction& instruction, std::uint64_t address,
                   std::optional<Fault>* error)
        : sim(interpreter), warp(w), issuer(w), inst(instruction), pc(address),
          mask(active), fault(error), cta(sim.ctas_[w.local_cta_id]),
          ops(inst, warp, *sim.memory_) {}

    // A 2CTA instruction has one issuing warp. The peer provides storage
    // and the matching warp's shared limit, never its synchronization state.
    MatrixExecutor(const MatrixExecutor& local, CtaState& owner)
        : sim(local.sim), warp(owner.warps.at(local.warp.warp_id)), issuer(local.issuer),
          inst(local.inst), pc(local.pc), mask(local.mask), fault(local.fault),
          cta(owner), ops(local.ops) {}

    static std::uint32_t gpr(const WarpState& w, unsigned lane, unsigned reg) {
        return reg < 255 ? w.threads[lane].gpr[reg] : 0;
    }
    static std::uint32_t ur(const WarpState& w, unsigned reg) {
        return reg < kNumUrs ? w.ur[reg] : 0;
    }
    static std::uint64_t ur_pair(const WarpState& w, unsigned reg) {
        return ur(w, reg) | (std::uint64_t{ur(w, reg + 1)} << 32);
    }
    MatrixState& state();
    Status fail(FaultKind kind, const std::string& why);
    Status shared_check(unsigned lane, std::uint32_t address, unsigned width, bool store);
    void shared_commit(unsigned lane, std::uint32_t address, unsigned width, bool store);
    Status warp_mma();
    Status shared_matrix();
    Status move_matrix();
    Status load_tile(MatrixTile& tile, const tensor::SharedLayout& layout,
                     unsigned mn, unsigned count, unsigned bits, bool transpose,
                     unsigned stored_bits = 0);
    static unsigned sparse_column(const WarpState& w, unsigned re, unsigned row,
                                  unsigned k, unsigned count, unsigned id, unsigned bits);
    Status warpgroup();
    Status group_mma(unsigned base);
    CtaState* cluster_rank(unsigned rank);
    CtaState* peer_cta();
    bool tracking_tmem() const { return sim.mechanism_ != nullptr; }
    Status tmem_check(TmemAccess kind, std::span<const std::uint32_t> addresses);
    Status tmem_region(TmemAccess kind, unsigned row, unsigned col,
                       unsigned height, unsigned width, unsigned row_stride = 1);
    Status tmem_transfer();
    Status tmem_allocate();
    Status tmem_commit();
    Status tmem_copy_or_shift();
    Status prepare_copy(MatrixTile& dest, unsigned address, const tensor::SharedLayout& layout);
    Status umma();
};

}  // namespace semu
