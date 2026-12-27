// Optional ORC JIT. The lowering input contains only validated arithmetic,
// lane masks and bounded register indices. Generated code cannot branch to
// guest addresses, touch guest memory, or invoke other SASS instructions.
#include "internal.hpp"

#include <algorithm>
#include <bit>
#include <list>
#include <mutex>
#include <string>
#include <utility>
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
    Emitter(llvm::Module& module, llvm::LLVMContext& context, const std::string& symbol,
            const CompileRequest& request)
        : ir_(context), lanes_(vector_width(request)),
          i32x_(llvm::FixedVectorType::get(ir_.getInt32Ty(), lanes_)),
          i64x_(llvm::FixedVectorType::get(ir_.getInt64Ty(), lanes_)),
          f32x_(llvm::FixedVectorType::get(ir_.getFloatTy(), lanes_)),
          f64x_(llvm::FixedVectorType::get(ir_.getDoubleTy(), lanes_)),
          mask_(llvm::FixedVectorType::get(ir_.getInt1Ty(), lanes_)) {
        auto* ptr = ir_.getPtrTy();
        auto* signature = llvm::FunctionType::get(ir_.getInt32Ty(),
                                                  {ptr, ptr, ptr, ir_.getInt32Ty()}, false);
        auto* fn = llvm::Function::Create(signature, llvm::Function::ExternalLinkage,
                                          symbol, module);
        regs_ = fn->getArg(0);
        uniform_ = fn->getArg(1);
        predicates_ = fn->getArg(2);
        ir_.SetInsertPoint(llvm::BasicBlock::Create(context, "entry", fn));
        values_[kZero] = splat(0);
        if (lanes_ != 32) begin_slices(request, fn);
        emit(request);
    }

private:
    static bool may_replay(const CompileRequest& request) {
        // F2I.TRUNC checks its input range even with FP checks disabled.
        return request.check_fp || std::any_of(request.ops.begin(), request.ops.end(),
            [](const Op& op) { return op.code == Code::kTruncate; });
    }

    void emit(const CompileRequest& request) {
        const auto ops = request.ops;
        const bool check_fp = request.check_fp;
        // Keep loop-carried values in vector SSA. Each register live on
        // entry is loaded once. Only live-ins also written in the body
        // need a phi. Predicates and uniform inputs stay loop invariant.
        auto* entry = ir_.GetInsertBlock();
        auto* fn = entry->getParent();
        llvm::PHINode* passes = nullptr;
        llvm::PHINode* failures = nullptr;
        std::array<llvm::PHINode*, 256> carried{};
        if (request.repeat) {
            for (auto input : request.inputs) reg(input.local);
            for (const auto& op : ops) {
                if (op.guard != kTrue || check_fp || op.collective() ||
                    op.code == Code::kTruncate) predicate(op.guard);
                if (op.condition != kTrue) predicate(op.condition);
                if (op.code == Code::kAddCarry) predicate(op.carry_in2);
                for (unsigned j = 0; j < op.src.size(); ++j) {
                    const auto& src = op.src[j];
                    if (src.kind != Kind::kUniform) continue;
                    uniform(src.value);
                    if (op.reads_pair(j)) uniform(src.high().value);
                }
            }
            auto* loop = llvm::BasicBlock::Create(ir_.getContext(), "repeat", fn);
            ir_.CreateBr(loop);
            ir_.SetInsertPoint(loop);
            passes = ir_.CreatePHI(ir_.getInt32Ty(), 2);
            passes->addIncoming(fn->getArg(3), entry);
            if (may_replay(request)) {
                // One vector OR per pass, one mask extraction when done.
                failures = ir_.CreatePHI(mask_, 2);
                failures->addIncoming(llvm::Constant::getNullValue(mask_), entry);
            }
            for (auto output : request.outputs) {
                const auto r = output.local;
                if (!values_[r]) continue;
                auto* phi = ir_.CreatePHI(i32x_, 2);
                phi->addIncoming(values_[r], entry);
                values_[r] = carried[r] = phi;
            }
        }
        Value* replay = failures;
        unsigned written_predicates = 0;
        auto define_predicate = [&](unsigned p, Value* value) {
            auto* active = predicate(kTrue);
            masks_[p] = ir_.CreateAnd(value, active);
            masks_[p | kInvert] = ir_.CreateXor(masks_[p], active);
            written_predicates |= 1u << p;
        };
        for (const auto& op : ops) {
            auto* x = read(op.src[0]);
            auto* y = read(op.src[1]);
            auto* z = read(op.src[2]);
            if (op.fp64()) {
                x = pair(x, op.src[0]);
                y = pair(y, op.src[1]);
                z = pair(z, op.src[2]);
            }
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
            auto* next = eval(op, x, y, z, define_predicate);
            if (op.predicate_only() || (op.code == Code::kLut && op.pu != kTrue)) {
                auto* p = op.predicate_only() ? next : ir_.CreateICmpNE(next, splat(0));
                if (op.logical == 1) p = ir_.CreateOr(p, predicate(op.condition));
                else if (op.logical == 2) p = ir_.CreateXor(p, predicate(op.condition));
                else if (op.condition != kTrue) p = ir_.CreateAnd(p, predicate(op.condition));
                // Read the old Pp before defining an aliased Pu. A dual
                // LOP3 also writes its unmodified LUT to the destination GPR.
                define_predicate(op.predicate_output(), p);
                if (op.predicate_only()) continue;
            }
            if (op.code == Code::kLeaLow && op.pu != kTrue)
                define_predicate(op.pu, ir_.CreateICmpULT(next, y));
            if (check_fp && (op.arithmetic() || op.fp64())) {
                auto* bad = ir_.CreateOr(exceptional(x), exceptional(y));
                if (op.code == Code::kFma || op.code == Code::kDFma)
                    bad = ir_.CreateOr(bad, exceptional(z));
                bad = ir_.CreateOr(bad, exceptional(next));
                bad = ir_.CreateAnd(bad, predicate(op.guard));
                replay = replay ? ir_.CreateOr(replay, bad) : bad;
            }
            if (check_fp && op.code == Code::kBfloat) {
                // A BF16 value shifted up by 16 has the same IEEE class
                // in F32, including the distinction between zero and tiny.
                auto* bad = ir_.CreateOr(exceptional(x), exceptional(ir_.CreateShl(next, 16)));
                bad = ir_.CreateAnd(bad, predicate(op.guard));
                replay = replay ? ir_.CreateOr(replay, bad) : bad;
            }
            if (op.dst == kZero) continue;
            auto define = [&](unsigned r, Value* v) {
                if (op.guard != kTrue)
                    v = ir_.CreateSelect(predicate(op.guard), v, reg(r));
                values_[r] = v;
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
        if (passes) {
            auto* tail = ir_.GetInsertBlock();
            auto* left = ir_.CreateSub(passes, ir_.getInt32(1));
            passes->addIncoming(left, tail);
            if (failures) failures->addIncoming(replay, tail);
            for (auto output : request.outputs) {
                const auto r = output.local;
                if (carried[r]) carried[r]->addIncoming(values_[r], tail);
            }
            auto* done = llvm::BasicBlock::Create(ir_.getContext(), "done", fn);
            ir_.CreateCondBr(ir_.CreateICmpNE(left, ir_.getInt32(0)), passes->getParent(), done);
            ir_.SetInsertPoint(done);
        }
        // A failed speculative run has not written the tile. The SIMD path
        // can replay from the same inputs and repair only exceptional lanes.
        if (replay) {
            auto* fail = llvm::BasicBlock::Create(fn->getContext(), "replay", fn);
            auto* commit = llvm::BasicBlock::Create(fn->getContext(), "commit", fn);
            auto* bits = ir_.CreateBitCast(replay, ir_.getIntNTy(lanes_));
            ir_.CreateCondBr(ir_.CreateIsNotNull(bits), fail, commit);
            ir_.SetInsertPoint(fail);
            ir_.CreateRet(ir_.getInt32(0));
            ir_.SetInsertPoint(commit);
        }
        // The block is in SSA form. Even a long chain updating a single
        // accumulator reads that register at most once and stores it once.
        for (unsigned i = 0; i < request.outputs.size(); ++i) {
            const auto r = request.outputs[i].local;
            auto* dst = scratch_ ? address(scratch_, i) : address(regs_, r);
            ir_.CreateAlignedStore(reg(r), dst, alignment());
        }
        // Keep per-lane predicate outputs private across the slice loop.
        // A later checked slice can still request replay of the whole block.
        std::array<Value*, kTrue> packed{};
        for (unsigned bits = written_predicates; bits; bits &= bits - 1) {
            const auto p = std::countr_zero(bits);
            auto* value = ir_.CreateBitCast(masks_[p], ir_.getIntNTy(lanes_));
            if (slice_) {
                auto* shifted = ir_.CreateShl(ir_.CreateZExt(value, ir_.getInt32Ty()), slice_);
                value = ir_.CreateOr(partial_masks_[p], shifted);
                partial_masks_[p]->addIncoming(value, ir_.GetInsertBlock());
            }
            packed[p] = value;
        }
        if (slice_) finish_slices(request, fn);
        for (unsigned bits = written_predicates; bits; bits &= bits - 1) {
            const auto index = std::countr_zero(bits);
            auto* p = ir_.CreateInBoundsGEP(ir_.getInt32Ty(), predicates_,
                                             ir_.getInt32(kResultMask + index));
            ir_.CreateStore(packed[index], p);
        }
        ir_.CreateRet(ir_.getInt32(1));
    }

    llvm::IRBuilder<> ir_;
    unsigned lanes_;
    llvm::Type* i32x_;
    llvm::Type* i64x_;
    llvm::Type* f32x_;
    llvm::Type* f64x_;
    llvm::Type* mask_;
    Value* regs_;
    Value* uniform_;
    Value* predicates_;
    llvm::PHINode* slice_ = nullptr;
    std::array<llvm::PHINode*, kTrue> partial_masks_{};
    llvm::AllocaInst* scratch_ = nullptr;
    std::array<Value*, 256> values_{};
    std::array<Value*, 16> masks_{};
    std::array<Value*, 256> uniform_values_{};

    // Straight-line lane-local expressions are cheaper to compile as
    // small vectors. Keep all 32 lanes of an ordinary loop in flight so
    // the host can overlap independent accumulator chains. Wider element
    // types and expensive conversions can still justify slicing loops.
    static unsigned vector_width(const CompileRequest& request) {
        bool fp64 = false, narrow = !request.repeat;
        for (const auto& op : request.ops) {
            if (op.collective()) return 32;
            fp64 |= op.fp64();
            narrow |= op.code == Code::kAddCarry || (op.code == Code::kLut && op.pu != kTrue) ||
                      op.exact_conversion() || op.code == Code::kUnpackE4M3 ||
                      op.code == Code::kUnpackE5M2 || op.code == Code::kPackE4M3 ||
                      op.code == Code::kPackE5M2 || op.code == Code::kHalfMul ||
                      op.code == Code::kBfloatMul || op.code == Code::kDynamicPermute;
        }
        return fp64 ? 4 : narrow ? 8 : 32;
    }

    void begin_slices(const CompileRequest& request, llvm::Function* fn) {
        // Keep earlier slices private until the last slice has succeeded.
        // Only blocks without a replay path may update disjoint lanes directly.
        if (may_replay(request)) {
            const unsigned count = request.outputs.size() * 32;
            scratch_ = ir_.CreateAlloca(ir_.getInt32Ty(), ir_.getInt32(count));
            scratch_->setAlignment(llvm::Align(64));
        }
        auto* entry = ir_.GetInsertBlock();
        auto* body = llvm::BasicBlock::Create(ir_.getContext(), "slice", fn);
        ir_.CreateBr(body);
        ir_.SetInsertPoint(body);
        slice_ = ir_.CreatePHI(ir_.getInt32Ty(), 2);
        slice_->addIncoming(ir_.getInt32(0), entry);
        unsigned writes = 0;
        for (const auto& op : request.ops) writes |= op.predicate_writes();
        for (; writes; writes &= writes - 1) {
            auto*& value = partial_masks_[std::countr_zero(writes)];
            value = ir_.CreatePHI(ir_.getInt32Ty(), 2);
            value->addIncoming(ir_.getInt32(0), entry);
        }
    }

    void finish_slices(const CompileRequest& request, llvm::Function* fn) {
        auto* next = ir_.CreateAdd(slice_, ir_.getInt32(lanes_));
        auto* done = llvm::BasicBlock::Create(ir_.getContext(), "slices_done", fn);
        slice_->addIncoming(next, ir_.GetInsertBlock());
        ir_.CreateCondBr(ir_.CreateICmpNE(next, ir_.getInt32(32)), slice_->getParent(), done);
        ir_.SetInsertPoint(done);
        slice_ = nullptr;
        if (!scratch_) return;
        for (unsigned i = 0; i < request.outputs.size(); ++i) {
            auto* dst = address(regs_, request.outputs[i].local);
            ir_.CreateMemCpy(dst, llvm::Align(64), address(scratch_, i), llvm::Align(64),
                             sizeof(Register));
        }
    }

    Value* splat(std::uint32_t v) { return ir_.CreateVectorSplat(lanes_, ir_.getInt32(v)); }

    Value* exceptional(Value* bits) {
        if (bits->getType() == i64x_) {
            auto wide = [&](std::uint64_t v) { return ir_.CreateVectorSplat(lanes_, ir_.getInt64(v)); };
            auto* mag = ir_.CreateAnd(bits, wide(0x7fffffffffffffffULL));
            auto* tiny = ir_.CreateICmpULT(ir_.CreateSub(mag, wide(1)), wide(0x000fffffffffffffULL));
            return ir_.CreateOr(tiny, ir_.CreateICmpUGE(mag, wide(0x7ff0000000000000ULL)));
        }
        auto* mag = ir_.CreateAnd(bits, splat(0x7fffffffu));
        // Unsigned subtraction excludes both signs of zero.
        auto* subnormal = ir_.CreateICmpULT(ir_.CreateSub(mag, splat(1)), splat(0x007fffffu));
        return ir_.CreateOr(subnormal, ir_.CreateICmpUGE(mag, splat(0x7f800000u)));
    }

    llvm::Align alignment() const { return llvm::Align(slice_ ? lanes_ * 4 : 64); }

    Value* address(Value* base, unsigned r) {
        Value* offset = ir_.getInt32(r * 32);
        if (slice_) offset = ir_.CreateAdd(offset, slice_);
        return ir_.CreateInBoundsGEP(ir_.getInt32Ty(), base, offset);
    }

    Value* reg(unsigned r) {
        if (!values_[r])
            values_[r] = ir_.CreateAlignedLoad(i32x_, address(regs_, r), alignment());
        return values_[r];
    }

    Value* scalar(Value* base, unsigned index) {
        auto* p = ir_.CreateInBoundsGEP(ir_.getInt32Ty(), base, ir_.getInt32(index));
        return ir_.CreateLoad(ir_.getInt32Ty(), p);
    }

    Value* predicate(unsigned p) {
        if (!masks_[p]) {
            Value* bits = scalar(predicates_, p);
            if (slice_) bits = ir_.CreateTrunc(ir_.CreateLShr(bits, slice_), ir_.getIntNTy(lanes_));
            masks_[p] = ir_.CreateBitCast(bits, mask_);
        }
        return masks_[p];
    }

    Value* uniform(unsigned r) {
        auto& v = uniform_values_[r];
        if (!v) v = ir_.CreateVectorSplat(lanes_, scalar(uniform_, r));
        return v;
    }

    Value* read(const Source& src) {
        Value* v = nullptr;
        switch (src.kind) {
            case Kind::kGpr: v = reg(src.value); break;
            case Kind::kUniform: v = uniform(src.value); break;
            case Kind::kLiteral: v = splat(src.value); break;
        }
        switch (src.mod) {
            case Mod::kNone:     return v;
            case Mod::kIntNeg:   return ir_.CreateNeg(v);
            case Mod::kComplement: return ir_.CreateNot(v);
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
                case 0: return llvm::Constant::getNullValue(c->getType());
                case 1: return ir_.CreateNot(c);
                case 2: return c;
                default: return llvm::Constant::getAllOnesValue(c->getType());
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
        auto* i16x = llvm::FixedVectorType::get(ir_.getInt16Ty(), lanes_);
        auto* f16x = llvm::FixedVectorType::get(ir_.getHalfTy(), lanes_);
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
            auto* f16x = llvm::FixedVectorType::get(ir_.getHalfTy(), lanes_);
            auto* i16x = llvm::FixedVectorType::get(ir_.getInt16Ty(), lanes_);
            auto* half = ir_.CreateFPTrunc(ir_.CreateBitCast(input, f32x_), f16x);
            bits = ir_.CreateZExt(ir_.CreateBitCast(half, i16x), i32x_);
        }
        return ir_.CreateSelect(nan, splat(0x7fffu), bits);
    }

    // Match pack_fp8 in simd.cpp. Bound shifts even on subnormal FP32
    // inputs. All operations are integral, independent of the host FP mode.
    Value* pack_fp8(Value* input, bool e4m3) {
        auto min = [&](Value* x, unsigned y) {
            return ir_.CreateBinaryIntrinsic(llvm::Intrinsic::umin, x, splat(y));
        };
        const auto first = e4m3 ? 121u : 113u;
        const auto drop = e4m3 ? 20u : 21u;
        auto* magnitude = ir_.CreateAnd(input, splat(0x7fffffffu));
        auto* exponent = ir_.CreateLShr(magnitude, 23);
        auto* tiny = ir_.CreateICmpULT(exponent, splat(first));
        auto* fraction = ir_.CreateOr(ir_.CreateAnd(input, splat(0x7fffffu)), splat(0x800000u));
        auto* normal = ir_.CreateSub(magnitude, splat((first - 1) << 23));
        auto* value = ir_.CreateSelect(tiny, fraction, normal);
        auto* distance = ir_.CreateSub(splat(first + drop), exponent);
        auto* shift = ir_.CreateSelect(tiny, min(distance, 25), splat(drop));
        auto* half = ir_.CreateShl(splat(1), ir_.CreateSub(shift, splat(1)));
        auto* parity = ir_.CreateAnd(ir_.CreateLShr(value, shift), splat(1));
        auto* bias = ir_.CreateAdd(ir_.CreateSub(half, splat(1)), parity);
        auto* rounded = ir_.CreateLShr(ir_.CreateAdd(value, bias), shift);
        auto* sign = ir_.CreateAnd(ir_.CreateLShr(input, 24), splat(128));
        auto* bits = ir_.CreateOr(sign, min(rounded, e4m3 ? 126 : 123));
        return ir_.CreateSelect(ir_.CreateICmpUGT(magnitude, splat(0x7f800000u)), splat(127), bits);
    }

    Value* unpack_fp8(Value* input, bool e4m3) {
        auto* mag = ir_.CreateAnd(input, splat(127));
        auto* sign = ir_.CreateShl(ir_.CreateAnd(input, splat(128)), 8);
        auto* bits = ir_.CreateShl(mag, 8);
        if (e4m3) {
            // Normalization of m * 2^-9 depends on the leading bit of m.
            bits = ir_.CreateMul(mag, splat(0x1800));
            auto range = [&](unsigned lo, unsigned offset, unsigned shift) {
                auto* h = ir_.CreateAdd(splat(offset), ir_.CreateShl(mag, shift));
                bits = ir_.CreateSelect(ir_.CreateICmpUGE(mag, splat(lo)), h, bits);
            };
            range(2, 0x1800, 9);
            range(4, 0x1c00, 8);
            range(8, 0x2000, 7);
        }
        const auto nan = ir_.CreateICmpUGT(mag, splat(e4m3 ? 126 : 124));
        return ir_.CreateSelect(nan, splat(0x7fff), ir_.CreateOr(sign, bits));
    }

    // See bfloat_product in simd.cpp. Normalize an exact 8x8-bit product
    // and round at the BF16 boundary, including gradual underflow.
    Value* bfloat_product(Value* a, Value* b) {
        auto max = [&](Value* x, Value* y) {
            return ir_.CreateBinaryIntrinsic(llvm::Intrinsic::smax, x, y);
        };
        auto min = [&](Value* x, Value* y) {
            return ir_.CreateBinaryIntrinsic(llvm::Intrinsic::smin, x, y);
        };
        auto* x = ir_.CreateAnd(a, splat(0x7fff));
        auto* y = ir_.CreateAnd(b, splat(0x7fff));
        auto* sign = ir_.CreateAnd(ir_.CreateXor(a, b), splat(0x8000));
        auto* ex = ir_.CreateLShr(x, 7);
        auto* ey = ir_.CreateLShr(y, 7);
        auto sig = [&](Value* m, Value* e) {
            auto* one = ir_.CreateSelect(ir_.CreateIsNull(e), splat(0), splat(128));
            return ir_.CreateOr(one, ir_.CreateAnd(m, splat(127)));
        };
        auto* raw = ir_.CreateMul(sig(x, ex), sig(y, ey));
        auto* bits = ir_.CreateBitCast(ir_.CreateUIToFP(raw, f32x_), i32x_);
        auto* scales = ir_.CreateAdd(max(ex, splat(1)), max(ey, splat(1)));
        auto* e = ir_.CreateSub(ir_.CreateAdd(scales, ir_.CreateLShr(bits, 23)), splat(268));
        auto* shift = max(splat(16), min(splat(25), ir_.CreateSub(splat(17), e)));
        auto* mant = ir_.CreateOr(ir_.CreateAnd(bits, splat(0x7fffff)), splat(0x800000));
        auto* parity = ir_.CreateAnd(ir_.CreateLShr(mant, shift), splat(1));
        auto* half = ir_.CreateShl(splat(1), ir_.CreateSub(shift, splat(1)));
        auto* bias = ir_.CreateAdd(ir_.CreateSub(half, splat(1)), parity);
        auto* rounded = ir_.CreateLShr(ir_.CreateAdd(mant, bias), shift);
        auto* scale = ir_.CreateShl(max(splat(0), ir_.CreateSub(e, splat(1))), 7);
        auto* inf = splat(0x7f80);
        auto* mag = min(ir_.CreateAdd(scale, rounded), inf);
        auto* largest = max(x, y);
        auto* nan = ir_.CreateOr(ir_.CreateICmpUGT(largest, inf), ir_.CreateIsNull(raw));
        auto* special = ir_.CreateSelect(nan, splat(0x7fff), ir_.CreateOr(sign, inf));
        return ir_.CreateSelect(ir_.CreateICmpUGE(largest, inf), special, ir_.CreateOr(sign, mag));
    }

    Value* dynamic_permute(Value* a, Value* selector, Value* c) {
        Value* result = splat(0);
        for (unsigned i = 0; i < 4; ++i) {
            auto* code = ir_.CreateLShr(selector, 4 * i);
            auto* high = ir_.CreateIsNotNull(ir_.CreateAnd(code, splat(4)));
            auto* sign = ir_.CreateIsNotNull(ir_.CreateAnd(code, splat(8)));
            auto* shift = ir_.CreateShl(ir_.CreateAnd(code, splat(3)), 3);
            auto* raw = ir_.CreateLShr(ir_.CreateSelect(high, c, a), shift);
            auto* mask = ir_.CreateAShr(ir_.CreateShl(raw, 24), 31);
            auto* byte = ir_.CreateAnd(ir_.CreateSelect(sign, mask, raw), splat(255));
            result = ir_.CreateOr(result, ir_.CreateShl(byte, 8 * i));
        }
        return result;
    }

    Value* permute(Value* a, Value* b, unsigned selector) {
        // Each 32-bit lane indexes its own four bytes in either source.
        std::array<int, 128> indices;
        const unsigned size = lanes_ * 4;
        for (unsigned i = 0; i < size; ++i) {
            const unsigned byte = (selector >> (4 * (i & 3))) & 7u;
            indices[i] = (i & ~3u) + (byte & 3u) + ((byte & 4u) ? size : 0);
        }
        auto* bytes = llvm::FixedVectorType::get(ir_.getInt8Ty(), size);
        auto* value = ir_.CreateShuffleVector(ir_.CreateBitCast(a, bytes),
                                              ir_.CreateBitCast(b, bytes),
                                              llvm::ArrayRef<int>(indices.data(), size));
        return ir_.CreateBitCast(value, i32x_);
    }

    Value* shuffle(const Op& op, Value* a) {
        std::array<int, 32> indices;
        const unsigned d = op.aux;
        for (unsigned i = 0; i < indices.size(); ++i) {
            if (op.code == Code::kShuffleUp) indices[i] = i < d ? i : i - d;
            else if (op.code == Code::kShuffleDown) indices[i] = i + d >= 32 ? i : i + d;
            else indices[i] = op.code == Code::kShuffleIndex ? d : i ^ d;
        }
        auto* active = predicate(op.guard);
        auto* peer = ir_.CreateShuffleVector(a, a, indices);
        auto* live = ir_.CreateShuffleVector(active, active, indices);
        return ir_.CreateSelect(live, peer, a);
    }

    Value* eval(const Op& op, Value* a, Value* b, Value* c, auto define_predicate) {
        switch (op.code) {
            case Code::kMov: return a;
            case Code::kShiftLeft: return ir_.CreateShl(a, op.aux);
            case Code::kShiftRight: return ir_.CreateLShr(a, op.aux);
            case Code::kShiftSigned: return ir_.CreateAShr(a, op.aux);
            case Code::kSignExtend: return ir_.CreateAShr(ir_.CreateShl(a, op.aux), op.aux);
            case Code::kPopcount: return ir_.CreateIntrinsic(llvm::Intrinsic::ctpop, {i32x_}, {a});
            case Code::kShuffleUp:
            case Code::kShuffleDown:
            case Code::kShuffleIndex:
            case Code::kButterfly: return shuffle(op, a);
            case Code::kBallot: {
                auto* live = ir_.CreateAnd(predicate(op.guard), predicate(op.condition));
                return ir_.CreateVectorSplat(lanes_, ir_.CreateBitCast(live, ir_.getInt32Ty()));
            }
            case Code::kPermute: return permute(a, b, op.bytes);
            case Code::kDynamicPermute: return dynamic_permute(a, b, c);
            case Code::kAdd3: return ir_.CreateAdd(ir_.CreateAdd(a, b), c);
            case Code::kAddCarry: {
                // Keep each addition at 32 bits. b+carry can equal
                // 2^32, in which case sum == a still carries.
                auto add = [&](Value* x, Value* y, unsigned p) {
                    auto* sum = ir_.CreateAdd(x, y);
                    if (p == kTrue) sum = ir_.CreateAdd(sum, splat(1));
                    else if (p != kFalse)
                        sum = ir_.CreateAdd(sum, ir_.CreateZExt(predicate(p), i32x_));
                    Value* carry = nullptr;
                    if (op.predicate_writes()) {
                        carry = p == kTrue ? ir_.CreateICmpULE(sum, x) : ir_.CreateICmpULT(sum, x);
                        if (p != kFalse && p != kTrue) {
                            auto* exact = ir_.CreateAnd(predicate(p), ir_.CreateICmpEQ(sum, x));
                            carry = ir_.CreateOr(carry, exact);
                        }
                    }
                    return std::pair{sum, carry};
                };
                const auto [ab, first] = add(a, b, op.condition);
                const auto [abc, second] = add(ab, c, op.carry_in2);
                // Both carry inputs are consumed before any output write.
                if (op.pu != kTrue)
                    define_predicate(op.pu, ir_.CreateOr(first, second));
                if (op.pv != kTrue)
                    define_predicate(op.pv, ir_.CreateAnd(first, second));
                return abc;
            }
            case Code::kMad: return ir_.CreateAdd(ir_.CreateMul(a, b), c);
            case Code::kMadCarry: {
                auto* sum = ir_.CreateAdd(ir_.CreateMul(a, b), c);
                return ir_.CreateAdd(sum, ir_.CreateZExt(predicate(op.condition), i32x_));
            }
            case Code::kLeaLow: return ir_.CreateAdd(ir_.CreateShl(a, op.aux), b);
            case Code::kLeaHigh:
            case Code::kLeaSignedHigh: {
                auto* hi = op.code == Code::kLeaSignedHigh ? ir_.CreateAShr(a, 31) : c;
                // LLVM's shift by the operand width is poison.
                if (op.aux != 0)
                    hi = ir_.CreateOr(ir_.CreateShl(hi, op.aux), ir_.CreateLShr(a, 32 - op.aux));
                auto* carry = ir_.CreateZExt(predicate(op.condition), i32x_);
                return ir_.CreateAdd(ir_.CreateAdd(hi, b), carry);
            }
            case Code::kAddPair: return ir_.CreateAdd(pair(a, op.src[0]), pair(b, op.src[1]));
            case Code::kZeroPair: return llvm::Constant::getNullValue(i64x_);
            case Code::kMadWide:
            case Code::kMadHigh: {
                auto* x = op.aux ? ir_.CreateSExt(a, i64x_) : ir_.CreateZExt(a, i64x_);
                auto* y = op.aux ? ir_.CreateSExt(b, i64x_) : ir_.CreateZExt(b, i64x_);
                return ir_.CreateAdd(ir_.CreateMul(x, y), pair(c, op.src[2]));
            }
            case Code::kMinMax: {
                auto* less = op.aux ? ir_.CreateICmpSLT(a, b) : ir_.CreateICmpULT(a, b);
                auto* take_a = ir_.CreateICmpEQ(less, predicate(op.condition));
                return ir_.CreateSelect(take_a, a, b);
            }
            case Code::kCompare: return compare(op.aux, a, b);
            case Code::kFCompare: {
                // SASS FCMP uses LT, EQ, GT, UNORDERED in the four bits.
                using C = llvm::CmpInst;
                static constexpr C::Predicate test[]{
                    C::FCMP_FALSE, C::FCMP_OLT, C::FCMP_OEQ, C::FCMP_OLE,
                    C::FCMP_OGT, C::FCMP_ONE, C::FCMP_OGE, C::FCMP_ORD,
                    C::FCMP_UNO, C::FCMP_ULT, C::FCMP_UEQ, C::FCMP_ULE,
                    C::FCMP_UGT, C::FCMP_UNE, C::FCMP_UGE, C::FCMP_TRUE};
                return ir_.CreateFCmp(test[op.aux], ir_.CreateBitCast(a, f32x_),
                                      ir_.CreateBitCast(b, f32x_));
            }
            case Code::kI2F:
            case Code::kI2FP:
                return ir_.CreateBitCast(op.aux ? ir_.CreateSIToFP(a, f32x_) :
                                                 ir_.CreateUIToFP(a, f32x_), i32x_);
            case Code::kTruncate:
                return ir_.CreateFPToSI(ir_.CreateBitCast(a, f32x_), i32x_);
            case Code::kWidenHalf: return widen_half(a, op.aux);
            case Code::kHalfMul:
            case Code::kBfloatMul: {
                auto product = [&](unsigned j) {
                    const auto high_a = op.half_index(0, j), high_b = op.half_index(1, j);
                    if (op.code == Code::kBfloatMul)
                        return bfloat_product(high_a ? ir_.CreateLShr(a, 16) : a,
                                              high_b ? ir_.CreateLShr(b, 16) : b);
                    auto* x = ir_.CreateBitCast(widen_half(a, high_a), f32x_);
                    auto* y = ir_.CreateBitCast(widen_half(b, high_b), f32x_);
                    return pack16(ir_.CreateBitCast(ir_.CreateFMul(x, y), i32x_), false);
                };
                return ir_.CreateOr(product(0), ir_.CreateShl(product(1), 16));
            }
            case Code::kHalfToBfloat: return pack16(widen_half(a, op.aux), true);
            case Code::kBfloatToHalf: {
                auto* input = op.aux ? ir_.CreateLShr(a, 16) : a;
                return pack16(ir_.CreateShl(input, 16), false);
            }
            case Code::kPackE4M3:
            case Code::kPackE5M2: {
                const bool e4m3 = op.code == Code::kPackE4M3;
                auto* hi = op.aux ? ir_.CreateAnd(c, splat(0xffff0000u)) : ir_.CreateShl(c, 16);
                auto* lo = ir_.CreateOr(ir_.CreateShl(pack_fp8(a, e4m3), 8), pack_fp8(b, e4m3));
                return ir_.CreateOr(hi, lo);
            }
            case Code::kUnpackE4M3:
            case Code::kUnpackE5M2: {
                const bool e4m3 = op.code == Code::kUnpackE4M3;
                auto* input = op.aux ? ir_.CreateLShr(a, 16) : a;
                auto* lo = unpack_fp8(input, e4m3);
                auto* hi = unpack_fp8(ir_.CreateLShr(input, 8), e4m3);
                return ir_.CreateOr(lo, ir_.CreateShl(hi, 16));
            }
            case Code::kBfloat: {
                // Unchecked scalar F2F keeps the host's raw NaN payload.
                auto* parity = ir_.CreateAnd(ir_.CreateLShr(a, 16), splat(1));
                auto* bias = ir_.CreateAdd(parity, splat(0x7fff));
                return ir_.CreateLShr(ir_.CreateAdd(a, bias), 16);
            }
            case Code::kPack16:
                return ir_.CreateOr(ir_.CreateShl(pack16(a, op.aux), 16),
                                    pack16(b, op.aux));
            case Code::kAbs:
                return ir_.CreateSelect(ir_.CreateICmpSLT(a, splat(0)),
                                        ir_.CreateNeg(a), a);
            case Code::kLut: return lut(op.aux, a, b, c);
            case Code::kPredicateLut:
                return lut(op.aux, predicate(op.predicate_inputs[0]),
                           predicate(op.predicate_inputs[1]), predicate(op.predicate_inputs[2]));
            case Code::kLutPredicate:
                return ir_.CreateICmpNE(lut(op.aux, a, b, c), splat(0));
            case Code::kSelect:
            case Code::kFSelect: return ir_.CreateSelect(predicate(op.condition), a, b);
            case Code::kFAdd:
            case Code::kFMul:
            case Code::kDAdd:
            case Code::kDMul:
            case Code::kDFma:
            case Code::kFma: break;
        }

        auto* type = op.fp64() ? f64x_ : f32x_;
        auto* x = ir_.CreateBitCast(a, type);
        auto* y = ir_.CreateBitCast(b, type);
        Value* out;
        if (op.code == Code::kFAdd || op.code == Code::kDAdd) out = ir_.CreateFAdd(x, y);
        else if (op.code == Code::kFMul || op.code == Code::kDMul) out = ir_.CreateFMul(x, y);
        else out = ir_.CreateIntrinsic(llvm::Intrinsic::fma, {type},
                                        {x, y, ir_.CreateBitCast(c, type)});
        if (op.sat) {
            auto* zero = llvm::ConstantFP::get(type, 0.0);
            auto* one = llvm::ConstantFP::get(type, 1.0);
            out = ir_.CreateSelect(ir_.CreateFCmpOGT(out, one), one, out);
            out = ir_.CreateSelect(ir_.CreateFCmpOGT(out, zero), out, zero);
        }
        return ir_.CreateBitCast(out, op.fp64() ? i64x_ : i32x_);
    }
};

using Binaries = std::vector<std::shared_ptr<const Compiled>>;

llvm::Expected<Binaries> assemble(std::span<const CompileRequest> requests) {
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
    auto symbol = [](std::size_t index) { return "warp_" + std::to_string(index); };
    for (std::size_t i = 0; i < requests.size(); ++i)
        Emitter(*module, *ctx, symbol(i), requests[i]);
    if (llvm::verifyModule(*module, &llvm::errs()))
        return llvm::createStringError(llvm::inconvertibleErrorCode(),
                                       "invalid semu vector module");

    llvm::orc::ThreadSafeModule tsm(std::move(module), std::move(ctx));
    if (auto err = (*jit)->addIRModule(std::move(tsm))) return err;
    // Functions within one module share the ORC session. Eviction of
    // any other block cannot invalidate a worker's live code pointer.
    std::shared_ptr<llvm::orc::LLJIT> owner(std::move(*jit));
    Binaries result;
    result.reserve(requests.size());
    for (std::size_t i = 0; i < requests.size(); ++i) {
        auto address = owner->lookup(symbol(i));
        if (!address) return address.takeError();
        result.push_back(std::make_shared<const Compiled>(
            Compiled{address->toPtr<Compiled::Entry>(), owner}));
    }
    return result;
}

struct CacheEntry {
    std::vector<Op> ops;
    bool check_fp;
    bool repeat;
    std::shared_ptr<const Compiled> code;
};

constexpr std::size_t kCacheBlocks = 64;
constexpr std::size_t kLaunchBudget = 1024;

// Estimate the expansion of the expensive operations. One E4M3
// unpack emits two sign/exponent conversions and six normalization selects.
// Counting it as a single add lets a few long straight-line blocks dominate
// cold compilation. Repeated bodies, like other blocks, are charged once.
std::size_t cost(const CompileRequest& req) {
    std::size_t total = 0;
    for (const auto& op : req.ops) {
        switch (op.code) {
            case Code::kPackE4M3:
            case Code::kPackE5M2: total += 56; break;
            case Code::kUnpackE4M3: total += 40; break;
            case Code::kUnpackE5M2: total += 16; break;
            case Code::kHalfToBfloat: total += 16; break;
            case Code::kBfloatToHalf: total += 8; break;
            case Code::kHalfMul: total += 48; break;
            case Code::kBfloatMul: total += 80; break;
            // Two input masks and two compare chains.
            case Code::kAddCarry: total += 80; break;
            case Code::kDynamicPermute: total += 56; break;
            default: ++total; break;
        }
    }
    return total;
}

bool matches(const CompileRequest& req, const auto& entry) {
    return req.check_fp == entry.check_fp && req.repeat == entry.repeat &&
           std::equal(req.ops.begin(), req.ops.end(), entry.ops.begin(), entry.ops.end());
}

void compile_cached(std::span<const CompileRequest> requests) {
    // Exact keys include all operands, guards, modifiers and literals.
    // Only plan construction takes this lock. Batch a bounded set of
    // misses into one compilation to amortize LLJIT startup on small blocks.
    static std::mutex mutex;
    static std::list<CacheEntry> cache;
    constexpr std::size_t batch_size = 16;
    std::lock_guard lock(mutex);
    while (!requests.empty()) {
        const auto batch = requests.first(std::min(batch_size, requests.size()));
        requests = requests.subspan(batch.size());
        std::vector<CompileRequest> misses;
        std::array<std::size_t, batch_size> indices{};
        for (std::size_t i = 0; i < batch.size(); ++i) {
            const auto& req = batch[i];
            auto same = [&](const auto& entry) { return matches(req, entry); };
            const auto hit = std::find_if(cache.begin(), cache.end(), same);
            if (hit != cache.end()) {
                *req.output = hit->code;
                cache.splice(cache.begin(), cache, hit);
                continue;
            }
            const auto pending = std::find_if(misses.begin(), misses.end(), same);
            indices[i] = static_cast<std::size_t>(pending - misses.begin());
            if (pending == misses.end()) misses.push_back(req);
        }
        if (misses.empty()) continue;
        auto binaries = assemble(misses);
        if (!binaries) {
            llvm::logAllUnhandledErrors(binaries.takeError(), llvm::errs(),
                                        "semu: using SIMD after JIT failure: ");
            continue;
        }
        for (std::size_t i = 0; i < batch.size(); ++i)
            if (!*batch[i].output) *batch[i].output = (*binaries)[indices[i]];
        for (std::size_t i = 0; i < misses.size(); ++i) {
            const auto& req = misses[i];
            cache.push_front({{req.ops.begin(), req.ops.end()}, req.check_fp, req.repeat,
                               (*binaries)[i]});
            if (cache.size() > kCacheBlocks) cache.pop_back();
        }
    }
}

}  // namespace

bool llvm_available() {
    // i32 -> <32 x i1> maps bit 0 to lane 0 on little-endian targets.
    static const bool ready = std::endian::native == std::endian::little &&
                              !llvm::InitializeNativeTarget() &&
                              !llvm::InitializeNativeTargetAsmPrinter();
    return ready;
}

void compile(std::span<const CompileRequest> requests) {
    // Repeated launches must not evict the very blocks needed at the
    // start of the next launch. Small plans fit without an admission pass.
    if (requests.size() <= kCacheBlocks) {
        std::size_t total = 0;
        for (const auto& req : requests) total += cost(req);
        if (total <= kLaunchBudget) return compile_cached(requests);
    }
    // Admit a stable set of complete blocks, preferring counted loops.
    // The rest stay on SIMD. Repeated blocks consume the budget only once.
    std::vector<CompileRequest> admitted;
    std::vector<std::pair<std::size_t, std::size_t>> copies;
    std::size_t remaining = kLaunchBudget;
    for (bool repeat : {true, false}) {
        for (std::size_t i = 0; i < requests.size(); ++i) {
            const auto& req = requests[i];
            if (req.repeat != repeat) continue;
            auto same = [&](const auto& entry) { return matches(req, entry); };
            const auto hit = std::find_if(admitted.begin(), admitted.end(), same);
            if (hit != admitted.end()) {
                copies.emplace_back(i, hit - admitted.begin());
            } else if (const auto weight = cost(req);
                       admitted.size() < kCacheBlocks && weight <= remaining) {
                admitted.push_back(req);
                remaining -= weight;
            }
        }
    }
    compile_cached(admitted);
    for (const auto& [dst, src] : copies) *requests[dst].output = *admitted[src].output;
}

}  // namespace semu::fast
