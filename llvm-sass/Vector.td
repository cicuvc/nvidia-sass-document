// A vector register class is a contiguous tuple of 32-bit words.
def PACK2 : SInst<(outs Pair:$d), (ins GPR:$a, GPR:$b)>;
def PACK4 : SInst<(outs Quad:$d), (ins GPR:$a, GPR:$b, GPR:$c, GPR:$e)>;
def WORD2 : SInst<(outs GPR:$d), (ins Pair:$a, i32imm:$word)>;
def WORD4 : SInst<(outs GPR:$d), (ins Quad:$a, i32imm:$word)>;

def MMA : SInst<(outs Quad:$d),
    (ins i32imm:$kind, Quad:$a, Pair:$b, Quad:$c)> {
  let isConvergent = 1;
}
