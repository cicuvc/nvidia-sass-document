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
