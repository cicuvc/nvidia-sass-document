#include "host_workers.hpp"

#include <algorithm>
#include <deque>
#include <exception>
#include <system_error>
#include <thread>
#include <vector>

namespace semu::launch {
namespace {

thread_local bool in_worker = false;

// A batch belongs to its submitting thread until the last job has retired.
// Completion is signalled under the same mutex as the wait predicate, so
// the stack object is never touched after its caller returns.
struct Batch {
    const std::function<void(unsigned)>& worker;
    const unsigned count;
    unsigned next = 1;
    unsigned remaining;
    std::mutex mutex;
    std::condition_variable done;
    std::exception_ptr error;

    Batch(const std::function<void(unsigned)>& fn, unsigned n)
        : worker(fn), count(n), remaining(n) {}

    void invoke(unsigned id) {
        in_worker = true;
        std::exception_ptr exception;
        try {
            worker(id);
        } catch (...) {
            exception = std::current_exception();
        }
        in_worker = false;
        std::lock_guard lock(mutex);
        if (exception && !error) error = exception;
        if (!--remaining) done.notify_one();
    }

    void wait() {
        std::unique_lock lock(mutex);
        done.wait(lock, [this] { return !remaining; });
        if (error) std::rethrow_exception(error);
    }
};

class HostWorkers {
public:
    ~HostWorkers() {
        {
            std::lock_guard lock(mutex_);
            stopping_ = true;
        }
        ready_.notify_all();
        for (auto& thread : threads_) thread.join();
    }

    void submit(Batch& batch) {
        {
            std::unique_lock lock(mutex_);
            try {
                while (threads_.size() + 1 < batch.count)
                    threads_.emplace_back([this] { run(); });
            } catch (const std::system_error&) {
                // A process thread quota can be lower than the CPU count.
                // Keep all logical worker partitions and service them with
                // however many threads could be started.
                if (threads_.empty()) {
                    lock.unlock();
                    for (unsigned id = 0; id < batch.count; ++id) batch.invoke(id);
                    batch.wait();
                    return;
                }
            }
            batches_.push_back(&batch);
        }
        if (batch.count == 2) ready_.notify_one();
        else ready_.notify_all();
        batch.invoke(0);
        batch.wait();
    }

private:
    void run() {
        for (;;) {
            std::unique_lock lock(mutex_);
            ready_.wait(lock, [this] { return stopping_ || !batches_.empty(); });
            if (stopping_ && batches_.empty()) return;
            Batch& batch = *batches_.front();
            const unsigned id = batch.next++;
            if (batch.next == batch.count) batches_.pop_front();
            lock.unlock();
            batch.invoke(id);
        }
    }

    std::mutex mutex_;
    std::condition_variable ready_;
    std::deque<Batch*> batches_;
    std::vector<std::thread> threads_;
    bool stopping_ = false;
};

}  // namespace

void run_workers(unsigned count, const std::function<void(unsigned)>& worker) {
    if (count <= 1 || in_worker) {
        // A fabric callback can synchronously submit another launch. Avoid
        // a dependency on the very worker threads servicing its parent.
        for (unsigned i = 0; i < count; ++i) worker(i);
        return;
    }
    static HostWorkers pool;
    Batch batch(worker, count);
    pool.submit(batch);
}

std::uint64_t InstructionBudget::borrow(bool had_grant, unsigned batch, std::uint64_t left) {
    std::unique_lock lock(mutex_);
    // Never wait while holding credit. Top-ups leave the outstanding
    // grant count unchanged, even when all other credit is on loan.
    if (left) {
        if (!unclaimed_) return left;
    } else {
        if (had_grant) --grants_;
        changed_.wait(lock, [this] { return unclaimed_ || !grants_; });
        if (!unclaimed_) {
            changed_.notify_all();
            return 0;
        }
        ++grants_;
    }
    // Usually only one lock per several thousand warp issues. A small
    // budget is lent in shorter chunks so the last worker can still run.
    auto amount = std::min<std::uint64_t>(4096, 1 + (unclaimed_ - 1) / 2);
    // Prefer complete batches. Never discard a short tail: the scheduler
    // can still spend it on individual instructions up to the exact limit.
    if (batch > 1 && amount + left >= batch) amount -= (amount + left) % batch;
    unclaimed_ -= amount;
    return amount + left;
}

void InstructionBudget::give_back(std::uint64_t count) {
    std::lock_guard lock(mutex_);
    --grants_;
    unclaimed_ += count;
    if (unclaimed_ || !grants_) changed_.notify_all();
}

}  // namespace semu::launch
