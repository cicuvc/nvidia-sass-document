// Standalone GlobalISel driver. The pipeline deliberately stops before
// physical assignment, which is implemented by sassllvm for interactive edits.
#include "Refine.h"
#include "SASS.h"
#include "llvm/CodeGen/CodeGenTargetMachineImpl.h"
#include "llvm/CodeGen/GlobalISel/IRTranslator.h"
#include "llvm/CodeGen/GlobalISel/InstructionSelect.h"
#include "llvm/CodeGen/GlobalISel/Legalizer.h"
#include "llvm/CodeGen/GlobalISel/RegBankSelect.h"
#include "llvm/CodeGen/MachineModuleInfo.h"
#include "llvm/CodeGen/Passes.h"
#include "llvm/CodeGen/TargetPassConfig.h"
#include "llvm/IR/LegacyPassManager.h"
#include "llvm/IR/Module.h"
#include "llvm/IR/Verifier.h"
#include "llvm/IRReader/IRReader.h"
#include "llvm/InitializePasses.h"
#include "llvm/Support/CommandLine.h"
#include "llvm/Support/InitLLVM.h"
#include "llvm/Support/SourceMgr.h"
#include "llvm/Transforms/Scalar.h"

using namespace llvm;

static cl::opt<std::string> Input(cl::Positional, cl::desc("kernel.ll or .bc"),
                                  cl::init("-"));
static cl::opt<std::string> Kernel("kernel", cl::desc("Entry function"));
static cl::opt<bool>
    Prepare("prepare",
            cl::desc("Inline device functions and promote private storage"));
static cl::opt<bool> Dump("dump-mir",
                          cl::desc("Dump each GlobalISel stage to stderr"));

[[noreturn]] void SASS::fail(const Twine &Reason) {
  errs() << "sass-llc: error: " << Reason << '\n';
  std::exit(1);
}

[[noreturn]] void SASS::fail(const MachineInstr &MI, const Twine &Reason) {
  std::string Text;
  raw_string_ostream OS(Text);
  MI.print(OS);
  fail(Twine(MI.getMF()->getName()) + ": " + Reason + ": " + Text);
}

static Function &chooseEntry(Module &M) {
  Function *Entry = nullptr;
  // Clang marks CUDA entries even when the module includes helper bodies.
  bool Marked =
      Prepare && Kernel.empty() && llvm::any_of(M, [](const Function &F) {
        return !F.isDeclaration() &&
               F.getCallingConv() == CallingConv::PTX_Kernel;
      });
  for (auto &F : M) {
    if (Marked && F.getCallingConv() != CallingConv::PTX_Kernel)
      continue;
    if (F.isDeclaration() || (!Kernel.empty() && F.getName() != Kernel))
      continue;
    if (Entry)
      SASS::fail("multiple definitions, specify --kernel");
    Entry = &F;
  }
  if (!Entry)
    SASS::fail("no matching kernel definition");
  if (!Entry->getReturnType()->isVoidTy() || Entry->isVarArg())
    SASS::fail("kernel must be non-variadic and return void");
  for (auto &A : Entry->args()) {
    Type *T = A.getType();
    if (!((T->isPointerTy() && T->getPointerAddressSpace() <= 1) ||
          T->isIntegerTy(8) || T->isIntegerTy(16) || T->isIntegerTy(32) ||
          T->isIntegerTy(64) || T->isBFloatTy() || T->isHalfTy() ||
          T->isFloatTy() || T->isDoubleTy()) ||
        A.hasPassPointeeByValueCopyAttr() || A.hasStructRetAttr())
      SASS::fail("unsupported kernel parameter " + Twine(A.getArgNo()));
  }
  return *Entry;
}

int main(int argc, char **argv) {
  InitLLVM Init(argc, argv);
  cl::ParseCommandLineOptions(argc, argv, "LLVM IR to sm_120 selected MIR\n");
  LLVMContext Ctx;
  SMDiagnostic Diag;
  // The reader synthesizes omitted alignments as it parses memory ops.
  // Supply the ABI here, before those alignments become explicit in IR.
  ParserCallbacks Callbacks(
      [&](StringRef, StringRef DL) -> std::optional<std::string> {
        if (DL.empty())
          return SASS::DefaultLayout.str();
        return std::nullopt;
      });
  auto M = parseIRFile(Input, Diag, Ctx, Callbacks);
  if (!M) {
    Diag.print(argv[0], errs());
    return 1;
  }
  if (verifyModule(*M, &errs()))
    return 1;
  Function &Entry = chooseEntry(*M);

  auto &Registry = *PassRegistry::getPassRegistry();
  initializeCore(Registry);
  initializeTransformUtils(Registry);
  initializeAnalysis(Registry);
  initializeScalarOpts(Registry);
  initializeInstCombine(Registry);
  initializeCodeGen(Registry);
  initializeGlobalISel(Registry);
  const auto &DL = M->getDataLayout();
  if (!DL.isLittleEndian() || DL.getPointerSizeInBits(0) != 64 ||
      DL.getPointerSizeInBits(1) != 64)
    SASS::fail(
        "sm_120 requires little-endian 64-bit generic and global pointers");
  if (DL.getPointerSizeInBits(3) != 32 && DL.getPointerSizeInBits(3) != 64)
    SASS::fail("sm_120 requires a 32- or 64-bit shared pointer");
  if (DL.getPointerSizeInBits(4) != 32 && DL.getPointerSizeInBits(4) != 64)
    SASS::fail("sm_120 requires a 32- or 64-bit constant pointer");
  if (DL.getPointerSizeInBits(5) != 32 && DL.getPointerSizeInBits(5) != 64)
    SASS::fail("sm_120 requires a 32- or 64-bit private pointer");
  for (unsigned AS : {0u, 1u, 3u, 4u, 5u})
    if (DL.getIndexSizeInBits(AS) != DL.getPointerSizeInBits(AS))
      SASS::fail("pointer index and address widths must agree");
  // Clang may use 64-bit addresses for shared objects. Keep the verified
  // layout in both MachineFunction and TargetMachine so GEP scales, natural
  // alignment, and the size of a shared pointer agree in all LLVM passes.
  auto TM = SASS::createTargetMachine(DL.getStringRepresentation());
  M->setTargetTriple(TM->getTargetTriple());
  if (Prepare) {
    SASS::prepareIR(Entry);
    if (Dump) {
      errs() << "; Prepared LLVM IR\n";
      Entry.print(errs());
    }
  } else {
    SASS::insertBindingUses(Entry);
  }
  for (auto &F : *M)
    if (&F != &Entry && !F.isDeclaration())
      F.deleteBody();
  SASS::validateKernel(Entry);

  SASS::lowerMemoryIntrinsics(Entry);
  SASS::lowerVectors(Entry);
  SASS::lowerVariableDivision(Entry);
  SASS::prepareFPIntrinsics(Entry);
  SASS::lowerFP32Division(Entry);
  auto &Normalized = SASS::prepareBFloat(Entry);
  auto Bindings = SASS::collectBindings(Normalized);
  SASS::EntryStorage Storage;
  legacy::PassManager PM;
  // Clang often casts shared object addresses to generic before a GEP.
  // Recover the specific address space before translating loads and stores.
  PM.add(createInferAddressSpacesPass(0));
  auto *Config = TM->createPassConfig(PM);
  PM.add(Config);
  PM.add(new MachineModuleInfoWrapperPass(TM.get()));
  auto Stage = [&](MachineFunctionPass *Pass, const char *Name) {
    PM.add(Pass);
    if (Dump)
      PM.add(createMachineFunctionPrinterPass(errs(), Name));
  };
  Stage(new IRTranslator(), "IRTranslator");
  Stage(SASS::createPrivateLayoutPass(Storage.Private), "PrivateLayout");
  Stage(SASS::createConstantLayoutPass(Storage.Constant3), "ConstantLayout");
  Stage(SASS::createSharedPass(Storage.Shared), "SharedLayout");
  Stage(SASS::createAsyncPass(), "SharedStaging");
  Stage(SASS::createTensorPass(), "TensorLowering");
  Stage(SASS::createPackedPass(), "PackedLowering");
  Stage(SASS::createVectorPass(), "VectorLowering");
  Stage(SASS::createTuplePHIPass(), "TuplePHI");
  Stage(SASS::createApproxPass(), "ApproximateMath");
  Stage(SASS::createRefinePass(), "FPRefinement");
  Stage(SASS::createFloatPass(), "FloatLowering");
  Stage(SASS::createBitOpsPass(), "BitOps");
  Stage(SASS::createConstantDivisionPass(), "ConstantDivision");
  Stage(new Legalizer(), "Legalizer");
  Stage(SASS::createHighMultiplyPass(), "HighMultiply");
  Stage(SASS::createAddressPass(), "AddressLowering");
  Stage(SASS::createSharedAddressPass(), "SharedAddressLowering");
  Stage(SASS::createWideMemoryPass(), "WideMemory");
  Stage(SASS::createCombinePass(), "SASSCombine");
  Stage(new RegBankSelect(), "RegBankSelect");
  Stage(new InstructionSelect(CodeGenOptLevel::None), "InstructionSelect");
  Stage(SASS::createEliminatePass(), "EliminateExpressions");
  Stage(SASS::createSinkConstantsPass(), "SinkConstants");
  Stage(SASS::createConvergencePass(), "Convergence");
  PM.add(createMachineVerifierPass("sm_120 selected MIR"));
  PM.add(SASS::createExportPass(outs(), Bindings, Storage));
  Config->setInitialized();
  PM.run(*M);
  return 0;
}
