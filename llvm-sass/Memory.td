// Loads and stores carry a signed displacement in bytes, never a word index.
class MemLoad<RegisterClass RC, RegisterClass Addr = Pair>
    : SInst<(outs RC:$d), (ins Addr:$addr, i32imm:$offset)> {
  let mayLoad = 1;
}
class MemStore<RegisterClass RC, RegisterClass Addr = Pair>
    : SInst<(outs), (ins RC:$v, Addr:$addr, i32imm:$offset)> {
  let mayStore = 1;
}
// Bank 3 supports a 16-bit byte displacement, optionally indexed by
// the low word of a pointer. The MMO distinguishes byte and halfword loads.
class TableLoad<RegisterClass RC> : SInst<(outs RC:$d), (ins i32imm:$offset)> {
  let mayLoad = 1;
}
multiclass TableLoads<RegisterClass RC> {
  def _IMM : TableLoad<RC>;
  def _A32 : MemLoad<RC, GPR>;
  def _A64 : MemLoad<RC>;
}
defm LDC3 : TableLoads<GPR>;
defm LDC3_SIGNED : TableLoads<GPR>;
defm LDC3_64 : TableLoads<Pair>;

// The private frame has an implicit stack top. Its UR is allocated
// along with the global descriptor after the selected MIR is exported.
multiclass LocalLoads<RegisterClass RC> {
  def _IMM : TableLoad<RC>;
  def _REG : MemLoad<RC, GPR>;
}
multiclass LocalStores<RegisterClass RC> {
  def _IMM : SInst<(outs), (ins RC:$v, i32imm:$offset)> {
    let mayStore = 1;
  }
  def _REG : MemStore<RC, GPR>;
}
defm LOCAL_LOAD : LocalLoads<GPR>;
defm LOCAL_LOAD_SIGNED : LocalLoads<GPR>;
defm LOCAL_LOAD64 : LocalLoads<Pair>;
defm LOCAL_LOAD128 : LocalLoads<Quad>;
defm LOCAL_STORE : LocalStores<GPR>;
defm LOCAL_STORE64 : LocalStores<Pair>;
defm LOCAL_STORE128 : LocalStores<Quad>;

def LDG_SIGNED : MemLoad<GPR>;
def LDG : MemLoad<GPR>;
def LDG64 : MemLoad<Pair>;
def LDG128 : MemLoad<Quad>;
def STG : MemStore<GPR>;
def STG64 : MemStore<Pair>;
def STG128 : MemStore<Quad>;

// LLVM accepts both 32-bit and 64-bit addrspace(3). LDS and STS always
// address the shared window with the low 32 bits of the byte address.
def LDS_SIGNED : MemLoad<GPR, GPR>;
def LDS_SIGNED_A64 : MemLoad<GPR>;
def LDS : MemLoad<GPR, GPR>;
def LDS64 : MemLoad<Pair, GPR>;
def LDS128 : MemLoad<Quad, GPR>;
def STS : MemStore<GPR, GPR>;
def STS64 : MemStore<Pair, GPR>;
def STS128 : MemStore<Quad, GPR>;
def LDS_A64 : MemLoad<GPR>;
def LDS64_A64 : MemLoad<Pair>;
def LDS128_A64 : MemLoad<Quad>;
def STS_A64 : MemStore<GPR>;
def STS64_A64 : MemStore<Pair>;
def STS128_A64 : MemStore<Quad>;

def BAR_SYNC : SInst<(outs), (ins i32imm:$slot)> {
  let hasSideEffects = 1;
  let mayLoad = 1;
  let mayStore = 1;
  let isConvergent = 1;
}

// Model BAR.RED and its B2R.RESULT as one convergent operation. The
// per-warp result latch is overwritten by the next blocking barrier.
class BarrierReduction<RegisterClass RC> :
    SInst<(outs RC:$d), (ins i32imm:$slot, Pred:$p)> {
  let hasSideEffects = 1;
  let mayLoad = 1;
  let mayStore = 1;
  let isConvergent = 1;
}
def BAR_POPC : BarrierReduction<GPR>;
def BAR_AND  : BarrierReduction<Pred>;
def BAR_OR   : BarrierReduction<Pred>;

// Preserve the atomic operation and its MachineMemOperand until export.
// CAS has separate compare and replacement operands.
class Atomic<RegisterClass Val, RegisterClass Addr, bit cas>
    : SInst<(outs Val:$d),
            !if(cas, (ins Addr:$addr, Val:$cmp, Val:$new, i32imm:$kind),
                     (ins Addr:$addr, Val:$val, i32imm:$kind))> {
  let mayLoad = 1;
  let mayStore = 1;
  let hasSideEffects = 1;
}
multiclass AtomicSpace<RegisterClass addr> {
  def _32 : Atomic<GPR, addr, 0>;
  def _64 : Atomic<Pair, addr, 0>;
  def _CAS32 : Atomic<GPR, addr, 1>;
  def _CAS64 : Atomic<Pair, addr, 1>;
}
defm ATOMG : AtomicSpace<Pair>;
defm ATOMS : AtomicSpace<GPR>;
defm ATOMS_A64 : AtomicSpace<Pair>;

def MEMBAR : SInst<(outs), (ins i32imm:$order, i32imm:$scope)> {
  let hasSideEffects = 1;
  let mayLoad = 1;
  let mayStore = 1;
}

// The copy has a byte count and cache policy. The descriptor and barrier
// number are supplied by the physical lowering and scheduling passes.
// LDGSTS uses signed 20- and 12-bit shared and global displacements.
let hasSideEffects = 1, mayLoad = 1, mayStore = 1 in {
  def CP_ASYNC : SInst<(outs), (ins GPR:$dst, Pair:$src, i32imm:$bytes, i32imm:$bypass,
                                     i32imm:$shared_offset, i32imm:$global_offset)>;
  def CP_ASYNC_Z : SInst<(outs), (ins GPR:$dst, Pair:$src, Pred:$p, i32imm:$bytes, i32imm:$bypass,
                                     i32imm:$shared_offset, i32imm:$global_offset)>;
  def CP_COMMIT : SInst<(outs), (ins)>;
  def CP_WAIT : SInst<(outs), (ins i32imm:$pending)>;
}
class MatrixLoad<RegisterClass RC>
    : SInst<(outs RC:$d), (ins GPR:$addr, i32imm:$transpose, i32imm:$offset)> {
  let mayLoad = 1;
  let isConvergent = 1;
  let hasSideEffects = 1;
}
def MATRIX_LOAD1 : MatrixLoad<GPR>;
def MATRIX_LOAD2 : MatrixLoad<Pair>;
def MATRIX_LOAD4 : MatrixLoad<Quad>;
class MatrixStore<RegisterClass RC>
    : SInst<(outs), (ins GPR:$addr, RC:$data, i32imm:$transpose, i32imm:$offset)> {
  let mayStore = 1;
  let isConvergent = 1;
  let hasSideEffects = 1;
}
def MATRIX_STORE1 : MatrixStore<GPR>;
def MATRIX_STORE2 : MatrixStore<Pair>;
def MATRIX_STORE4 : MatrixStore<Quad>;
