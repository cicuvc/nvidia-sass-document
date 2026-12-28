// Normalize vectors of two or four words. Memory, PHI, tensor and inline
// operations retain tuples. Scalar operations enter the usual combine and
// selection passes, including the floating contraction checks.
#include "Address.h"
#include "SASS.h"
#include "llvm/CodeGen/GlobalISel/GenericMachineInstrs.h"
#include "llvm/CodeGen/GlobalISel/MachineIRBuilder.h"
#include "llvm/CodeGen/MachineFunctionPass.h"
#include "llvm/CodeGen/MachineRegisterInfo.h"
#include "llvm/IR/Constants.h"

using namespace llvm;
using namespace TargetOpcode;

// Recover a whole group if adjacent extracts have rebuilt it, as happens
// around the flattened NVVM matrix-intrinsic ABI.
Register SASS::originalTuple(ArrayRef<Register> Parts,
                             const MachineRegisterInfo &MRI) {
  Register V;
  unsigned Op = Parts.size() == 2 ? SASS::WORD2 : SASS::WORD4;
  for (unsigned Lane = 0; Lane < Parts.size(); ++Lane) {
    Register R = Parts[Lane];
    auto *D = MRI.getVRegDef(R);
    if (D->getOpcode() != Op || D->getOperand(2).getImm() != Lane ||
        SASS::hasBinding(R, MRI))
      return Register();
    Register Src = D->getOperand(1).getReg();
    if (V && V != Src)
      return Register();
    V = Src;
  }
  return V;
}

namespace {
unsigned words(LLT Ty) {
  if (Ty == LLT::fixed_vector(2, 32))
    return 2;
  if (Ty == LLT::fixed_vector(4, 32))
    return 4;
  return 0;
}

class TupleBuilder {
  MachineInstr &I;
  MachineIRBuilder B;
  MachineRegisterInfo &MRI;
  const LLT S32 = LLT::scalar(32);

  std::optional<unsigned> index(Register Idx, unsigned N) {
    auto *C = MRI.getVRegDef(Idx);
    if (C->getOpcode() != G_CONSTANT)
      return std::nullopt;
    if (C->getOperand(1).getCImm()->getValue().uge(N))
      SASS::fail(I, "expected a vector index in range");
    return unsigned(C->getOperand(1).getCImm()->getZExtValue());
  }

  Register word(Register V, unsigned Lane, Register Dst = Register()) {
    auto *Def = MRI.getVRegDef(V);
    unsigned N = words(MRI.getType(V));
    if (!N || Lane >= N)
      SASS::fail(I, "expected a vector of two or four 32-bit elements");
    if ((Def->getOpcode() == SASS::PACK2 || Def->getOpcode() == SASS::PACK4) &&
        !SASS::hasBinding(V, MRI)) {
      Register R = Def->getOperand(Lane + 1).getReg();
      if (Dst)
        B.buildCopy(Dst, R);
      return R;
    }
    if (!Dst)
      Dst = MRI.createGenericVirtualRegister(S32);
    B.buildInstr(N == 2 ? SASS::WORD2 : SASS::WORD4)
        .addDef(Dst)
        .addUse(V)
        .addImm(Lane);
    return Dst;
  }

  void pack(Register Dst, ArrayRef<Register> Parts) {
    if (Register V = SASS::originalTuple(Parts, MRI)) {
      B.buildCopy(Dst, V);
      return;
    }
    auto P =
        B.buildInstr(Parts.size() == 2 ? SASS::PACK2 : SASS::PACK4).addDef(Dst);
    for (Register R : Parts)
      P.addUse(R);
  }

  // A run-time index outside the vector yields poison in LLVM. Only
  // defined cases need a particular value, so a balanced select tree can
  // use the low one or two bits without a range check.
  void extract(Register Dst, Register Vec, Register Idx, unsigned N) {
    if (auto Lane = index(Idx, N)) {
      word(Vec, *Lane, Dst);
      return;
    }
    Register K = B.buildZExtOrTrunc(S32, Idx).getReg(0);
    auto Odd = B.buildTrunc(LLT::scalar(1), K);
    Register Lo = word(Vec, 0), Hi = word(Vec, 1);
    if (N == 2) {
      B.buildSelect(Dst, Odd, Hi, Lo);
      return;
    }
    auto Low = B.buildSelect(S32, Odd, Hi, Lo);
    Register Fourth = word(Vec, 3);
    auto High = B.buildSelect(S32, Odd, Fourth, word(Vec, 2));
    auto Upper = B.buildICmp(CmpInst::ICMP_UGE, LLT::scalar(1), K,
                             B.buildConstant(S32, 2));
    B.buildSelect(Dst, Upper, High, Low);
  }

  bool splitAccess() {
    Register Vec = I.getOperand(0).getReg();
    unsigned N = words(MRI.getType(Vec));
    auto *Mem = *I.memoperands_begin();
    unsigned Align = Mem->getAlign().value();
    // LDC has no 128-bit form. Split a quad into two natural pairs.
    if (Mem->getAddrSpace() == 4)
      Align = std::min(Align, 8u);
    if (!N || Align >= N * 4 || Align < 4 || Mem->isAtomic() ||
        Mem->isVolatile() || Mem->getSize() != 4 * N)
      return false;
    // Each piece is naturally aligned. Preserve the original memory
    // object and the byte offset so later alias checks see all pieces.
    bool Load = I.getOpcode() == G_LOAD;
    auto Base = I.getOperand(1).getReg();
    LLT Ptr = MRI.getType(Base);
    LLT Offset = LLT::scalar(Ptr.getSizeInBits());
    unsigned Lanes = Align / 4;
    LLT Piece = Lanes == 2 ? LLT::fixed_vector(2, 32) : S32;
    SmallVector<Register, 4> Data;
    for (unsigned K = 0; K < N; K += Lanes) {
      Register Addr = Base;
      if (K)
        Addr =
            B.buildPtrAdd(Ptr, Base, B.buildConstant(Offset, 4 * K)).getReg(0);
      auto *M = I.getMF()->getMachineMemOperand(Mem, 4 * K, Piece);
      if (Load) {
        Register X = B.buildLoad(Piece, Addr, *M).getReg(0);
        if (Lanes == 1)
          Data.push_back(X);
        else {
          Data.push_back(word(X, 0));
          Data.push_back(word(X, 1));
        }
      } else {
        Register X = word(Vec, K);
        if (Lanes == 2) {
          Register V = MRI.createGenericVirtualRegister(Piece);
          pack(V, {X, word(Vec, K + 1)});
          X = V;
        }
        B.buildStore(X, Addr, *M);
      }
    }
    if (Load)
      pack(Vec, Data);
    return true;
  }

  bool reduce(Register Dst) {
    unsigned Binary;
    if (auto *Reduce = dyn_cast<GVecReduce>(&I))
      Binary = Reduce->getScalarOpcForReduction();
    else if (I.getOpcode() == G_VECREDUCE_SEQ_FADD)
      Binary = G_FADD;
    else if (I.getOpcode() == G_VECREDUCE_SEQ_FMUL)
      Binary = G_FMUL;
    else
      return false;
    // The sequential opcodes carry a scalar initializer. Reassociated
    // reductions have their initializer applied separately by IRTranslator.
    bool Sequential = I.getNumExplicitOperands() == 3;
    Register Vec = I.getOperand(Sequential ? 2 : 1).getReg();
    unsigned N = words(MRI.getType(Vec));
    if (!N)
      return false;
    auto combine = [&](Register A, Register C, bool Last) {
      Register Out = Last ? Dst : MRI.createGenericVirtualRegister(S32);
      B.buildInstr(Binary, {Out}, {A, C}, I.getFlags());
      return Out;
    };
    if (Sequential) {
      Register Acc = I.getOperand(1).getReg();
      for (unsigned K = 0; K < N; ++K)
        Acc = combine(Acc, word(Vec, K), K + 1 == N);
    } else {
      SmallVector<Register, 4> Parts;
      for (unsigned K = 0; K < N; ++K)
        Parts.push_back(word(Vec, K));
      Register First = combine(Parts[0], Parts[1], N == 2);
      if (N == 4)
        combine(First, combine(Parts[2], Parts[3], false), true);
    }
    return true;
  }

  bool lower() {
    if (I.getOpcode() == G_LOAD || I.getOpcode() == G_STORE)
      return splitAccess();
    if (I.getNumExplicitDefs() != 1 || !isPreISelGenericOpcode(I.getOpcode()))
      return false;
    auto reg = [&](unsigned N) { return I.getOperand(N).getReg(); };
    Register Dst = reg(0);
    unsigned Op = I.getOpcode();
    if (Op == G_EXTRACT_VECTOR_ELT) {
      unsigned N = words(MRI.getType(reg(1)));
      if (!N)
        return false;
      extract(Dst, reg(1), reg(2), N);
      return true;
    }
    unsigned N = words(MRI.getType(Dst));
    if (!N)
      return MRI.getType(Dst) == S32 && reduce(Dst);

    SmallVector<Register, 4> Parts;
    switch (Op) {
    case G_BUILD_VECTOR:
      for (unsigned Lane = 0; Lane < N; ++Lane)
        Parts.push_back(reg(Lane + 1));
      break;
    case G_SPLAT_VECTOR:
      Parts.assign(N, reg(1));
      break;
    case G_IMPLICIT_DEF:
      // Choose a concrete zero for every unspecified word.
      Parts.assign(N, B.buildConstant(S32, 0).getReg(0));
      break;
    case G_INSERT_VECTOR_ELT: {
      auto Lane = index(reg(3), N);
      if (Lane) {
        for (unsigned K = 0; K < N; ++K)
          Parts.push_back(K == *Lane ? reg(2) : word(reg(1), K));
      } else {
        Register Idx = B.buildZExtOrTrunc(S32, reg(3)).getReg(0);
        for (unsigned K = 0; K < N; ++K) {
          auto Active = B.buildICmp(CmpInst::ICMP_EQ, LLT::scalar(1), Idx,
                                    B.buildConstant(S32, K));
          Parts.push_back(
              B.buildSelect(S32, Active, reg(2), word(reg(1), K)).getReg(0));
        }
      }
      break;
    }
    case G_SHUFFLE_VECTOR: {
      auto Len = words(MRI.getType(reg(1)));
      if (!Len)
        return false;
      for (int Elt : I.getOperand(3).getShuffleMask())
        Parts.push_back(Elt < 0 ? B.buildConstant(S32, 0).getReg(0)
                                : word(reg(1 + Elt / Len), Elt % Len));
      break;
    }
    case G_ADD:
    case G_SUB:
    case G_MUL:
    case G_AND:
    case G_OR:
    case G_XOR:
    case G_SMIN:
    case G_SMAX:
    case G_UMIN:
    case G_UMAX:
    case G_ABS:
    case G_CTPOP:
    case G_CTLZ:
    case G_CTTZ:
    case G_CTLZ_ZERO_UNDEF:
    case G_CTTZ_ZERO_UNDEF:
    case G_BITREVERSE:
    case G_BSWAP:
    case G_ROTL:
    case G_ROTR:
    case G_FSHL:
    case G_FSHR:
    case G_SHL:
    case G_LSHR:
    case G_ASHR:
    case G_SITOFP:
    case G_UITOFP:
    case G_FPTOSI:
    case G_FPTOUI:
    case G_FMINNUM:
    case G_FMAXNUM:
    case G_FMINIMUM:
    case G_FMAXIMUM:
    case G_FMINIMUMNUM:
    case G_FMAXIMUMNUM:
    case G_FFLOOR:
    case G_FCEIL:
    case G_FRINT:
    case G_FNEARBYINT:
    case G_INTRINSIC_ROUNDEVEN:
    case G_INTRINSIC_TRUNC:
    case G_INTRINSIC_ROUND:
    case G_FCOPYSIGN:
    case G_FADD:
    case G_FSUB:
    case G_FDIV:
    case G_FLOG:
    case G_FLOG2:
    case G_FLOG10:
    case G_FEXP:
    case G_FEXP2:
    case G_FEXP10:
    case G_FTANH:
    case G_FSQRT:
    case G_FMUL:
    case G_FMA:
    case G_FNEG:
    case G_FABS:
    case G_SELECT:
      for (unsigned K = 0; K < N; ++K) {
        SmallVector<SrcOp, 3> Args;
        for (unsigned J = 1; J < I.getNumExplicitOperands(); ++J) {
          if (Op == G_SELECT && J == 1) {
            if (MRI.getType(reg(J)) != LLT::scalar(1))
              return false;
            Args.emplace_back(reg(J));
          } else {
            Args.emplace_back(word(reg(J), K));
          }
        }
        Parts.push_back(B.buildInstr(Op, {S32}, Args, I.getFlags()).getReg(0));
      }
      break;
    default:
      return false;
    }
    pack(Dst, Parts);
    return true;
  }

public:
  TupleBuilder(MachineInstr &I) : I(I), B(I), MRI(I.getMF()->getRegInfo()) {}
  bool run() {
    if (!lower())
      return false;
    I.eraseFromParent();
    return true;
  }
};

class VectorLowering final : public MachineFunctionPass {
public:
  static char ID;
  VectorLowering() : MachineFunctionPass(ID) {}
  StringRef getPassName() const override {
    return "Form sm_120 register tuples";
  }
  void getAnalysisUsage(AnalysisUsage &AU) const override {
    AU.setPreservesCFG();
    MachineFunctionPass::getAnalysisUsage(AU);
  }
  bool runOnMachineFunction(MachineFunction &MF) override {
    if (MF.getProperties().hasFailedISel())
      return false;
    bool Changed = false;
    for (auto &B : MF)
      for (auto &I : make_early_inc_range(B))
        Changed |= TupleBuilder(I).run();
    // Bypassing a pack leaves synthetic users of the scalar products.
    // Erase the dead tuples now so contraction sees the actual use count.
    if (Changed)
      for (auto &B : MF)
        for (auto &I : make_early_inc_range(B))
          if ((I.getOpcode() == SASS::PACK2 || I.getOpcode() == SASS::PACK4) &&
              MF.getRegInfo().use_empty(I.getOperand(0).getReg()))
            I.eraseFromParent();
    return Changed;
  }
};
char VectorLowering::ID;
} // namespace

MachineFunctionPass *SASS::createVectorPass() { return new VectorLowering(); }
