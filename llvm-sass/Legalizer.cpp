// Legal generic MIR types and the rules for widening subword operations.
#include "SASS.h"
#include "llvm/CodeGen/GlobalISel/LegalizerInfo.h"

using namespace llvm;

namespace {
class SASSLegalizer final : public LegalizerInfo {
public:
  SASSLegalizer() {
    using namespace TargetOpcode;
    const LLT S1 = LLT::scalar(1), S32 = LLT::scalar(32), S64 = LLT::scalar(64);
    const LLT S8 = LLT::scalar(8), S16 = LLT::scalar(16);
    const LLT P0 = LLT::pointer(0, 64), P1 = LLT::pointer(1, 64);
    const LLT S3 = LLT::pointer(3, 32), L3 = LLT::pointer(3, 64);
    const LLT S4 = LLT::pointer(4, 32), L4 = LLT::pointer(4, 64);
    const LLT P5 = LLT::pointer(5, 32), L5 = LLT::pointer(5, 64);
    const LLT V2 = LLT::fixed_vector(2, 32), V4 = LLT::fixed_vector(4, 32);
    const LLT Half2 = LLT::fixed_vector(2, 16);
    getActionDefinitionsBuilder(G_READCYCLECOUNTER).legalFor({S64});
    getActionDefinitionsBuilder(G_BITCAST).legalIf([](const LegalityQuery &Q) {
      auto Bits = Q.Types[0].getSizeInBits();
      return Bits == Q.Types[1].getSizeInBits() &&
             (Bits == 16 || Bits == 32 || Bits == 64 || Bits == 128);
    });
    // The low bits of add/sub/multiply and bitwise ops are independent
    // of any unspecified upper bits. For shifts and compares the inputs
    // must be extended with the proper signedness before using the GPR.
    getActionDefinitionsBuilder({G_ADD, G_SUB, G_MUL})
        .legalFor({S8, S16, S32, S64});
    getActionDefinitionsBuilder(G_UADDO)
        .legalFor({{S32, S1}, {S64, S1}})
        .lower();
    getActionDefinitionsBuilder({G_SADDO, G_USUBO, G_SSUBO, G_UMULO, G_SMULO})
        .lower();
    getActionDefinitionsBuilder({G_SADDSAT, G_SSUBSAT, G_UADDSAT, G_USUBSAT})
        .lower();
    getActionDefinitionsBuilder({G_SSHLSAT, G_USHLSAT}).lower();
    // HighMultiply selects non-native widths after the generic overflow rules.
    getActionDefinitionsBuilder({G_SMULH, G_UMULH})
        .legalFor({S8, S16, S32, S64});
    getActionDefinitionsBuilder({G_AND, G_OR, G_XOR})
        .legalFor({S1, S8, S16, S32, S64});
    getActionDefinitionsBuilder({G_FMINNUM, G_FMAXNUM, G_FMINIMUM, G_FMAXIMUM,
                                 G_FMINIMUMNUM, G_FMAXIMUMNUM})
        .legalFor({S16, Half2, S32});
    getActionDefinitionsBuilder({G_FFLOOR, G_FCEIL, G_FRINT, G_FNEARBYINT,
                                 G_INTRINSIC_ROUNDEVEN, G_INTRINSIC_TRUNC})
        .legalFor({S16, Half2, S32, S64});
    getActionDefinitionsBuilder(G_IS_FPCLASS).lower();
    getActionDefinitionsBuilder(G_FCOPYSIGN)
        .legalFor({{S16, S16}, {S32, S32}, {S64, S64}, {Half2, Half2}});
    getActionDefinitionsBuilder({G_FADD, G_FSUB, G_FMUL, G_FNEG, G_FABS, G_FMA})
        .legalFor({S16, Half2, S32, S64});
    getActionDefinitionsBuilder({G_SMIN, G_UMIN, G_SMAX, G_UMAX})
        .legalFor({S32, S64})
        .minScalar(0, S32);
    getActionDefinitionsBuilder(
        {G_CTPOP, G_CTLZ, G_CTLZ_ZERO_UNDEF, G_CTTZ, G_CTTZ_ZERO_UNDEF})
        .legalFor({{S32, S32}})
        .minScalar(1, S32)
        .minScalar(0, S32);
    getActionDefinitionsBuilder({G_BITREVERSE, G_BSWAP, G_ABS})
        .legalFor({S32})
        .minScalar(0, S32);
    getActionDefinitionsBuilder({G_ROTL, G_ROTR, G_FSHL, G_FSHR})
        .legalFor({{S32, S32}});
    getActionDefinitionsBuilder({G_SHL, G_LSHR, G_ASHR})
        .legalFor({{S32, S32}, {S64, S64}})
        .minScalar(1, S32)
        .minScalar(0, S32);
    getActionDefinitionsBuilder(G_ICMP)
        .legalFor({{S1, S32},
                   {S1, S64},
                   {S1, P0},
                   {S1, P1},
                   {S1, S3},
                   {S1, L3},
                   {S1, P5},
                   {S1, L5}})
        .minScalar(1, S32);
    getActionDefinitionsBuilder({G_FPEXT, G_FPTRUNC})
        .legalFor({{S16, S32},
                   {S16, S64},
                   {S32, S16},
                   {S32, S64},
                   {S64, S16},
                   {S64, S32}});
    getActionDefinitionsBuilder({G_SITOFP, G_UITOFP})
        .legalForCartesianProduct({S16, S32, S64}, {S8, S16, S32, S64})
        .minScalar(1, S32);
    getActionDefinitionsBuilder({G_FPTOSI, G_FPTOUI})
        .legalForCartesianProduct({S8, S16, S32, S64}, {S16, S32, S64})
        .minScalar(0, S32);
    getActionDefinitionsBuilder(G_FCMP).legalFor(
        {{S1, S16}, {S1, S32}, {S1, S64}});
    getActionDefinitionsBuilder(G_SELECT).legalFor({{S1, S1},
                                                    {S8, S1},
                                                    {S16, S1},
                                                    {Half2, S1},
                                                    {S32, S1},
                                                    {S64, S1},
                                                    {P0, S1},
                                                    {P1, S1},
                                                    {S3, S1},
                                                    {L3, S1},
                                                    {S4, S1},
                                                    {L4, S1},
                                                    {P5, S1},
                                                    {L5, S1}});
    getActionDefinitionsBuilder(G_CONSTANT)
        .legalFor({S1, S8, S16, S32, S64, P0, P1, S3, L3, S4, L4, P5, L5});
    getActionDefinitionsBuilder(G_FCONSTANT).legalFor({S16, S32, S64});
    getActionDefinitionsBuilder({G_ZEXT, G_SEXT, G_ANYEXT})
        .legalForCartesianProduct({S8, S16, S32, S64}, {S1, S8, S16, S32});
    getActionDefinitionsBuilder(G_SEXT_INREG).legalFor({S32});
    getActionDefinitionsBuilder(G_TRUNC).legalForCartesianProduct(
        {S1, S8, S16, S32}, {S8, S16, S32, S64});
    getActionDefinitionsBuilder(G_PTR_ADD).legalFor({{P0, S64},
                                                     {P1, S64},
                                                     {S3, S32},
                                                     {L3, S64},
                                                     {S4, S32},
                                                     {L4, S64},
                                                     {P5, S32},
                                                     {L5, S64}});
    getActionDefinitionsBuilder(G_PTRTOINT)
        .legalFor({{S64, P0}, {S64, P1}, {S32, S3}, {S64, L3}});
    getActionDefinitionsBuilder(G_INTTOPTR)
        .legalFor({{P0, S64}, {P1, S64}, {S3, S32}, {L3, S64}});
    getActionDefinitionsBuilder(G_ADDRSPACE_CAST)
        .legalFor({{P0, P1}, {P1, P0}});
    getActionDefinitionsBuilder({G_LOAD, G_STORE})
        .legalForCartesianProduct({S8, S16, S32, S64, P0, P1, Half2, V2, V4},
                                  {P0, P1, S3, L3, S4, L4, P5, L5});
    getActionDefinitionsBuilder(G_FENCE).alwaysLegal();
    getActionDefinitionsBuilder(G_ATOMIC_CMPXCHG_WITH_SUCCESS).lower();
    getActionDefinitionsBuilder(G_ATOMICRMW_SUB).lower();
    getActionDefinitionsBuilder(
        {G_ATOMIC_CMPXCHG, G_ATOMICRMW_ADD, G_ATOMICRMW_AND, G_ATOMICRMW_OR,
         G_ATOMICRMW_XOR, G_ATOMICRMW_XCHG, G_ATOMICRMW_MAX, G_ATOMICRMW_MIN,
         G_ATOMICRMW_UMAX, G_ATOMICRMW_UMIN, G_ATOMICRMW_FADD,
         G_ATOMICRMW_UINC_WRAP, G_ATOMICRMW_UDEC_WRAP})
        .legalForCartesianProduct({S32, S64}, {P0, P1, S3, L3});
    // The post-legalizer load combine may introduce these two forms.
    getActionDefinitionsBuilder({G_SEXTLOAD, G_ZEXTLOAD})
        .legalForCartesianProduct({S32}, {P0, P1, S3, L3, S4, L4, P5, L5});
    getActionDefinitionsBuilder(G_IMPLICIT_DEF)
        .legalFor({S1, S8, S16, S32, S64, P0, P1, S3, L3, S4, L4, P5, L5});
    getActionDefinitionsBuilder({G_FREEZE, G_PHI})
        .legalFor({S1, S8, S16, S32, S64, P0, P1, S3, L3, S4, L4, P5, L5, Half2,
                   V2, V4});
    getActionDefinitionsBuilder(G_BRCOND).legalFor({S1});
    getActionDefinitionsBuilder(G_BR).alwaysLegal();
    getLegacyLegalizerInfo().computeTables();
  }
};

} // namespace

std::unique_ptr<LegalizerInfo> SASS::createLegalizer() {
  return std::make_unique<SASSLegalizer>();
}
