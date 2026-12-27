# Embedding semu in C++

The [direct interpreter example](../examples/launch.cpp) runs a kernel from a
flat byte image. Use [InterpreterBackend](../include/semu/context/interpreter_backend.hpp)
when a program needs several allocations or launches that share device pointers.
Both entry points use the target recorded in each kernel.

## Build and run the direct example

From the repository root, after configuring a build as in the [README](../README.md),

```bash
cmake --build semu/build --target semu_example_launch
semu/build/tests/semu_example_launch tests/m2_smoke.cubin
```

The example decodes the first instruction and runs all three modes. Each
should print `b = [3, 5]`. The interpreter borrows the input and output buffers
until the synchronous call returns. The kernel's constant parameters contain
little-endian byte offsets into `RunOptions::memory.global`. The first byte
of `memory.params` is at KPARAM offset zero. The simulator selects the
architecture-specific bank prefix. Runtimes may supply a complete 64 KiB
`memory.constant0` instead. Supplying both forms is an error.

For a separate CMake project, place the following in `CMakeLists.txt` and set
`-DSEMU_SOURCE=/path/to/repository/semu` when configuring. The library exports
the C++20 requirement, public include paths, generated headers and thread
dependency.

```cmake
cmake_minimum_required(VERSION 3.20)
project(example LANGUAGES CXX)
set(SEMU_BUILD_TESTS OFF CACHE BOOL "")
set(SEMU_BUILD_CLI OFF CACHE BOOL "")
add_subdirectory("${SEMU_SOURCE}" semu)
add_executable(run run.cpp)
target_link_libraries(run PRIVATE semu_core)
```

For storage owned by a runtime, an allocator or a shared mapping, assign
`std::span<std::uint8_t>` to `memory.global_view`. Use exactly one global
backing when supplying a local image. In this example the first and last
eight bytes of the allocation remain outside the simulated address space.

```cpp
std::array<std::uint8_t, 32> allocation{};
semu::RunOptions opts;
opts.memory.global_view = std::span{allocation}.subspan(8, 16);
// Global offset zero now addresses allocation[8]. Stores update allocation.
```

Keep the backing alive, stationary and exclusively available throughout
the call. An empty vector or an explicitly empty span maps no bytes. An ordinary
load or store outside a mapped region faults and identifies the failing
lane, transfer width and effective address. Omitting both backings and the fabric
entirely enables the register-probe convention for ordinary global accesses.
Unmapped loads return zero and stores discard their data. Supply an explicit
buffer for bounds checking.

Launches and debugger steps isolate the host floating-point environment.
They start from the platform default on every participating thread and
restore the caller's rounding mode, denormal settings and exception flags
when returning. This also applies to workers reused between launches.
When calling low-level arithmetic helpers directly, establish the default
host environment first.

## Keep allocations across launches

Save this as `run.cpp`. Give the executable the path to
[`m2_smoke.cubin`](../../tests/m2_smoke.cubin). The first launch computes
`b = 2*a + 1` and the second uses `b` as input. It prints `7 11`.

```cpp
#include <semu/context/interpreter_backend.hpp>

#include <array>
#include <fstream>
#include <iostream>
#include <iterator>
#include <stdexcept>
#include <utility>

template<class T> T checked(semu::StatusOr<T> result) {
    if (result.failed()) throw std::runtime_error(result.take_error().describe());
    return std::move(result.value());
}

void checked(semu::Status status) {
    if (status.failed()) throw std::runtime_error(status.take_error().describe());
}

int main(int argc, char** argv) try {
    using namespace semu;
    if (argc != 2) return 2;
    std::ifstream input(argv[1], std::ios::binary);
    if (!input) throw std::runtime_error("cannot open cubin");
    std::vector<std::uint8_t> cubin(std::istreambuf_iterator<char>{input}, {});

    RunOptions options;
    options.mode = ExecutionMode::kPrecise;
    options.retain_cta_state = false;
    auto backend = std::make_shared<InterpreterBackend>(options);
    auto ctx = checked(Context::create(backend));
    auto module = checked(ctx.load_module(std::move(cubin)));
    auto fn = checked(ctx.function(module, "k"));
    auto a = checked(ctx.memory().allocate(AddressSpace::kGlobal, 8));
    auto b = checked(ctx.memory().allocate(AddressSpace::kGlobal, 8));
    std::array<float, 2> values{1, 2};
    checked(ctx.write(a, values.data(), sizeof(values)));

    LaunchConfig config;
    config.block_x = 32;
    for (int i = 0; i < 2; ++i) {
        checked(ctx.launch(fn, config, {KernelArg::pointer(a), KernelArg::pointer(b),
                                       KernelArg::integer(values.size())}));
        std::swap(a, b);
    }
    checked(ctx.read(a, values.data(), sizeof(values)));
    std::cout << values[0] << ' ' << values[1] << '\n';
    checked(ctx.memory().free(a));
    checked(ctx.memory().free(b));
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
```

The two APIs use different address conventions. Pass `DevicePtr` values from
the context allocator here. The launch validates live global pointer arguments,
including interior pointers. Use `KernelArg::raw` for byte-accurate by-value
objects, for example a tensor map containing those device addresses. A
`Function` retains its module. Functions with the same name from different
architectures can coexist in the same context, as demonstrated by the
[mixed-context test](../tests/test_context_mixed.cpp).

`Context::create()` without a backend performs launch preparation and
validation only. Install the backend explicitly to execute. Context supplies
global storage, arguments and shared-memory size. Pass dynamic shared bytes
in `LaunchConfig::extra_shared`. Leave `memory.global`, `memory.global_view`,
`params`, `constant0` and `shared_size` unset in the options passed to `InterpreterBackend`.

Use one backend and one context per independently launching host thread.
The backend can use several workers for a single launch. While it runs, leave
the allocations, arrays and options unchanged. The backend borrows an array
table and an optional fabric for as long as it uses them. Keep them alive.

## Select a mode and inspect execution

Configure `RunOptions` before creating a backend. The same options work with
`Interpreter::run_result` and the [interpreter registry](../include/semu/interpreter/interpreter.hpp).

| Option | Effect |
|---|---|
| `mode = ExecutionMode::kPrecise` | Use the target's arithmetic and tensor models |
| `mode = ExecutionMode::kFast` | Use the masked warp backend with relaxed floating-point semantics |
| `fast_backend = FastBackend::kSimd` | Select native vectors where supported. Alternatives are `kScalar` and the optional `kLlvm` |
| `worker_count = 4` | Request up to four CPU workers. Read `result.workers` for the count used |
| `retain_cta_state = false` | Omit final registers. Independent CTAs can recycle their storage when tracing and scheduling allow it |
| `mode = ExecutionMode::kMechanism` | Enable the issue and completion timeline |
| `mechanism.policy = HazardPolicy::kTrap` | Stop before an unsafe modeled issue in mechanism mode |
| `mechanism.capture_issues = true` | Include an issue trace in `result.mechanism` |
| `model.race = RaceMode::kReport` | Track unordered overlapping memory accesses |
| `model.simulated_sm_count = 12` | Set simulated SM count and launch constants independently of CPU workers |

After a launch inspect `backend->last_result()`. The pointer remains valid
until the next backend dispatch. A failed kernel still has a result with a
`Fault`. A launch rejected before dispatch, for example due to a stale pointer
argument, leaves the previous result in place. Check the return value of
`ctx.launch` first. `result.fault->to_report()` includes available PC, CTA,
warp, instruction and cause information. Failure can leave earlier stores
visible. Applications needing rollback must preserve their inputs.

Use `result.fast_stats` to inspect accelerated instructions. Consult
[fast backend](FAST_BACKEND.md) for FP fallback policies, LLVM JIT costs and
limitations. [Mechanism mode](MECHANISM.md) describes hazard types, delayed
writeback and `IMechanismTiming` overrides. The mechanism clock is a model
whose calibration varies by target and instruction.

### Check single stepping

`Interpreter::step_consistent(kernel, env, options, &state)` compares a
normal run with a single-worker replay from the same initial bytes. Only
the normal run updates the caller's global buffer and module globals. The
check covers thread and uniform registers, predicates, control flow, shared
and local bytes, the flat buffer and modified module pages. On a match,
`state` receives the stepped CTA snapshots even in summary mode.

Use a deterministic kernel with no other launches updating that storage.
Faults, instruction limits and mismatches return `false`. A null output
pointer or a borrowed memory fabric also returns `false` before execution.
The fabric interface has no snapshot or rollback operation.

## Decode individual words

The decoder instance is immutable. Specify a target when the word comes
from outside a loaded cubin. Access `instruction()` only on a unique result.
For other outcomes inspect `result.candidates()` and each rejection reason.

```cpp
#include <semu/decoder/decoder.hpp>
#include <semu/interpreter/interpreter.hpp>

bool executable(semu::Architecture target, semu::Word128 word) {
    const auto& decoder = semu::Decoder::instance(target);
    const auto result = decoder.decode(word);
    return result.is_unique() && semu::interpreter_handles(result.instruction());
}
```

`interpreter_handles` checks family dispatch. A particular shape, modifier or
operand can still be rejected during execution. Check the capability table
for the public support tier. The [API markers](../include/semu/core/api.hpp)
describe the versioned contracts and `semu --version` reports the build's values.

## Analyze memory events

Set `options.model.l1tex = semu::L1TexMode::kTraceOnly` before execution.
Add `options.model.l2 = semu::L2Mode::kFunctionalEvents` for L2 events.
The profiler consumes the normalized stream after execution.

```cpp
#include <semu/interpreter/interpreter.hpp>
#include <semu/profiler/profiler.hpp>

std::string profile(const semu::InterpreterResult& result,
                    const std::string& name, std::uint32_t sm_count) {
    semu::profiler::MemoryProfiler p(name, sm_count);
    p.add_events(result.memory_events);
    return p.report().to_json();
}
```

The [report schema](../../tools/profiler_schema_v1.0.json) distinguishes
modeled metrics and unsupported observations. A separate `Context` event
sink receives basic launch and fault events from `InterpreterBackend`.
A sink stop suppresses further callbacks in this launch. For instruction
stepping or watchpoints use the [debugger](USER_GUIDE.md#observe-execution).

## Storage and extension contracts

- A direct interpreter launch borrows the flat global image. Module
  globals, grid parameters and grid barriers have reserved virtual addresses.
  Access to grid parameters is read-only.
- [IMemoryFabric](../include/semu/memory/fabric.hpp) is the extension point
  for another device or node. Set `memory.endpoint` and `memory.fabric`.
  Route each whole request, implement atomics at the destination and respect
  fence scopes. Workers can call a fabric concurrently. A routed failure
  propagates to the kernel. There is no retry against local storage.
- With `InterpreterBackend`, live context allocations take precedence over
  peer routes. An externally managed VA can be packed as an integer or
  embedded in a byte argument. `KernelArg::pointer` checks local allocation
  ownership. The [peer and atomic tests](../tests/test_interpreter_backend.cpp)
  demonstrate the distinction.
- [IBackend](../include/semu/context/context.hpp) receives an immutable launch
  request and accesses the runtime through `IRuntimeServices`. Runtime-managed
  shared windows are per CTA. Resolve peer accesses through `translate_shared`.
  Their handles expire when the backend returns.
- [IBackendWithResources](../include/semu/context/backend_resources.hpp)
  lets an execution engine own its CTA state. The interpreter uses this
  extension to keep shared storage, barriers and DSMEM together and avoid
  allocating an extra window per logical CTA. In this case
  `LaunchResult::shared_views` is empty. Request retained CTA state to inspect
  the simulated bytes.
- [MockBackend](../include/semu/context/mock_backend.hpp) exercises dispatch,
  fallback and API compatibility. The executable interpreter and mock
  backend share the v1 service contract.
