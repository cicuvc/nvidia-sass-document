// Exact fallback for scalar binary64 division and square root. Both loops
// produce a 53-bit significand and an exact integer residual. Their trip
// counts do not depend on the operand values or the lane.
#include "SASS.h"
#include "llvm/IR/IRBuilder.h"
#include "llvm/IR/InstIterator.h"
#include "llvm/IR/IntrinsicInst.h"
#include "llvm/IR/Verifier.h"

using namespace llvm;

namespace {
constexpr uint64_t Hidden = uint64_t(1) << 52;
constexpr uint64_t Inf = 0x7ff0000000000000ULL, NaN = 0x7ff8000000000000ULL;
constexpr uint64_t Sign = uint64_t(1) << 63;
constexpr unsigned Bias = 1023;

struct Parts {
  Value *Bits, *Sig, *Exp;
  Value *Magnitude;
};

class Binary64 {
  Instruction &I;
  BasicBlock *Head, *End, *Loop;
  IRBuilder<> B;
  Type *U64;
  ConstantInt *Zero, *One;

  Parts unpack(Value *Input) {
    Value *Bits = B.CreateFreeze(B.CreateBitCast(Input, U64));
    auto *Magnitude = B.CreateAnd(Bits, ~Sign);
    auto *Exp = B.CreateTrunc(B.CreateLShr(Magnitude, 52), B.getInt32Ty());
    auto *Fraction = B.CreateAnd(Magnitude, Hidden - 1);
    auto *IsSub = B.CreateICmpEQ(Exp, B.getInt32(0));
    // For a nonzero subnormal move the most significant bit to bit 52.
    // At zero the shift is 53, still defined.
    auto *CLZ =
        B.CreateBinaryIntrinsic(Intrinsic::ctlz, Fraction, B.getFalse());
    auto *Shift = B.CreateSub(CLZ, B.getInt64(11));
    auto *Sig = B.CreateSelect(IsSub, B.CreateShl(Fraction, Shift),
                               B.CreateOr(Fraction, Hidden));
    auto *SubExp =
        B.CreateSub(B.getInt32(1), B.CreateTrunc(Shift, B.getInt32Ty()));
    return {Bits, Sig, B.CreateSelect(IsSub, SubExp, Exp), Magnitude};
  }

  PHINode *carry(Value *First) {
    auto *P = B.CreatePHI(First->getType(), 2);
    P->addIncoming(First, Head);
    return P;
  }

  void finish(PHINode *Count) {
    auto *Next = B.CreateSub(Count, B.getInt32(1));
    Count->addIncoming(Next, Loop);
    B.CreateCondBr(B.CreateICmpNE(Next, B.getInt32(0)), Loop, End);
    B.SetInsertPoint(&I);
  }

  Value *pack(Value *E, Value *Sig, Value *Increment) {
    auto *Base =
        B.CreateShl(B.CreateZExt(B.CreateSub(E, B.getInt32(1)), U64), 52);
    // Including the hidden bit in the sum accounts for rounding into
    // the next exponent, including subnormal-to-normal and overflow.
    auto *Rounded = B.CreateAdd(Sig, B.CreateZExt(Increment, U64));
    return B.CreateAdd(Base, Rounded);
  }

  Value *divide(const Parts &A, const Parts &D) {
    auto *Small = B.CreateICmpULT(A.Sig, D.Sig);
    auto *Start = B.CreateShl(A.Sig, B.CreateZExt(Small, U64));
    auto *E =
        B.CreateSub(B.CreateAdd(B.CreateSub(A.Exp, D.Exp), B.getInt32(Bias)),
                    B.CreateZExt(Small, B.getInt32Ty()));

    B.SetInsertPoint(Loop);
    auto *Q = carry(Zero);
    auto *Trial = carry(Start);
    auto *Count = carry(B.getInt32(53));
    auto *Fits = B.CreateICmpUGE(Trial, D.Sig);
    auto *R = B.CreateSelect(Fits, B.CreateSub(Trial, D.Sig), Trial);
    auto *NextQ = B.CreateOr(B.CreateShl(Q, 1), B.CreateZExt(Fits, U64));
    auto *TwiceR = B.CreateShl(R, 1);
    Q->addIncoming(NextQ, Loop);
    Trial->addIncoming(TwiceR, Loop);
    finish(Count);

    // For subnormal outputs round just once, after shifting the
    // significand. Its discarded bits precede the sticky remainder.
    auto *Normal = B.CreateICmpSGT(E, B.getInt32(0));
    auto *Drop = B.CreateSub(B.getInt32(1), E);
    Drop = B.CreateSelect(B.CreateICmpUGT(Drop, B.getInt32(54)), B.getInt32(54),
                          Drop);
    auto *Shift =
        B.CreateZExt(B.CreateSelect(Normal, B.getInt32(0), Drop), U64);
    auto *Kept = B.CreateLShr(NextQ, Shift);
    auto *Odd = B.CreateTrunc(Kept, B.getInt1Ty());
    auto *Up = B.CreateOr(B.CreateICmpUGT(TwiceR, D.Sig),
                          B.CreateAnd(B.CreateICmpEQ(TwiceR, D.Sig), Odd));
    auto *Unit = B.CreateShl(One, Shift);
    auto *Half = B.CreateLShr(Unit, 1);
    auto *Rest = B.CreateAnd(NextQ, B.CreateSub(Unit, One));
    auto *Sticky = B.CreateOr(Odd, B.CreateICmpNE(TwiceR, Zero));
    auto *UpSub = B.CreateOr(B.CreateICmpUGT(Rest, Half),
                             B.CreateAnd(B.CreateICmpEQ(Rest, Half), Sticky));
    auto *Result = pack(B.CreateSelect(Normal, E, B.getInt32(1)), Kept,
                        B.CreateSelect(Normal, Up, UpSub));
    Result = B.CreateSelect(B.CreateICmpSGE(E, B.getInt32(2047)),
                            B.getInt64(Inf), Result);
    // Classify special cases after rounding. Keeping six classification
    // predicates live across the loop would exhaust the predicate file.
    End->splitBasicBlock(I.getIterator(), "fp64.special");
    B.SetInsertPoint(&I);
    auto *Az = B.CreateICmpEQ(A.Magnitude, Zero);
    auto *Dz = B.CreateICmpEQ(D.Magnitude, Zero);
    auto *Ai = B.CreateICmpEQ(A.Magnitude, B.getInt64(Inf));
    auto *Di = B.CreateICmpEQ(D.Magnitude, B.getInt64(Inf));
    Result = B.CreateSelect(B.CreateOr(Az, Di), Zero, Result);
    Result = B.CreateSelect(B.CreateOr(Ai, Dz), B.getInt64(Inf), Result);
    auto *SignBit = B.CreateAnd(B.CreateXor(A.Bits, D.Bits), Sign);
    auto *Invalid = B.CreateOr(B.CreateAnd(Az, Dz), B.CreateAnd(Ai, Di));
    auto *An = B.CreateICmpUGT(A.Magnitude, B.getInt64(Inf));
    auto *Dn = B.CreateICmpUGT(D.Magnitude, B.getInt64(Inf));
    Invalid = B.CreateOr(Invalid, B.CreateOr(An, Dn));
    return B.CreateSelect(Invalid, B.getInt64(NaN),
                          B.CreateOr(Result, SignBit));
  }

  Value *squareRoot(const Parts &A) {
    auto *Exp = B.CreateSub(A.Exp, B.getInt32(Bias));
    auto *E = B.CreateAdd(B.CreateAShr(Exp, 1), B.getInt32(Bias));
    // Left-align the 105- or 106-bit radicand and bring in two bits
    // per iteration. Its low 52 bits are all zero.
    auto *Odd = B.CreateTrunc(Exp, B.getInt1Ty());
    auto *Start =
        B.CreateShl(A.Sig, B.CreateSelect(Odd, B.getInt64(11), B.getInt64(10)));

    B.SetInsertPoint(Loop);
    auto *Stream = carry(Start);
    auto *Root = carry(Zero);
    auto *Remainder = carry(Zero);
    auto *Count = carry(B.getInt32(53));
    auto *Prefix =
        B.CreateOr(B.CreateShl(Remainder, 2), B.CreateLShr(Stream, 62));
    auto *Cost = B.CreateOr(B.CreateShl(Root, 2), One);
    auto *Fits = B.CreateICmpUGE(Prefix, Cost);
    auto *R = B.CreateSelect(Fits, B.CreateSub(Prefix, Cost), Prefix);
    auto *Q = B.CreateOr(B.CreateShl(Root, 1), B.CreateZExt(Fits, U64));
    Stream->addIncoming(B.CreateShl(Stream, 2), Loop);
    Root->addIncoming(Q, Loop);
    Remainder->addIncoming(R, Loop);
    finish(Count);

    // (Q + 1/2)^2 = Q^2 + Q + 1/4. An integer R cannot land on a tie.
    auto *Result = pack(E, Q, B.CreateICmpUGT(R, Q));
    auto *Invalid = B.CreateICmpUGT(A.Bits, B.getInt64(Inf));
    Result = B.CreateSelect(B.CreateICmpEQ(A.Magnitude, B.getInt64(Inf)),
                            B.getInt64(Inf), Result);
    Result = B.CreateSelect(Invalid, B.getInt64(NaN), Result);
    return B.CreateSelect(B.CreateICmpEQ(A.Magnitude, Zero), A.Bits, Result);
  }

public:
  explicit Binary64(Instruction &I)
      : I(I), Head(I.getParent()),
        End(Head->splitBasicBlock(I.getIterator(), "fp64.end")),
        Loop(BasicBlock::Create(I.getContext(), "fp64.step", I.getFunction(),
                                End)),
        B(Head->getTerminator()), U64(B.getInt64Ty()), Zero(B.getInt64(0)),
        One(B.getInt64(1)) {
    Head->getTerminator()->setSuccessor(0, Loop);
    B.SetCurrentDebugLocation(I.getDebugLoc());
  }

  void expand() {
    Parts X = unpack(I.getOperand(0));
    Value *Bits = I.getOpcode() == Instruction::FDiv
                      ? divide(X, unpack(I.getOperand(1)))
                      : squareRoot(X);
    auto *Result = B.CreateBitCast(Bits, B.getDoubleTy());
    Result->takeName(&I);
    I.replaceAllUsesWith(Result);
    I.eraseFromParent();
  }
};
} // namespace

void SASS::lowerDoubleMath(Function &F) {
  SmallVector<Instruction *> Work;
  for (auto &I : instructions(F)) {
    if (!I.getType()->isDoubleTy())
      continue;
    auto *Call = dyn_cast<IntrinsicInst>(&I);
    if (I.getOpcode() == Instruction::FDiv ||
        (Call && Call->getIntrinsicID() == Intrinsic::sqrt))
      Work.push_back(&I);
  }
  for (auto *I : Work)
    Binary64(*I).expand();
  if (!Work.empty() && verifyFunction(F, &errs()))
    fail("invalid fp64 division or square root expansion");
}
