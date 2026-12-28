// The min/max mode contains a max bit and a propagate-NaN bit. FRND
// modes use Round3 (nearest-even, floor, ceiling, truncation).
class FloatMinMax : SInst<(outs GPR:$d), (ins GPR:$a, GPR:$b, i32imm:$mode)>;
def FMNMX : FloatMinMax;
def HMNMX2 : FloatMinMax;
def HMNMX2_BF16 : FloatMinMax;
class RoundFloat<RegisterClass rc> : SInst<(outs rc:$d), (ins rc:$a, i32imm:$mode)>;
def FRND16 : RoundFloat<GPR>;
def FRND16X2 : RoundFloat<GPR>;
def FRND_BF16 : RoundFloat<GPR>;
def FRND_BF16X2 : RoundFloat<GPR>;
def FRND32 : RoundFloat<GPR>;
def FRND64 : RoundFloat<Pair>;
def COPYSIGN16 : Binary;
def COPYSIGN32 : Binary;
def COPYSIGN64 : DoubleBinary;

// Input and output are pairs but MUFU operates on high words.
def RCP64H : SInst<(outs Pair:$d), (ins Pair:$a)>;
def RSQ64H : SInst<(outs Pair:$d), (ins Pair:$a)>;
def BF16_DIV : Binary;
def BF16_SQRT : SInst<(outs GPR:$d), (ins GPR:$a)>;

class SpecialFn : SInst<(outs GPR:$d), (ins GPR:$a)>;
def MUFU_RCP : SpecialFn;
def MUFU_RSQ : SpecialFn;
def MUFU_SQRT : SpecialFn;
def MUFU_EX2 : SpecialFn;
def MUFU_LG2 : SpecialFn;
def MUFU_TANH : SpecialFn;
def FMUL_IEEE : Binary;
def FMUL_FTZ : Binary;

// Instruction-local rounding, independent of the function FP environment.
// Low bits are Round1 (RN, RM, RP, RZ), followed by FTZ and SAT.
multiclass ExplicitArithmetic<RegisterClass RC> {
  def ADD_MODE : SInst<(outs RC:$d), (ins i32imm:$mode, RC:$a, RC:$b)>;
  def MUL_MODE : SInst<(outs RC:$d), (ins i32imm:$mode, RC:$a, RC:$b)>;
  def FMA_MODE : SInst<(outs RC:$d), (ins i32imm:$mode, RC:$a, RC:$b, RC:$c)>;
}
defm F : ExplicitArithmetic<GPR>;
defm D : ExplicitArithmetic<Pair>;
