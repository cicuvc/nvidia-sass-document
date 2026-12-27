// Selection of read-modify-write operations. Atomic loads and stores use
// ordinary memory opcodes with the original atomic MachineMemOperand.
#include "SASS.h"
#include "llvm/CodeGen/MachineRegisterInfo.h"
#include "llvm/IR/LLVMContext.h"

using namespace llvm;
using namespace TargetOpcode;

unsigned SASS::selectAtomic(MachineInstr &I, MachineRegisterInfo &MRI) {
  auto *Mem = *I.memoperands_begin();
  unsigned Op = I.getOpcode();
  bool Wide = MRI.getType(I.getOperand(0).getReg()) == LLT::scalar(64);
  if (!Mem->isAtomic() || Mem->getSize() != (Wide ? 8u : 4u) ||
      Mem->getAlign().value() < (Wide ? 8u : 4u))
    fail(I, "expected naturally aligned 32-bit or 64-bit atomic operation");
  bool Shared = Mem->getAddrSpace() == 3;
  bool Cas = Op == G_ATOMIC_CMPXCHG;
  if (Shared &&
      (Op == G_ATOMICRMW_FADD ||
       (Wide && !Cas && Op != G_ATOMICRMW_ADD && Op != G_ATOMICRMW_XCHG)))
    fail(I, "unsupported shared atomic operation or width");
  if (Wide && (Op == G_ATOMICRMW_UINC_WRAP || Op == G_ATOMICRMW_UDEC_WRAP))
    fail(I, "wrapping atomic increment and decrement require i32");
  constexpr unsigned Forms[][4] = {
      {ATOMG_32, ATOMG_64, ATOMG_CAS32, ATOMG_CAS64},
      {ATOMS_32, ATOMS_64, ATOMS_CAS32, ATOMS_CAS64},
      {ATOMS_A64_32, ATOMS_A64_64, ATOMS_A64_CAS32, ATOMS_A64_CAS64}};
  unsigned Row = !Shared ? 0
                 : MRI.getType(I.getOperand(1).getReg()).getSizeInBits() == 64
                     ? 2
                     : 1;
  I.addOperand(MachineOperand::CreateImm(Op));
  return Forms[Row][2 * Cas + Wide];
}

StringRef SASS::atomicScope(const MachineInstr &I, unsigned ID) {
  if (ID == SyncScope::System)
    return "SYS";
  if (ID == SyncScope::SingleThread)
    return "CTA";
  auto &Ctx = I.getMF()->getFunction().getContext();
  StringRef Scope = Ctx.getSyncScopeName(ID).value_or("");
  // Larger scopes are safe. No cross-CTA shared addressing is assumed.
  if (Scope == "cta" || Scope == "block")
    return "CTA";
  if (Scope == "gpu" || Scope == "device" || Scope == "cluster")
    return "GPU";
  if (Scope == "sys" || Scope == "system")
    return "SYS";
  fail(I, "unknown atomic synchronization scope: " + Scope);
}
