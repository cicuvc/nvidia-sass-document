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
  foreach i = 0-79 in {
    def UR#i : Register<"UR"#i> { let HWEncoding = i; }
  }
  foreach i = 0-6 in {
    def P#i : Register<"P"#i> { let HWEncoding = i; }
  }
  let CoveredBySubRegs = 1 in {
    foreach i = 0-39 in {
      def UD#i : RegisterWithSubRegs<"UD"#i,
          [!cast<Register>("UR"#!mul(i,2)), !cast<Register>("UR"#!add(!mul(i,2),1))]> {
        let SubRegIndices = [lo32, hi32];
        let HWEncoding = !mul(i,2);
      }
    }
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

def GPR : RegisterClass<"SASS", [i32, f32, i8, i16, f16, bf16, v2f16, v2bf16, v2i16], 32, (sequence "R%u", 0, 253)> { let Size = 32; }
def Pair : RegisterClass<"SASS", [i64, f64, v2i32, v2f32], 64, (sequence "D%u", 0, 126)>;
def Quad : RegisterClass<"SASS", [i128, v4i32, v4f32], 128, (sequence "Q%u", 0, 62)>;
def UGPR : RegisterClass<"SASS", [i32, f32], 32, (sequence "UR%u", 0, 79)>;
def UPair : RegisterClass<"SASS", [i64, f64, v2i32, v2f32], 64, (sequence "UD%u", 0, 39)>;
def URBank : RegisterBank<"Uniform", [UGPR, UPair]>;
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

def LDC8 : SInst<(outs GPR:$d), (ins i32imm:$arg)>;
def LDC16 : SInst<(outs GPR:$d), (ins i32imm:$arg)>;
def LDC : SInst<(outs GPR:$d), (ins i32imm:$arg)>;
def LDC64 : SInst<(outs Pair:$d), (ins i32imm:$arg)>;
def MOV32I : SInst<(outs GPR:$d), (ins i32imm:$val)>;
def MOV64I : SInst<(outs Pair:$d), (ins i64imm:$val)>;
def S2R : SInst<(outs GPR:$d), (ins i32imm:$sr)>;
// Time and execution location can change between consecutive observations.
let hasSideEffects = 1 in {
  def OBSERVE32 : SInst<(outs GPR:$d), (ins i32imm:$sr)>;
  def OBSERVE64 : SInst<(outs Pair:$d), (ins i32imm:$sr)>;
}
class Binary : SInst<(outs GPR:$d), (ins GPR:$a, GPR:$b)>;
class Ternary : SInst<(outs GPR:$d), (ins GPR:$a, GPR:$b, GPR:$c)>;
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
def FSETP : SInst<(outs Pred:$d), (ins i32imm:$cond, GPR:$a, GPR:$b)>;

include "Convert.td"
include "Float.td"
include "Integer.td"
include "Memory.td"
include "Warp.td"
include "Vector.td"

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
