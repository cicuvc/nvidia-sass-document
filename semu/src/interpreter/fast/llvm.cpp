// Optional ORC JIT. The lowering input contains only validated arithmetic,
// lane masks and bounded register indices. Generated code cannot branch to
// guest addresses, touch guest memory, or invoke other SASS instructions.
#include "internal.hpp"

#include <algorithm>
#include <bit>
#include <list>
#include <mutex>
#include <vector>

#include <llvm/Config/llvm-config.h>
#include <llvm/ExecutionEngine/Orc/LLJIT.h>
#include <llvm/IR/IRBuilder.h>
#include <llvm/IR/Verifier.h>
#include <llvm/Support/TargetSelect.h>

namespace semu::fast {
namespace {

using llvm::Value;

class Emitter {
public:
    Emitter(llvm::Module& module, llvm::LLVMContext& context)
        : ir_(context), i32x_(llvm::FixedVectorType::get(ir_.getInt32Ty(), 32)),
          i64x_(llvm::FixedVectorType::get(ir_.getInt64Ty(), 32)),
          f32x_(llvm::FixedVectorType::get(ir_.getFloatTy(), 32)),
          mask_(llvm::FixedVectorType::get(ir_.getInt1Ty(), 32)) {
        auto* ptr = ir_.getPtrTy();
        auto* signature = llvm::FunctionType::get(ir_.getInt32Ty(), {ptr, ptr, ptr}, false);
        auto* fn = llvm::Function::Create(signature, llvm::Function::ExternalLinkage,
                                          "warp", module);
        regs_ = fn->getArg(0);
        uniform_ = fn->getArg(1);
        predicates_ = fn->getArg(2);
        ir_.SetInsertPoint(llvm::BasicBlock::Create(context, "entry", fn));
        values_[kZero] = splat(0);
    }

    void emit(std::span<const Op> ops, bool check_fp) {
        std::array<bool, 256> dirty{};
        Value* replay = nullptr;
        Value* result_mask = nullptr;
        for (const auto& op : ops) {
            auto* x = read(op.src[0]);
            auto* y = read(op.src[1]);
            auto* z = read(op.src[2]);
            if (op.code == Code::kTruncate) {
                // fptosi is poison above INT_MAX or below INT_MIN. Protect
                // even inactive lanes, then replay only on active failures.
                auto* edge = splat(0x4f000000u);
                auto* mag = ir_.CreateAnd(x, splat(0x7fffffffu));
                auto* bad = ir_.CreateOr(ir_.CreateICmpUGT(mag, edge),
                                          ir_.CreateICmpEQ(x, edge));
                if (check_fp) bad = ir_.CreateOr(bad, exceptional(x));
                x = ir_.CreateSelect(bad, splat(0), x);
                bad = ir_.CreateAnd(bad, predicate(op.guard));
                replay = replay ? ir_.CreateOr(replay, bad) : bad;
            }
            auto* next = eval(op, x, y, z);
            if (op.compare()) {
                result_mask = ir_.CreateBitCast(next, ir_.getInt32Ty());
                continue;
            }
            if (check_fp && op.arithmetic()) {
                auto* bad = ir_.CreateOr(exceptional(x), exceptional(y));
                if (op.code == Code::kFma) bad = ir_.CreateOr(bad, exceptional(z));
                bad = ir_.CreateOr(bad, exceptional(next));
                bad = ir_.CreateAnd(bad, predicate(op.guard));
                replay = replay ? ir_.CreateOr(replay, bad) : bad;
            }
            if (op.dst == kZero) continue;
            auto define = [&](unsigned r, Value* v) {
                if (op.guard != kTrue)
                    v = ir_.CreateSelect(predicate(op.guard), v, reg(r));
                values_[r] = v;
                dirty[r] = true;
            };
            if (op.writes_pair() || op.code == Code::kMadHigh) {
                auto* upper = ir_.CreateTrunc(ir_.CreateLShr(next, 32), i32x_);
                if (op.writes_pair()) {
                    define(op.dst + 1, upper);
                    next = ir_.CreateTrunc(next, i32x_);
                } else {
                    next = upper;
                }
            }
            define(op.dst, next);
        }
        // A failed speculative run has not written anything. The SIMD path
        // can replay from the same inputs and repair only exceptional lanes.
        if (replay) {
            auto* fn = ir_.GetInsertBlock()->getParent();
            auto* fail = llvm::BasicBlock::Create(fn->getContext(), "replay", fn);
            auto* commit = llvm::BasicBlock::Create(fn->getContext(), "commit", fn);
            auto* bits = ir_.CreateBitCast(replay, ir_.getInt32Ty());
            ir_.CreateCondBr(ir_.CreateICmpNE(bits, ir_.getInt32(0)), fail, commit);
            ir_.SetInsertPoint(fail);
            ir_.CreateRet(ir_.getInt32(0));
            ir_.SetInsertPoint(commit);
        }
        // The block is in SSA form. Even a long chain updating a single
        // accumulator reads that register at most once and stores it once.
        for (unsigned r = 0; r < dirty.size(); ++r) {
            if (dirty[r])
                ir_.CreateAlignedStore(reg(r), address(r), llvm::Align(64));
        }
        if (result_mask) {
            auto* p = ir_.CreateInBoundsGEP(ir_.getInt32Ty(), predicates_,
                                             ir_.getInt32(kResultMask));
            ir_.CreateStore(result_mask, p);
        }
        ir_.CreateRet(ir_.getInt32(1));
    }

private:
    llvm::IRBuilder<> ir_;
    llvm::Type* i32x_;
    llvm::Type* i64x_;
    llvm::Type* f32x_;
    llvm::Type* mask_;
    Value* regs_;
    Value* uniform_;
    Value* predicates_;
    std::array<Value*, 256> values_{};
    std::array<Value*, 16> masks_{};

    Value* splat(std::uint32_t v) { return ir_.CreateVectorSplat(32, ir_.getInt32(v)); }

    Value* exceptional(Value* bits) {
        auto* mag = ir_.CreateAnd(bits, splat(0x7fffffffu));
        // Unsigned subtraction excludes both signs of zero.
        auto* subnormal = ir_.CreateICmpULT(ir_.CreateSub(mag, splat(1)), splat(0x007fffffu));
        return ir_.CreateOr(subnormal, ir_.CreateICmpUGE(mag, splat(0x7f800000u)));
    }

    Value* address(unsigned r) {
        return ir_.CreateInBoundsGEP(i32x_, regs_, ir_.getInt32(r));
    }

    Value* reg(unsigned r) {
        if (!values_[r])
            values_[r] = ir_.CreateAlignedLoad(i32x_, address(r), llvm::Align(64));
        return values_[r];
    }

    Value* scalar(Value* base, unsigned index) {
        auto* p = ir_.CreateInBoundsGEP(ir_.getInt32Ty(), base, ir_.getInt32(index));
        return ir_.CreateLoad(ir_.getInt32Ty(), p);
    }

    Value* predicate(unsigned p) {
        if (!masks_[p])
            masks_[p] = ir_.CreateBitCast(scalar(predicates_, p), mask_);
        return masks_[p];
    }

    Value* read(const Source& src) {
        Value* v = nullptr;
        switch (src.kind) {
            case Kind::kGpr: v = reg(src.value); break;
            case Kind::kUniform:
                v = ir_.CreateVectorSplat(32, scalar(uniform_, src.value));
                break;
            case Kind::kLiteral: v = splat(src.value); break;
        }
        switch (src.mod) {
            case Mod::kNone:     return v;
            case Mod::kIntNeg:   return ir_.CreateNeg(v);
            case Mod::kNeg:      return ir_.CreateXor(v, splat(0x80000000u));
            case Mod::kAbs:      return ir_.CreateAnd(v, splat(0x7fffffffu));
            case Mod::kNegAbs:   return ir_.CreateOr(v, splat(0x80000000u));
        }
        llvm_unreachable("unknown fast source modifier");
    }

    Value* lut(unsigned table, Value* a, Value* b, Value* c) {
        // Shannon expansion over C,B,A. Constant leaves simplify each pair
        // to zero, one, C, or ~C before emitting the remaining selects.
        auto pair = [&](unsigned shift) -> Value* {
            switch ((table >> shift) & 3u) {
                case 0: return splat(0);
                case 1: return ir_.CreateNot(c);
                case 2: return c;
                default: return splat(~0u);
            }
        };
        auto choose = [&](Value* x, Value* lo, Value* hi) {
            if (lo == hi) return lo;
            return ir_.CreateXor(lo, ir_.CreateAnd(x, ir_.CreateXor(lo, hi)));
        };
        return choose(a, choose(b, pair(0), pair(2)), choose(b, pair(4), pair(6)));
    }

    Value* pair(Value* low, const Source& src) {
        auto* high = ir_.CreateZExt(read(src.high()), i64x_);
        return ir_.CreateOr(ir_.CreateZExt(low, i64x_), ir_.CreateShl(high, 32));
    }

    Value* compare(unsigned aux, Value* a, Value* b) {
        switch (aux & 7) {
            case 0: return llvm::Constant::getNullValue(mask_);
            case 1: return aux & 8 ? ir_.CreateICmpSLT(a, b) : ir_.CreateICmpULT(a, b);
            case 2: return ir_.CreateICmpEQ(a, b);
            case 3: return aux & 8 ? ir_.CreateICmpSLE(a, b) : ir_.CreateICmpULE(a, b);
            case 4: return aux & 8 ? ir_.CreateICmpSGT(a, b) : ir_.CreateICmpUGT(a, b);
            case 5: return ir_.CreateICmpNE(a, b);
            case 6: return aux & 8 ? ir_.CreateICmpSGE(a, b) : ir_.CreateICmpUGE(a, b);
            default: return llvm::Constant::getAllOnesValue(mask_);
        }
    }

    // Native half-vector conversions let targets with F16C use VCVTPH2PS
    // and VCVTPS2PH. SASS canonicalizes all NaNs irrespective of sign.
    Value* widen_half(Value* input, bool high) {
        auto* i16x = llvm::FixedVectorType::get(ir_.getInt16Ty(), 32);
        auto* f16x = llvm::FixedVectorType::get(ir_.getHalfTy(), 32);
        auto* raw = high ? ir_.CreateLShr(input, 16) : input;
        auto* half = ir_.CreateBitCast(ir_.CreateTrunc(raw, i16x), f16x);
        auto* bits = ir_.CreateBitCast(ir_.CreateFPExt(half, f32x_), i32x_);
        auto* nan = ir_.CreateICmpUGT(ir_.CreateAnd(raw, splat(0x7fffu)), splat(0x7c00u));
        return ir_.CreateSelect(nan, splat(0x7fffffffu), bits);
    }

    Value* pack16(Value* input, bool bf16) {
        auto* mag = ir_.CreateAnd(input, splat(0x7fffffffu));
        auto* nan = ir_.CreateICmpUGT(mag, splat(0x7f800000u));
        Value* bits;
        if (bf16) {
            auto* parity = ir_.CreateAnd(ir_.CreateLShr(input, 16), splat(1));
            auto* bias = ir_.CreateAdd(parity, splat(0x7fff));
            bits = ir_.CreateLShr(ir_.CreateAdd(input, bias), 16);
        } else {
            auto* f16x = llvm::FixedVectorType::get(ir_.getHalfTy(), 32);
            auto* i16x = llvm::FixedVectorType::get(ir_.getInt16Ty(), 32);
            auto* half = ir_.CreateFPTrunc(ir_.CreateBitCast(input, f32x_), f16x);
            bits = ir_.CreateZExt(ir_.CreateBitCast(half, i16x), i32x_);
        }
        return ir_.CreateSelect(nan, splat(0x7fffu), bits);
    }

    Value* eval(const Op& op, Value* a, Value* b, Value* c) {
        switch (op.code) {
            case Code::kMov: return a;
            case Code::kAdd3: return ir_.CreateAdd(ir_.CreateAdd(a, b), c);
            case Code::kMad: return ir_.CreateAdd(ir_.CreateMul(a, b), c);
            case Code::kAddPair: return ir_.CreateAdd(pair(a, op.src[0]), pair(b, op.src[1]));
            case Code::kMadWide:
            case Code::kMadHigh: {
                auto* x = op.aux ? ir_.CreateSExt(a, i64x_) : ir_.CreateZExt(a, i64x_);
                auto* y = op.aux ? ir_.CreateSExt(b, i64x_) : ir_.CreateZExt(b, i64x_);
                return ir_.CreateAdd(ir_.CreateMul(x, y), pair(c, op.src[2]));
            }
            case Code::kCompare: return compare(op.aux, a, b);
            case Code::kI2F:
            case Code::kI2FP:
                return ir_.CreateBitCast(op.aux ? ir_.CreateSIToFP(a, f32x_) :
                                                 ir_.CreateUIToFP(a, f32x_), i32x_);
            case Code::kTruncate:
                return ir_.CreateFPToSI(ir_.CreateBitCast(a, f32x_), i32x_);
            case Code::kWidenHalf: return widen_half(a, op.aux);
            case Code::kPack16:
                return ir_.CreateOr(ir_.CreateShl(pack16(a, op.aux), 16),
                                    pack16(b, op.aux));
            case Code::kAbs:
                return ir_.CreateSelect(ir_.CreateICmpSLT(a, splat(0)),
                                        ir_.CreateNeg(a), a);
            case Code::kLut: return lut(op.aux, a, b, c);
            case Code::kSelect:
            case Code::kFSelect: return ir_.CreateSelect(predicate(op.aux), a, b);
            case Code::kFAdd:
            case Code::kFMul:
            case Code::kFma: break;
        }

        auto* x = ir_.CreateBitCast(a, f32x_);
        auto* y = ir_.CreateBitCast(b, f32x_);
        Value* out;
        if (op.code == Code::kFAdd) out = ir_.CreateFAdd(x, y);
        else if (op.code == Code::kFMul) out = ir_.CreateFMul(x, y);
        else out = ir_.CreateIntrinsic(llvm::Intrinsic::fma, {f32x_},
                                        {x, y, ir_.CreateBitCast(c, f32x_)});
        if (op.sat) {
            auto* zero = llvm::ConstantFP::get(f32x_, 0.0);
            auto* one = llvm::ConstantFP::get(f32x_, 1.0);
            out = ir_.CreateSelect(ir_.CreateFCmpOGT(out, one), one, out);
            out = ir_.CreateSelect(ir_.CreateFCmpOGT(out, zero), out, zero);
        }
        return ir_.CreateBitCast(out, i32x_);
    }
};

llvm::Expected<Compiled> assemble(std::span<const Op> ops, bool check_fp) {
    auto jit = llvm::orc::LLJITBuilder().create();
    if (!jit) return jit.takeError();
    auto ctx = std::make_unique<llvm::LLVMContext>();
    auto module = std::make_unique<llvm::Module>("semu", *ctx);
    module->setDataLayout((*jit)->getDataLayout());
#if LLVM_VERSION_MAJOR >= 21
    module->setTargetTriple((*jit)->getTargetTriple());
#else
    module->setTargetTriple((*jit)->getTargetTriple().str());
#endif
    Emitter(*module, *ctx).emit(ops, check_fp);
    if (llvm::verifyModule(*module, &llvm::errs()))
        return llvm::createStringError(llvm::inconvertibleErrorCode(),
                                       "invalid semu vector module");

    llvm::orc::ThreadSafeModule tsm(std::move(module), std::move(ctx));
    if (auto err = (*jit)->addIRModule(std::move(tsm))) return err;
    auto address = (*jit)->lookup("warp");
    if (!address) return address.takeError();
    return Compiled{address->toPtr<Compiled::Entry>(), std::move(*jit)};
}

struct CacheEntry {
    std::vector<Op> ops;
    bool check_fp;
    std::shared_ptr<const Compiled> code;
};

}  // namespace

bool llvm_available() {
    // i32 -> <32 x i1> maps bit 0 to lane 0 on little-endian targets.
    static const bool ready = std::endian::native == std::endian::little &&
                              !llvm::InitializeNativeTarget() &&
                              !llvm::InitializeNativeTargetAsmPrinter();
    return ready;
}

std::shared_ptr<const Compiled> compile(std::span<const Op> ops, bool check_fp) {
    if (!llvm_available()) return {};
    // Exact keys include all operands, guards, modifiers and literal values.
    // Only plan construction acquires the mutex. No allocator or JIT service
    // is reachable from the worker's block execution path.
    static std::mutex mutex;
    static std::list<CacheEntry> cache;
    std::lock_guard lock(mutex);
    for (auto it = cache.begin(); it != cache.end(); ++it) {
        if (it->check_fp == check_fp &&
            std::equal(ops.begin(), ops.end(), it->ops.begin(), it->ops.end())) {
            cache.splice(cache.begin(), cache, it);
            return cache.front().code;
        }
    }

    std::shared_ptr<const Compiled> result;
    if (auto binary = assemble(ops, check_fp)) {
        result = std::make_shared<const Compiled>(std::move(*binary));
    } else {
        llvm::logAllUnhandledErrors(binary.takeError(), llvm::errs(),
                                    "semu: using SIMD after JIT failure: ");
    }
    cache.push_front({{ops.begin(), ops.end()}, check_fp, result});
    if (cache.size() > 32) cache.pop_back();
    return result;
}

}  // namespace semu::fast
