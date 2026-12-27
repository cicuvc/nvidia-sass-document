// A vector register class is a contiguous tuple of 32-bit words.
def PACK2 : SInst<(outs Pair:$d), (ins GPR:$a, GPR:$b)>;
def PACK4 : SInst<(outs Quad:$d), (ins GPR:$a, GPR:$b, GPR:$c, GPR:$e)>;
def WORD2 : SInst<(outs GPR:$d), (ins Pair:$a, i32imm:$word)>;
def WORD4 : SInst<(outs GPR:$d), (ins Quad:$a, i32imm:$word)>;

def MMA : SInst<(outs Quad:$d),
    (ins i32imm:$kind, Quad:$a, Pair:$b, Quad:$c)> {
  let isConvergent = 1;
}
def MMA_ZERO : SInst<(outs Quad:$d),
    (ins i32imm:$kind, Quad:$a, Pair:$b)> {
  let isConvergent = 1;
}

// Scalar half arithmetic uses the low result of the packed operation.
def HADD2 : Binary;
def HSUB2 : Binary;
def HMUL2 : Binary;
def HFMA2 : Ternary;
def HNEG2 : SInst<(outs GPR:$d), (ins GPR:$a)>;
def HABS2 : SInst<(outs GPR:$d), (ins GPR:$a)>;
def PRMT : SInst<(outs GPR:$d), (ins GPR:$a, GPR:$b, i32imm:$mask)>;
def H2F : SInst<(outs GPR:$d), (ins GPR:$a, i32imm:$half)>;
def F2H2 : Binary;
