// Native special functions on sm_120. Explicit intrinsics control their
// own denormal behavior independently of the surrounding function's mode.
#include "SASS.h"
#include "llvm/CodeGen/GlobalISel/MachineIRBuilder.h"
#include "llvm/CodeGen/MachineFunctionPass.h"
#include "llvm/CodeGen/MachineRegisterInfo.h"
#include "llvm/IR/IntrinsicsNVPTX.h"

using namespace llvm;
using namespace TargetOpcode;

namespace {
class SpecialFunction {
  MachineIRBuilder B;
  const LLT T = LLT::scalar(32), P = LLT::scalar(1);

  Register native(unsigned Opcode, Register X) {
    return B.buildInstr(Opcode, {T}, {X}).getReg(0);
  }
  Register scale(Register X, double Factor) {
    return B.buildInstr(SASS::FMUL_IEEE, {T}, {X, B.buildFConstant(T, Factor)})
        .getReg(0);
  }

  Register nearOne(Register X, Register Estimate, unsigned Op) {
    // The absolute error of MUFU.LG2 is significant near its zero. With
    // |y| < 1/32, the omitted terms of log(1+y)/y have magnitude at most
    // (1/32)^4 / (5*(1-1/32)). The subtraction itself is exact here.
    auto Y = B.buildFAdd(T, X, B.buildFConstant(T, -1.0));
    auto Nearby = B.buildICmp(CmpInst::ICMP_ULT, P, B.buildFAbs(T, Y),
                              B.buildConstant(T, 0x3d000000));
    auto A = B.buildFMA(T, Y, B.buildFConstant(T, -0.25),
                        B.buildFConstant(T, 1.0 / 3.0));
    auto C = B.buildFMA(T, Y, A, B.buildFConstant(T, -0.5));
    auto Q = B.buildFMA(T, Y, C, B.buildFConstant(T, 1.0));
    Register Log = B.buildFMul(T, Y, Q).getReg(0);
    if (Op == G_FLOG2)
      Log = scale(Log, 0x1.715476p0);
    else if (Op == G_FLOG10)
      Log = scale(Log, 0x1.bcb7b2p-2);
    return B.buildSelect(T, Nearby, Log, Estimate).getReg(0);
  }

  Register evaluate(unsigned Op, Register X, bool FTZ) {
    if (Op == SASS::MUFU_TANH) {
      // TANH preserves tiny inputs on this target.
      if (FTZ)
        X = B.buildInstr(SASS::FMUL_FTZ, {T}, {X, B.buildFConstant(T, 1.0)})
                .getReg(0);
      return native(Op, X);
    }
    if (FTZ)
      return native(Op, X);

    // MUFU flushes subnormals. Scale small inputs to normal numbers before
    // the operation and undo the scale in the result. Integer comparisons
    // preserve the distinction even under a function-wide FTZ attribute.
    bool Exp = Op == SASS::MUFU_EX2;
    Register Small, Scaled;
    if (Exp) {
      // Negative IEEE bit patterns greater than -126.0 produce a result
      // below the minimum normal. Negative NaNs also follow this arm.
      Small =
          B.buildICmp(CmpInst::ICMP_UGT, P, X, B.buildConstant(T, 0xc2fc0000))
              .getReg(0);
      Scaled = B.buildFAdd(T, X, B.buildFConstant(T, 24.0)).getReg(0);
    } else {
      auto Abs = B.buildFAbs(T, X);
      Small =
          B.buildICmp(CmpInst::ICMP_ULT, P, Abs, B.buildConstant(T, 0x00800000))
              .getReg(0);
      Scaled = scale(X, 0x1p24);
    }
    auto Y = native(Op, B.buildSelect(T, Small, Scaled, X).getReg(0));
    Register Adjusted;
    if (Op == SASS::MUFU_LG2)
      Adjusted = B.buildFAdd(T, Y, B.buildFConstant(T, -24.0)).getReg(0);
    else
      Adjusted = scale(Y, Exp                     ? 0x1p-24
                          : Op == SASS::MUFU_SQRT ? 0x1p-12
                                                  : 0x1p12);
    return B.buildSelect(T, Small, Adjusted, Y).getReg(0);
  }

public:
  explicit SpecialFunction(MachineInstr &I) : B(I) {}
  bool lower(MachineInstr &I, bool FTZ) {
    if (I.getNumExplicitDefs() != 1 ||
        I.getMF()->getRegInfo().getType(I.getOperand(0).getReg()) != T)
      return false;
    unsigned Op;
    double InputScale = 1.0, OutputScale = 1.0;
    bool IntrinsicOp = I.getOpcode() == G_INTRINSIC;
    if (IntrinsicOp) {
      switch (I.getOperand(1).getIntrinsicID()) {
      case Intrinsic::nvvm_div_approx_ftz_f: {
        auto R = native(SASS::MUFU_RCP, I.getOperand(3).getReg());
        B.buildInstr(SASS::FMUL_FTZ, {I.getOperand(0).getReg()},
                     {I.getOperand(2).getReg(), R});
        I.eraseFromParent();
        return true;
      }
      case Intrinsic::nvvm_rcp_approx_ftz_f:
        Op = SASS::MUFU_RCP;
        FTZ = true;
        break;
      case Intrinsic::nvvm_rsqrt_approx_ftz_f:
      case Intrinsic::nvvm_rsqrt_approx_f:
        Op = SASS::MUFU_RSQ;
        FTZ = I.getOperand(1).getIntrinsicID() ==
              Intrinsic::nvvm_rsqrt_approx_ftz_f;
        break;
      case Intrinsic::nvvm_sqrt_approx_ftz_f:
      case Intrinsic::nvvm_sqrt_approx_f:
        Op = SASS::MUFU_SQRT;
        FTZ = I.getOperand(1).getIntrinsicID() ==
              Intrinsic::nvvm_sqrt_approx_ftz_f;
        break;
      case Intrinsic::nvvm_lg2_approx_ftz_f:
      case Intrinsic::nvvm_lg2_approx_f:
        Op = SASS::MUFU_LG2;
        FTZ = I.getOperand(1).getIntrinsicID() ==
              Intrinsic::nvvm_lg2_approx_ftz_f;
        break;
      case Intrinsic::nvvm_ex2_approx_ftz:
      case Intrinsic::nvvm_ex2_approx:
        Op = SASS::MUFU_EX2;
        FTZ =
            I.getOperand(1).getIntrinsicID() == Intrinsic::nvvm_ex2_approx_ftz;
        break;
      default:
        return false;
      }
    } else {
      if (!I.getFlag(MachineInstr::FmAfn))
        return false;
      switch (I.getOpcode()) {
      case G_FLOG:
      case G_FLOG10:
        // log_b(x) = log2(x) * log_b(2).
        OutputScale = I.getOpcode() == G_FLOG ? 0x1.62e430p-1 : 0x1.344136p-2;
        [[fallthrough]];
      case G_FLOG2:
        Op = SASS::MUFU_LG2;
        break;
      case G_FEXP:
      case G_FEXP10:
        // b^x = exp2(x * log2(b)).
        InputScale = I.getOpcode() == G_FEXP ? 0x1.715476p0 : 0x1.a934f0p1;
        [[fallthrough]];
      case G_FEXP2:
        Op = SASS::MUFU_EX2;
        break;
      case G_FSQRT:
        Op = SASS::MUFU_SQRT;
        break;
      case G_FTANH:
        Op = SASS::MUFU_TANH;
        break;
      default:
        return false;
      }
    }
    Register X = I.getOperand(IntrinsicOp ? 2 : 1).getReg();
    if (InputScale != 1.0)
      X = scale(X, InputScale);
    Register R = evaluate(Op, X, FTZ);
    if (OutputScale != 1.0)
      R = scale(R, OutputScale);
    if (!IntrinsicOp && Op == SASS::MUFU_LG2)
      R = nearOne(X, R, I.getOpcode());
    I.getMF()->getRegInfo().replaceRegWith(I.getOperand(0).getReg(), R);
    I.eraseFromParent();
    return true;
  }
};

class ApproxPass final : public MachineFunctionPass {
public:
  static char ID;
  ApproxPass() : MachineFunctionPass(ID) {}
  StringRef getPassName() const override {
    return "Select sm_120 approximate special functions";
  }
  void getAnalysisUsage(AnalysisUsage &AU) const override {
    AU.setPreservesCFG();
    MachineFunctionPass::getAnalysisUsage(AU);
  }
  bool runOnMachineFunction(MachineFunction &MF) override {
    if (MF.getProperties().hasFailedISel())
      return false;
    bool Changed = false;
    bool FTZ = SASS::flushFP32(MF.getFunction());
    for (auto &BB : MF)
      for (auto &I : make_early_inc_range(BB))
        if (I.getOpcode() == G_INTRINSIC || I.getFlag(MachineInstr::FmAfn))
          Changed |= SpecialFunction(I).lower(I, FTZ);
    return Changed;
  }
};
char ApproxPass::ID;
} // namespace

MachineFunctionPass *SASS::createApproxPass() { return new ApproxPass(); }
