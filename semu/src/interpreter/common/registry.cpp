#include <semu/interpreter/interpreter.hpp>

#include <algorithm>
#include <string_view>

namespace semu {
namespace {

// The reference-backend adapter: forwards the abstract IInterpreter surface
// to the concrete Interpreter statics.  Nothing else in the simulator needs
// to name Interpreter directly once it goes through the registry.
class DefaultInterpreter final : public IInterpreter {
public:
    const char* name() const override { return "reference-sm120"; }
    bool handles(const DecodedInstruction& inst) const override {
        return interpreter_handles(inst);
    }
    InterpreterResult run_result(const Kernel& kernel, const LaunchEnv& env,
                                 std::uint64_t limit, bool report_trace) const override {
        return Interpreter::run_result(kernel, env, limit, report_trace);
    }
    InterpreterResult run_result(const Kernel& kernel, const LaunchEnv& env,
                                 const RunOptions& options) const override {
        return Interpreter::run_result(kernel, env, options);
    }
    std::optional<Fault> run(const Kernel& kernel, const LaunchEnv& env,
                             std::uint64_t limit, bool report_trace) const override {
        return Interpreter::run(kernel, env, limit, report_trace);
    }
    std::optional<Fault> run(const Kernel& kernel, const LaunchEnv& env,
                             const RunOptions& options) const override {
        return Interpreter::run(kernel, env, options);
    }
    std::optional<Fault> run_shared(const Kernel& kernel, const LaunchEnv& env,
                                    std::vector<std::uint8_t>* shared_out,
                                    std::uint64_t limit) const override {
        return Interpreter::run_shared(kernel, env, shared_out, limit);
    }
};

std::vector<std::pair<std::string, InterpreterRegistry::Factory>>&
interpreter_registry_table() {
    static std::vector<std::pair<std::string, InterpreterRegistry::Factory>> t;
    return t;
}

}  // namespace

const IInterpreter* InterpreterRegistry::default_impl() {
    static const DefaultInterpreter d;
    return &d;
}

void InterpreterRegistry::register_impl(const char* name,
                                        InterpreterRegistry::Factory factory) {
    auto& t = interpreter_registry_table();
    for (auto& [n, f] : t) {
        if (n == name) {
            f = factory;
            return;
        }
    }
    t.emplace_back(name, factory);
}

const IInterpreter* InterpreterRegistry::find(const char* name) {
    for (auto& [n, f] : interpreter_registry_table()) {
        if (n == name) return f();
    }
    return nullptr;
}

std::vector<std::string> InterpreterRegistry::names() {
    std::vector<std::string> out;
    for (auto& [n, f] : interpreter_registry_table()) {
        out.push_back(n);
    }
    std::sort(out.begin(), out.end());
    return out;
}

}  // namespace semu
