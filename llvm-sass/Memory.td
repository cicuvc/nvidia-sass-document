// Loads and stores carry a signed displacement in bytes, never a word index.
class GlobalLoad<RegisterClass RC>
    : SInst<(outs RC:$d), (ins Pair:$addr, i32imm:$offset)> {
  let mayLoad = 1;
}
class GlobalStore<RegisterClass RC>
    : SInst<(outs), (ins RC:$v, Pair:$addr, i32imm:$offset)> {
  let mayStore = 1;
}
def LDG : GlobalLoad<GPR>;
def LDG64 : GlobalLoad<Pair>;
def LDG128 : GlobalLoad<Quad>;
def STG : GlobalStore<GPR>;
def STG64 : GlobalStore<Pair>;
def STG128 : GlobalStore<Quad>;
