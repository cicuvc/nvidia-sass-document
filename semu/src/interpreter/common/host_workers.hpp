#pragma once

#include <atomic>
#include <condition_variable>
#include <cstdint>
#include <functional>
#include <mutex>
#include <optional>

namespace semu::launch {

// The caller participates as worker zero. Jobs are synchronous, including
// propagation of worker exceptions. No launch state survives this call.
void run_workers(unsigned count, const std::function<void(unsigned)>& worker);

// A claim is one complete cluster (one CTA on an unclustered grid). The
// first per worker is already assigned. Later clusters are claimed only
// when a worker has room for them, or by a work-id cancellation query.
class PendingCtas {
public:
    PendingCtas(unsigned clusters, unsigned workers) : next_(workers), count_(clusters) {}

    std::optional<unsigned> claim() {
        // Saturate at count_. A persistent kernel may continue polling
        // after the last CTA has been claimed, including after 2^32 polls.
        auto id = next_.load(std::memory_order_relaxed);
        while (id < count_) {
            if (next_.compare_exchange_weak(id, id + 1, std::memory_order_relaxed)) return id;
        }
        return {};
    }
private:
    std::atomic<unsigned> next_;
    const unsigned count_;
};

// Workers borrow a finite number of issues, independent of the number of
// lanes and the vector block size. A temporarily empty pool cannot signal
// a limit fault until all outstanding grants have been spent or returned.
class InstructionBudget {
public:
    explicit InstructionBudget(std::uint64_t limit) : unclaimed_(limit) {}

    class Credit {
    public:
        Credit(InstructionBudget* shared, std::uint64_t local_limit)
            : shared_(shared), left_(shared ? 0 : local_limit) {}
        ~Credit() { if (granted_) shared_->give_back(left_); }
        Credit(const Credit&) = delete;
        Credit& operator=(const Credit&) = delete;

        std::uint64_t available(unsigned batch = 1) {
            // One short grant can push every resident warp into the
            // interior of a long block. Top it up before the first miss.
            // A truly short tail is spent without taking the lock again.
            if (shared_ && (!left_ || (left_ < batch && !short_tail_))) {
                left_ = shared_->borrow(granted_, batch, left_);
                granted_ = left_ != 0;
                short_tail_ = left_ < batch;
            }
            return left_;
        }
        void commit(std::uint64_t count) { left_ -= count; }

    private:
        InstructionBudget* shared_;
        std::uint64_t left_;
        bool granted_ = false;
        bool short_tail_ = false;
    };

private:
    std::uint64_t borrow(bool had_grant, unsigned batch, std::uint64_t left);
    void give_back(std::uint64_t count);

    std::mutex mutex_;
    std::condition_variable changed_;
    std::uint64_t unclaimed_;
    unsigned grants_ = 0;
};

}  // namespace semu::launch
