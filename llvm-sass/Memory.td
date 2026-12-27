// Loads and stores carry a signed displacement in bytes, never a word index.
class MemLoad<RegisterClass RC, RegisterClass Addr = Pair>
    : SInst<(outs RC:$d), (ins Addr:$addr, i32imm:$offset)> {
  let mayLoad = 1;
}
class MemStore<RegisterClass RC, RegisterClass Addr = Pair>
    : SInst<(outs), (ins RC:$v, Addr:$addr, i32imm:$offset)> {
  let mayStore = 1;
}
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
