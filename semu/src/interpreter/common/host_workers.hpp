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

// The first CTA per worker is already assigned. Later CTAs are claimed only
// when a worker has room for them. This is the launch-level ownership point
// for work-id queries and cancellation of not-yet-issued CTAs.
class PendingCtas {
public:
    PendingCtas(unsigned blocks, unsigned workers) : next_(workers), count_(blocks) {}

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
            if (!left_ && shared_) {
                left_ = shared_->borrow(granted_, batch);
                granted_ = left_ != 0;
            }
            return left_;
        }
        void commit(std::uint64_t count) { left_ -= count; }

    private:
        InstructionBudget* shared_;
        std::uint64_t left_;
        bool granted_ = false;
    };

private:
    std::uint64_t borrow(bool spent_previous, unsigned batch);
    void give_back(std::uint64_t count);

    std::mutex mutex_;
    std::condition_variable changed_;
    std::uint64_t unclaimed_;
    unsigned grants_ = 0;
};

}  // namespace semu::launch
