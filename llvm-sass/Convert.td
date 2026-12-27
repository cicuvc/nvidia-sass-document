// Widths describe the mathematical types. A subword still occupies one GPR.
// W and D correspond to one and two-register operands (destination first).
class Convert<RegisterClass dst, RegisterClass src>
  : SInst<(outs dst:$d), (ins src:$v, i32imm:$dstBits, i32imm:$srcBits,
                           i32imm:$signed)>;
multiclass Conversions {
  def _WW : Convert<GPR, GPR>;
  def _WD : Convert<GPR, Pair>;
  def _DW : Convert<Pair, GPR>;
  def _DD : Convert<Pair, Pair>;
}

defm I2F : Conversions;
defm F2I : Conversions;
defm F2F : Conversions;

def BF2F_WW : Convert<GPR, GPR>;
def BF2F_DW : Convert<Pair, GPR>;
def F2BF_WW : Convert<GPR, GPR>;
def F2BF_WD : Convert<GPR, Pair>;
def BF2I_WW : Convert<GPR, GPR>;
def BF2I_DW : Convert<Pair, GPR>;
def I2BF_WW : Convert<GPR, GPR>;
def I2BF_WD : Convert<GPR, Pair>;
def BF2F_PAIR : SInst<(outs Pair:$d), (ins GPR:$v)>;
def F2BF_PAIR : SInst<(outs GPR:$d), (ins Pair:$v)>;
def F2BF_TWO : Binary;
def HADD2_BF16 : Binary;
def HSUB2_BF16 : Binary;
def HMUL2_BF16 : Binary;
def HFMA2_BF16 : Ternary;
def HSETP2 : SInst<(outs Pred:$d), (ins i32imm:$cond, GPR:$a, GPR:$b)>;
def HSETP2_BF16 : SInst<(outs Pred:$d), (ins i32imm:$cond, GPR:$a, GPR:$b)>;
