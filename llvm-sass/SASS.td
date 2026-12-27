// sm_120 selected instructions. The v2 assembler remains the only encoder.
include "llvm/Target/Target.td"

let Namespace = "SASS" in {
  def lo32 : SubRegIndex<32, 0>;
  def hi32 : SubRegIndex<32, 32>;
  def lo64 : SubRegIndex<64, 0>;
  def hi64 : SubRegIndex<64, 64>;
  foreach i = 0-253 in {
    def R#i : Register<"R"#i> { let HWEncoding = i; }
  }
  foreach i = 0-6 in {
    def P#i : Register<"P"#i> { let HWEncoding = i; }
  }
  let CoveredBySubRegs = 1 in {
    foreach i = 0-126 in {
      def D#i : RegisterWithSubRegs<"D"#i,
          [!cast<Register>("R"#!mul(i,2)), !cast<Register>("R"#!add(!mul(i,2),1))]> {
        let SubRegIndices = [lo32, hi32];
        let HWEncoding = !mul(i,2);
      }
    }
    foreach i = 0-62 in {
      def Q#i : RegisterWithSubRegs<"Q"#i,
          [!cast<Register>("D"#!mul(i,2)), !cast<Register>("D"#!add(!mul(i,2),1))]> {
        let SubRegIndices = [lo64, hi64];
        let HWEncoding = !mul(i,4);
      }
    }
  }
}

def GPR : RegisterClass<"SASS", [i32, f32], 32, (sequence "R%u", 0, 253)>;
def Pair : RegisterClass<"SASS", [i64, f64, v2i32, v2f32], 64, (sequence "D%u", 0, 126)>;
def Quad : RegisterClass<"SASS", [i128, v4i32, v4f32], 128, (sequence "Q%u", 0, 62)>;
def Pred : RegisterClass<"SASS", [i1], 8, (sequence "P%u", 0, 6)>;
def GPRBank : RegisterBank<"General", [GPR, Pair, Quad]>;
def PredBank : RegisterBank<"Predicate", [Pred]>;
defm : RemapAllTargetPseudoPointerOperands<Pair>;

class SInst<dag outs, dag ins> : Instruction {
  let Namespace = "SASS";
  let OutOperandList = outs;
  let InOperandList = ins;
  let isPseudo = 1;
  let mayLoad = 0;
  let mayStore = 0;
  let hasSideEffects = 0;
}

def LDC : SInst<(outs GPR:$d), (ins i32imm:$arg)>;
def LDC64 : SInst<(outs Pair:$d), (ins i32imm:$arg)>;
def MOV32I : SInst<(outs GPR:$d), (ins i32imm:$val)>;
def MOV64I : SInst<(outs Pair:$d), (ins i64imm:$val)>;
def S2R : SInst<(outs GPR:$d), (ins i32imm:$sr)>;
class Binary : SInst<(outs GPR:$d), (ins GPR:$a, GPR:$b)>;
class Ternary : SInst<(outs GPR:$d), (ins GPR:$a, GPR:$b, GPR:$c)>;
def IADD : Binary;
def ISUB : Binary;
def IMUL : Binary;
def IMAD : Ternary;
def FADD : Binary;
def FSUB : Binary;
def FMUL : Binary;
def FFMA : Ternary;
def FNEG : SInst<(outs GPR:$d), (ins GPR:$a)>;
def FABS : SInst<(outs GPR:$d), (ins GPR:$a)>;
class DoubleBinary : SInst<(outs Pair:$d), (ins Pair:$a, Pair:$b)>;
def DADD : DoubleBinary;
def DSUB : DoubleBinary;
def DMUL : DoubleBinary;
def DFMA : SInst<(outs Pair:$d), (ins Pair:$a, Pair:$b, Pair:$c)>;
def DNEG : SInst<(outs Pair:$d), (ins Pair:$a)>;
def DABS : SInst<(outs Pair:$d), (ins Pair:$a)>;
def DSETP : SInst<(outs Pred:$d), (ins i32imm:$cond, Pair:$a, Pair:$b)>;
def SEL64 : SInst<(outs Pair:$d), (ins Pred:$p, Pair:$a, Pair:$b)>;
def LOP3 : SInst<(outs GPR:$d), (ins GPR:$a, GPR:$b, i32imm:$lut)>;
def SHL : Binary;
def SHR : Binary;
def ASR : Binary;
def ISETP : SInst<(outs Pred:$d), (ins i32imm:$cond, GPR:$a, GPR:$b)>;
def FSETP : SInst<(outs Pred:$d), (ins i32imm:$cond, GPR:$a, GPR:$b)>;
def SEL : SInst<(outs GPR:$d), (ins Pred:$p, GPR:$a, GPR:$b)>;

def IMAD_WIDE : SInst<(outs Pair:$d), (ins GPR:$idx, i32imm:$scale, Pair:$base, i32imm:$sign)>;
def ZEXT : SInst<(outs Pair:$d), (ins GPR:$a)>;
def SEXT : SInst<(outs Pair:$d), (ins GPR:$a)>;
def TRUNC : SInst<(outs GPR:$d), (ins Pair:$a)>;
def IADD64 : SInst<(outs Pair:$d), (ins Pair:$a, Pair:$b)>;
def IMUL64 : SInst<(outs Pair:$d), (ins Pair:$a, Pair:$b)>;

let mayLoad = 1 in {
  def LDG : SInst<(outs GPR:$d), (ins Pair:$addr)>;
  def LDG64 : SInst<(outs Pair:$d), (ins Pair:$addr)>;
  def LDG128 : SInst<(outs Quad:$d), (ins Pair:$addr)>;
}
let mayStore = 1 in {
  def STG : SInst<(outs), (ins GPR:$v, Pair:$addr)>;
  def STG64 : SInst<(outs), (ins Pair:$v, Pair:$addr)>;
  def STG128 : SInst<(outs), (ins Quad:$v, Pair:$addr)>;
}
def target : Operand<OtherVT> { let OperandType = "OPERAND_PCREL"; }
let isTerminator = 1 in {
  let isBranch = 1 in {
    def BRA_P : SInst<(outs), (ins Pred:$p, target:$dest)>;
    def BRA : SInst<(outs), (ins target:$dest)> { let isBarrier = 1; }
  }
  def EXIT : SInst<(outs), (ins)> { let isReturn = 1; let isBarrier = 1; }
}

def : Processor<"sm_120", NoItineraries, []>;
def SASSInstrInfo : InstrInfo;
def SASS : Target { let InstructionSet = SASSInstrInfo; }
