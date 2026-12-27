// Round binary64 division and square root on a normalized significand.
// The high-word MUFU result is a seed only. All comparisons that decide
// the last bit use fresh residuals computed by a single DFMA.
#include "Refine.h"
#include "SASS.h"
#include "llvm/CodeGen/GlobalISel/MachineIRBuilder.h"

using namespace llvm;

namespace {
class Binary64 {
  MachineIRBuilder &B;
  const LLT D = LLT::scalar(64), W = LLT::scalar(32), P = LLT::scalar(1);
  static constexpr int Bias = 1023;

  Register word(Register R, unsigned N) {
    return B.buildInstr(SASS::WORD2, {W}, {R}).addImm(N).getReg(0);
  }
  Register pair(Register Lo, Register Hi) {
    return B.buildInstr(SASS::PACK2, {D}, {Lo, Hi}).getReg(0);
  }
  Register c(int64_t V) { return B.buildConstant(W, V).getReg(0); }
  Register fp(double V) { return B.buildFConstant(D, V).getReg(0); }
  Register inf() { return B.buildConstant(D, 0x7ff0000000000000LL).getReg(0); }
  Register nan() { return B.buildConstant(D, 0x7ff8000000000000LL).getReg(0); }

  Register scale(Register BiasedExp) {
    return pair(c(0), B.buildShl(W, BiasedExp, c(20)).getReg(0));
  }

  struct Parts {
    Register Mantissa;
    Register Exp;
  };

  Register normalizeInput(Register Input, Register &Tiny) {
    // Scale subnormals by an exact power of two. Zero and non-finite
    // inputs are classified independently after rounding.
    auto Top = word(Input, 1);
    // Doubling the bit pattern drops the sign and shifts the exponent
    // to the top eleven bits, independent of the fraction.
    auto Hi = B.buildAdd(W, Top, Top);
    Tiny = B.buildICmp(CmpInst::ICMP_ULT, P, Hi, c(0x00200000)).getReg(0);
    return B.buildSelect(D, Tiny, B.buildFMul(D, Input, fp(0x1p54)), Input)
        .getReg(0);
  }

  Parts normalize(Register Input) {
    Register Tiny;
    Register Scaled = normalizeInput(Input, Tiny);
    auto Top = word(Scaled, 1);
    auto Frac = B.buildAnd(W, Top, c(0xfffff));
    auto Norm = B.buildOr(W, Frac, c(Bias << 20));
    auto E = B.buildLShr(W, B.buildAdd(W, Top, Top), c(21));
    auto Exp = B.buildSub(W, E, B.buildSelect(W, Tiny, c(54), c(0)));
    return {pair(word(Scaled, 0), Norm.getReg(0)), Exp.getReg(0)};
  }

  Register quotient(Register X, Register Y) {
    // 1 <= Y < 2, Y <= X < 2*Y. The seed has |1-Y*R| < 2^-18 on
    // sm_120. Each correction squares the preceding error, so Q is
    // within 0.501 ulp of X/Y even in the worst seed interval.
    auto R = B.buildInstr(SASS::RCP64H, {D}, {Y});
    auto MinusY = B.buildFNeg(D, Y);
    auto Error = B.buildFMA(D, MinusY, R, fp(1));
    auto Inv = B.buildFMA(D, Error, R, R);
    auto Q0 = B.buildFMul(D, X, Inv);
    auto Residual = B.buildFMA(D, MinusY, Q0, X);
    return B.buildFMA(D, Residual, Inv, Q0).getReg(0);
  }

  // The normalized operands keep both the residual and its positive
  // threshold finite. Positive FP64 bit patterns have signed integer
  // order. For a negative residual, larger unsigned bits mean a larger
  // magnitude. Use the integer pipes to select the signed correction.
  Register correct(Register Q, Register R, Register Limit, Register StepHi,
                   bool Root) {
    auto Up = B.buildICmp(CmpInst::ICMP_SGT, P, R, Limit);
    auto Down = B.buildICmp(Root ? CmpInst::ICMP_UGE : CmpInst::ICMP_UGT, P, R,
                            B.buildFNeg(D, Limit));
    if (Root) {
      // The two possible roots are adjacent positive binary64 values.
      // A downward step from 2.0 is also one encoding unit.
      auto Delta =
          B.buildSelect(W, Up, c(1), B.buildSelect(W, Down, c(-1), c(0)));
      return B.buildAdd(D, Q, B.buildSExt(D, Delta)).getReg(0);
    }
    auto Minus = B.buildOr(W, StepHi, c(0x80000000));
    auto Shift =
        B.buildSelect(W, Down, Minus, B.buildSelect(W, Up, StepHi, c(0)));
    return B.buildFAdd(D, Q, pair(c(0), Shift.getReg(0))).getReg(0);
  }

  Register roundQuotient(Register X, Register Y, Register Exp) {
    auto Q = quotient(X, Y);
    // For a subnormal output use a grid of spacing 2^(Drop-52) in
    // normalized units. Adding and subtracting 2^Drop rounds the
    // candidate onto that grid. At Drop >= 54 every result rounds to 0.
    auto Missing = B.buildSub(W, c(1), Exp);
    auto Drop = B.buildSMin(W, B.buildSMax(W, Missing, c(0)), c(54));
    auto Sub = B.buildICmp(CmpInst::ICMP_SGT, P, Drop, c(0));
    auto Power = B.buildAdd(W, Drop, c(Bias));
    auto Offset = B.buildSelect(D, Sub, scale(Power.getReg(0)), fp(0));
    auto Z = B.buildFSub(D, B.buildFAdd(D, Q, Offset), Offset);
    auto StepHi = B.buildShl(W, B.buildSub(W, Power, c(52)), c(20));
    // A normal quotient cannot be an exact midpoint. On a coarser grid
    // a true midpoint is exactly representable before the offset addition
    // and the tie has already gone to even. Only step on a strict inequality.
    auto Rem = B.buildFMA(D, B.buildFNeg(D, Y), Z, X);
    auto Threshold =
        B.buildAdd(W, word(Y, 1), B.buildSub(W, StepHi, c((Bias + 1) << 20)));
    auto Limit = pair(word(Y, 0), Threshold.getReg(0));
    auto Rounded =
        correct(Z.getReg(0), Rem.getReg(0), Limit, StepHi.getReg(0), false);

    // The rounded normalized grid point is either zero or in [1,2].
    // Subtract Drop from its exponent, clamping the zero encoding.
    // Only the final DMUL can produce subnormal output or overflow.
    auto Hi = word(Rounded, 1);
    auto Shift = B.buildShl(W, Drop, c(20));
    auto Top = B.buildSMax(W, B.buildSub(W, Hi, Shift), c(0));
    auto Coarse = pair(word(Rounded, 0), Top.getReg(0));
    auto E = B.buildSMin(W, B.buildSMax(W, Exp, c(1)), c(2047));
    return B.buildFMul(D, Coarse, scale(E.getReg(0))).getReg(0);
  }

  Register root(Register X) {
    // 1 <= X < 4. Refine both sqrt(X) and half its reciprocal.
    auto R = B.buildInstr(SASS::RSQ64H, {D}, {X});
    auto Half = fp(0.5);
    auto Q0 = B.buildFMul(D, X, R);
    auto H0 = B.buildFMul(D, Half, R);
    auto Error = B.buildFMA(D, B.buildFNeg(D, Q0), H0, Half);
    auto H1 = B.buildFMA(D, Error, H0, H0);
    auto R0 = B.buildFMA(D, B.buildFNeg(D, Q0), Q0, X);
    auto Q1 = B.buildFMA(D, R0, H0, Q0);
    auto R1 = B.buildFMA(D, B.buildFNeg(D, Q1), Q1, X);
    auto Q = B.buildFMA(D, R1, H1, Q1);
    // For h=2^-52, X-Q^2 is a multiple of h^2 near the midpoint.
    // Comparing with +/-Q*h thus handles the extra h^2/4 exactly.
    auto Rem = B.buildFMA(D, B.buildFNeg(D, Q), Q, X);
    auto Top = B.buildSub(W, word(Q.getReg(0), 1), c(52 << 20));
    auto Limit = pair(word(Q.getReg(0), 0), Top.getReg(0));
    return correct(Q.getReg(0), Rem.getReg(0), Limit, c((Bias - 52) << 20),
                   true);
  }

public:
  explicit Binary64(MachineIRBuilder &B) : B(B) {}

  void divide(Register Dest, Register A, Register C) {
    auto N = normalize(A), M = normalize(C);
    // Both significands are positive. Incrementing just the exponent
    // word makes the normalized dividend at least as large as the divisor.
    auto Small = B.buildICmp(CmpInst::ICMP_ULT, P, N.Mantissa, M.Mantissa);
    auto Adjust = B.buildSelect(W, Small, c(1 << 20), c(0));
    auto X = pair(word(N.Mantissa, 0),
                  B.buildAdd(W, word(N.Mantissa, 1), Adjust).getReg(0));
    auto E = B.buildAdd(W, B.buildSub(W, N.Exp, M.Exp),
                        B.buildSelect(W, Small, c(Bias - 1), c(Bias)));
    auto Q = roundQuotient(X, M.Mantissa, E.getReg(0));

    auto AAbs = B.buildFAbs(D, A);
    auto CAbs = B.buildFAbs(D, C);
    auto Az = B.buildICmp(CmpInst::ICMP_EQ, P, AAbs, fp(0));
    auto Cz = B.buildICmp(CmpInst::ICMP_EQ, P, CAbs, fp(0));
    auto Ai = B.buildICmp(CmpInst::ICMP_EQ, P, AAbs, inf());
    auto Ci = B.buildICmp(CmpInst::ICMP_EQ, P, CAbs, inf());
    auto Zero = B.buildOr(P, Az, Ci);
    auto Infinite = B.buildOr(P, Ai, Cz);
    auto Magnitude = B.buildSelect(D, Zero, fp(0), Q);
    auto Special = B.buildSelect(D, Infinite, inf(), Magnitude);
    auto Signed = B.buildInstr(TargetOpcode::G_FCOPYSIGN, {D},
                               {Special, B.buildXor(D, A, C)});
    // Both conditions hold precisely for 0/0 and infinity/infinity.
    auto Invalid = B.buildAnd(P, Zero, Infinite);
    auto Uno =
        B.buildICmp(CmpInst::ICMP_UGT, P, B.buildUMax(D, AAbs, CAbs), inf());
    B.buildSelect(Dest, B.buildOr(P, Invalid, Uno), nan(), Signed);
  }

  void squareRoot(Register Dest, Register A) {
    Register Tiny;
    auto Scaled = normalizeInput(A, Tiny);
    // Remove an even exponent directly in the high word. The argument
    // stays in [1,4), so the seed depends on exactly 2^21 high words.
    auto Top = word(Scaled, 1);
    auto E = B.buildAnd(W, B.buildSub(W, Top, c(Bias << 20)), c(0xffe00000));
    auto X = pair(word(Scaled, 0), B.buildSub(W, Top, E).getReg(0));
    auto Q = root(X);
    // Every positive finite square root is normal. Apply the exact
    // scale by editing its exponent, including 2^-27 for tiny inputs.
    auto Shift = B.buildSub(W, B.buildAShr(W, E, c(1)),
                            B.buildSelect(W, Tiny, c(27 << 20), c(0)));
    auto Result = pair(word(Q, 0), B.buildAdd(W, word(Q, 1), Shift).getReg(0));
    auto Special =
        B.buildSelect(D, B.buildICmp(CmpInst::ICMP_EQ, P, A, inf()), A, Result);
    auto Invalid = B.buildICmp(CmpInst::ICMP_UGT, P, A, inf());
    auto Positive = B.buildSelect(D, Invalid, nan(), Special);
    auto Zero = B.buildICmp(CmpInst::ICMP_EQ, P, B.buildAdd(D, A, A), fp(0));
    B.buildSelect(Dest, Zero, A, Positive);
  }
};
} // namespace

void SASS::buildDoubleMath(MachineIRBuilder &B, MachineInstr &I) {
  Binary64 Math(B);
  auto [Dst, X] = I.getFirst2Regs();
  if (I.getOpcode() == TargetOpcode::G_FDIV)
    Math.divide(Dst, X, I.getOperand(2).getReg());
  else
    Math.squareRoot(Dst, X);
}
