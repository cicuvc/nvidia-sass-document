// The full-warp member mask is checked by selection. SASS uses the active
// hardware mask. Mode immediates are LLVM intrinsic IDs until MIR export.
let isConvergent = 1, hasSideEffects = 1 in {
  def SHFL : SInst<(outs GPR:$d),
    (ins i32imm:$mode, GPR:$v, GPR:$b, GPR:$c)>;
  def SHFL_P : SInst<(outs GPR:$d, Pred:$p),
    (ins i32imm:$mode, GPR:$v, GPR:$b, GPR:$c)>;
  def MATCH_ANY : SInst<(outs GPR:$d), (ins GPR:$v)>;
  def MATCH_ANY64 : SInst<(outs GPR:$d), (ins Pair:$v)>;
  def MATCH_ALL : SInst<(outs GPR:$d, Pred:$p), (ins GPR:$v)>;
  def MATCH_ALL64 : SInst<(outs GPR:$d, Pred:$p), (ins Pair:$v)>;
  def VOTE : SInst<(outs Pred:$d), (ins i32imm:$mode, Pred:$p)>;
  def BALLOT : SInst<(outs GPR:$d), (ins Pred:$p)>;
  def ACTIVE_MASK : SInst<(outs GPR:$d), (ins)>;
  def REDUX : SInst<(outs GPR:$d), (ins i32imm:$mode, GPR:$v)>;
  def WARPSYNC : SInst<(outs), (ins)> {
    let mayLoad = 1;
    let mayStore = 1;
  }
}
