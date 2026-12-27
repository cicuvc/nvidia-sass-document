// Generated file -- do not edit. Regenerate with:
//   python3 semu/tools/gen_isa.py --shapes
#pragma once

#include <cstdint>
#include "isa_manifest.hpp"
#include <semu/decoder/shape_in.hpp>

namespace semu::shape {

inline std::unique_ptr<DecodedInstruction> make_by_variant(std::uint32_t vi) {
    if (vi >= isa::kNumVariants) return nullptr;
    switch (kShapeManifests[vi].group) {
    case 0: return std::make_unique<DecodedMOV2>();
    case 1: return std::make_unique<DecodedMOV3>();
    case 2: return std::make_unique<DecodedP2R4>();
    case 3: return std::make_unique<DecodedR2P3>();
    case 4: return std::make_unique<DecodedSEL4>();
    case 5: return std::make_unique<DecodedFSEL4>();
    case 6: return std::make_unique<DecodedFMNMX4>();
    case 7: return std::make_unique<DecodedFMNMX5>();
    case 8: return std::make_unique<DecodedFSET4>();
    case 9: return std::make_unique<DecodedFSET3>();
    case 10: return std::make_unique<DecodedFSETP5>();
    case 11: return std::make_unique<DecodedFSETP3>();
    case 12: return std::make_unique<DecodedISETP6>();
    case 13: return std::make_unique<DecodedISETP5>();
    case 14: return std::make_unique<DecodedISETP4>();
    case 15: return std::make_unique<DecodedISETP3>();
    case 16: return std::make_unique<DecodedIADD36>();
    case 17: return std::make_unique<DecodedIADD38>();
    case 18: return std::make_unique<DecodedISCADD5>();
    case 19: return std::make_unique<DecodedLEA6_0>();
    case 20: return std::make_unique<DecodedLEA6_1>();
    case 21: return std::make_unique<DecodedLEA5>();
    case 22: return std::make_unique<DecodedLEA7>();
    case 23: return std::make_unique<DecodedLOP5>();
    case 24: return std::make_unique<DecodedLOP4>();
    case 25: return std::make_unique<DecodedLOP37>();
    case 26: return std::make_unique<DecodedLOP36_0>();
    case 27: return std::make_unique<DecodedLOP36_1>();
    case 28: return std::make_unique<DecodedLOP35>();
    case 29: return std::make_unique<DecodedIABS2>();
    case 30: return std::make_unique<DecodedPRMT4>();
    case 31: return std::make_unique<DecodedIMNMX7>();
    case 32: return std::make_unique<DecodedIMNMX6>();
    case 33: return std::make_unique<DecodedSHF4>();
    case 34: return std::make_unique<DecodedSHL3_0>();
    case 35: return std::make_unique<DecodedSHL3_1>();
    case 36: return std::make_unique<DecodedSHR3>();
    case 37: return std::make_unique<DecodedSGXT3>();
    case 38: return std::make_unique<DecodedBMSK3>();
    case 39: return std::make_unique<DecodedPLOP35_0>();
    case 40: return std::make_unique<DecodedPLOP35_1>();
    case 41: return std::make_unique<DecodedPLOP35_2>();
    case 42: return std::make_unique<DecodedPLOP35_3>();
    case 43: return std::make_unique<DecodedPLOP35_4>();
    case 44: return std::make_unique<DecodedPLOP37_0>();
    case 45: return std::make_unique<DecodedPLOP37_1>();
    case 46: return std::make_unique<DecodedPLOP37_2>();
    case 47: return std::make_unique<DecodedPLOP37_3>();
    case 48: return std::make_unique<DecodedPLOP37_4>();
    case 49: return std::make_unique<DecodedFMUL3>();
    case 50: return std::make_unique<DecodedFADD3>();
    case 51: return std::make_unique<DecodedFHADD3>();
    case 52: return std::make_unique<DecodedFFMA4>();
    case 53: return std::make_unique<DecodedFHFMA4>();
    case 54: return std::make_unique<DecodedIMAD4>();
    case 55: return std::make_unique<DecodedIMAD5_0>();
    case 56: return std::make_unique<DecodedIMAD5_1>();
    case 57: return std::make_unique<DecodedIMAD5_2>();
    case 58: return std::make_unique<DecodedIMAD5_3>();
    case 59: return std::make_unique<DecodedIMAD5_4>();
    case 60: return std::make_unique<DecodedIMAD5_5>();
    case 61: return std::make_unique<DecodedIMAD5_6>();
    case 62: return std::make_unique<DecodedIMUL3>();
    case 63: return std::make_unique<DecodedIMAD6>();
    case 64: return std::make_unique<DecodedIMUL4>();
    case 65: return std::make_unique<DecodedIMUL4_0>();
    case 66: return std::make_unique<DecodedIDP4>();
    case 67: return std::make_unique<DecodedIDP4A4>();
    case 68: return std::make_unique<DecodedDMUL3>();
    case 69: return std::make_unique<DecodedDADD3>();
    case 70: return std::make_unique<DecodedDSETP5>();
    case 71: return std::make_unique<DecodedDSETP3>();
    case 72: return std::make_unique<DecodedDFMA4>();
    case 73: return std::make_unique<DecodedCLMAD4>();
    case 74: return std::make_unique<DecodedHADD23>();
    case 75: return std::make_unique<DecodedHFMA24>();
    case 76: return std::make_unique<DecodedHFMA25_0>();
    case 77: return std::make_unique<DecodedHFMA25_1>();
    case 78: return std::make_unique<DecodedHFMA25_2>();
    case 79: return std::make_unique<DecodedHMUL23>();
    case 80: return std::make_unique<DecodedHSET24_0>();
    case 81: return std::make_unique<DecodedHSET24_1>();
    case 82: return std::make_unique<DecodedHSET23>();
    case 83: return std::make_unique<DecodedHSETP25_0>();
    case 84: return std::make_unique<DecodedHSETP25_1>();
    case 85: return std::make_unique<DecodedHSETP24>();
    case 86: return std::make_unique<DecodedIADD4>();
    case 87: return std::make_unique<DecodedIADD5>();
    case 88: return std::make_unique<DecodedIADD5_0>();
    case 89: return std::make_unique<DecodedVIADD3>();
    case 90: return std::make_unique<DecodedIMMA5>();
    case 91: return std::make_unique<DecodedIMMA7>();
    case 92: return std::make_unique<DecodedI2I2>();
    case 93: return std::make_unique<DecodedI2IP4>();
    case 94: return std::make_unique<DecodedMOVM2>();
    case 95: return std::make_unique<DecodedHMMA7_0>();
    case 96: return std::make_unique<DecodedHMMA7_1>();
    case 97: return std::make_unique<DecodedHMMA5>();
    case 98: return std::make_unique<DecodedF2FP2>();
    case 99: return std::make_unique<DecodedF2FP3_0>();
    case 100: return std::make_unique<DecodedF2FP3_1>();
    case 101: return std::make_unique<DecodedF2FP4>();
    case 102: return std::make_unique<DecodedDMMA5>();
    case 103: return std::make_unique<DecodedHMNMX24>();
    case 104: return std::make_unique<DecodedHMNMX26>();
    case 105: return std::make_unique<DecodedF2IP4>();
    case 106: return std::make_unique<DecodedI2FP2>();
    case 107: return std::make_unique<DecodedVIMNMX4>();
    case 108: return std::make_unique<DecodedQMMA5>();
    case 109: return std::make_unique<DecodedQMMA7>();
    case 110: return std::make_unique<DecodedR2UR3>();
    case 111: return std::make_unique<DecodedFLO3>();
    case 112: return std::make_unique<DecodedBREV2>();
    case 113: return std::make_unique<DecodedFCHK3>();
    case 114: return std::make_unique<DecodedF2F2>();
    case 115: return std::make_unique<DecodedF2I2>();
    case 116: return std::make_unique<DecodedI2F2>();
    case 117: return std::make_unique<DecodedFRND2>();
    case 118: return std::make_unique<DecodedMUFU2>();
    case 119: return std::make_unique<DecodedPOPC2>();
    case 120: return std::make_unique<DecodedB2R2_0>();
    case 121: return std::make_unique<DecodedB2R2_1>();
    case 122: return std::make_unique<DecodedB2R1>();
    case 123: return std::make_unique<DecodedBAR2>();
    case 124: return std::make_unique<DecodedBAR3>();
    case 125: return std::make_unique<DecodedR2B2>();
    case 126: return std::make_unique<DecodedSETCTAID1>();
    case 127: return std::make_unique<DecodedALD4>();
    case 128: return std::make_unique<DecodedALD5>();
    case 129: return std::make_unique<DecodedAST4>();
    case 130: return std::make_unique<DecodedAST5>();
    case 131: return std::make_unique<DecodedOUT3>();
    case 132: return std::make_unique<DecodedOUT1>();
    case 133: return std::make_unique<DecodedIPA4>();
    case 134: return std::make_unique<DecodedIPA5_0>();
    case 135: return std::make_unique<DecodedIPA5_1>();
    case 136: return std::make_unique<DecodedCCTL0>();
    case 137: return std::make_unique<DecodedCALL3>();
    case 138: return std::make_unique<DecodedCALL2_0>();
    case 139: return std::make_unique<DecodedCALL2_1>();
    case 140: return std::make_unique<DecodedWARPSYNC2_0>();
    case 141: return std::make_unique<DecodedWARPSYNC2_1>();
    case 142: return std::make_unique<DecodedWARPSYNC3>();
    case 143: return std::make_unique<DecodedLEPC1>();
    case 144: return std::make_unique<DecodedRPCMOV2_0>();
    case 145: return std::make_unique<DecodedRPCMOV2_1>();
    case 146: return std::make_unique<DecodedRPCMOV2_2>();
    case 147: return std::make_unique<DecodedBMOV2_0>();
    case 148: return std::make_unique<DecodedBMOV2_1>();
    case 149: return std::make_unique<DecodedBMOV2_2>();
    case 150: return std::make_unique<DecodedBMOV2_3>();
    case 151: return std::make_unique<DecodedBMOV2_4>();
    case 152: return std::make_unique<DecodedBMOV2_5>();
    case 153: return std::make_unique<DecodedNANOTRAP2>();
    case 154: return std::make_unique<DecodedNANOSLEEP2>();
    case 155: return std::make_unique<DecodedTEX9>();
    case 156: return std::make_unique<DecodedTEX9_0>();
    case 157: return std::make_unique<DecodedTEX9_1>();
    case 158: return std::make_unique<DecodedTMML6>();
    case 159: return std::make_unique<DecodedTXQ5>();
    case 160: return std::make_unique<DecodedLDG5>();
    case 161: return std::make_unique<DecodedST3>();
    case 162: return std::make_unique<DecodedSTG3>();
    case 163: return std::make_unique<DecodedSTL3>();
    case 164: return std::make_unique<DecodedSTS3>();
    case 165: return std::make_unique<DecodedSHFL5>();
    case 166: return std::make_unique<DecodedATOM6_0>();
    case 167: return std::make_unique<DecodedATOM6_1>();
    case 168: return std::make_unique<DecodedATOM7_0>();
    case 169: return std::make_unique<DecodedATOM7_1>();
    case 170: return std::make_unique<DecodedATOMS4_0>();
    case 171: return std::make_unique<DecodedATOMS4_1>();
    case 172: return std::make_unique<DecodedREDS3>();
    case 173: return std::make_unique<DecodedATOMS5_0>();
    case 174: return std::make_unique<DecodedATOMS5_1>();
    case 175: return std::make_unique<DecodedATOMS5_2>();
    case 176: return std::make_unique<DecodedCCTLT0>();
    case 177: return std::make_unique<DecodedCCTLT1>();
    case 178: return std::make_unique<DecodedSUATOM6>();
    case 179: return std::make_unique<DecodedSUATOM6_0>();
    case 180: return std::make_unique<DecodedSUATOM6_1>();
    case 181: return std::make_unique<DecodedSURED4>();
    case 182: return std::make_unique<DecodedSURED4_0>();
    case 183: return std::make_unique<DecodedSURED4_1>();
    case 184: return std::make_unique<DecodedMATCH3>();
    case 185: return std::make_unique<DecodedMATCH2>();
    case 186: return std::make_unique<DecodedATOMG5>();
    case 187: return std::make_unique<DecodedSYNCS0>();
    case 188: return std::make_unique<DecodedATOMG6_0>();
    case 189: return std::make_unique<DecodedATOMG6_1>();
    case 190: return std::make_unique<DecodedQSPC3_0>();
    case 191: return std::make_unique<DecodedQSPC3_1>();
    case 192: return std::make_unique<DecodedQSPC4_0>();
    case 193: return std::make_unique<DecodedQSPC4_1>();
    case 194: return std::make_unique<DecodedQSPC4_2>();
    case 195: return std::make_unique<DecodedGETLMEMBASE1>();
    case 196: return std::make_unique<DecodedSETLMEMBASE1>();
    case 197: return std::make_unique<DecodedREDUX2>();
    case 198: return std::make_unique<DecodedFENCE0>();
    case 199: return std::make_unique<DecodedTTUOPEN0>();
    case 200: return std::make_unique<DecodedTTUST4>();
    case 201: return std::make_unique<DecodedTTUCLOSE1>();
    case 202: return std::make_unique<DecodedTTULD5>();
    case 203: return std::make_unique<DecodedTTUGO0>();
    case 204: return std::make_unique<DecodedTTUCCTL0>();
    case 205: return std::make_unique<DecodedFADD32I3>();
    case 206: return std::make_unique<DecodedHADD24_0>();
    case 207: return std::make_unique<DecodedHADD24_1>();
    case 208: return std::make_unique<DecodedHADD2_32I4>();
    case 209: return std::make_unique<DecodedHFMA26_0>();
    case 210: return std::make_unique<DecodedHFMA26_1>();
    case 211: return std::make_unique<DecodedHSET25>();
    case 212: return std::make_unique<DecodedHSETP26>();
    case 213: return std::make_unique<DecodedQMMA8>();
    case 214: return std::make_unique<DecodedQMMA9>();
    case 215: return std::make_unique<DecodedMXQMMA8>();
    case 216: return std::make_unique<DecodedOMMA8>();
    case 217: return std::make_unique<DecodedOMMA9>();
    case 218: return std::make_unique<DecodedMOV64IUR2>();
    case 219: return std::make_unique<DecodedCGAERRBAR0>();
    case 220: return std::make_unique<DecodedPMTRIG2>();
    case 221: return std::make_unique<DecodedMOV32I3>();
    case 222: return std::make_unique<DecodedP2R2>();
    case 223: return std::make_unique<DecodedCS2R2>();
    case 224: return std::make_unique<DecodedVOTE3>();
    case 225: return std::make_unique<DecodedCSMTEST1>();
    case 226: return std::make_unique<DecodedCSMTEST4>();
    case 227: return std::make_unique<DecodedCSMTEST2>();
    case 228: return std::make_unique<DecodedVOTE_VTG1>();
    case 229: return std::make_unique<DecodedVOTE_VTG4>();
    case 230: return std::make_unique<DecodedVOTE_VTG2>();
    case 231: return std::make_unique<DecodedISCADD32I5>();
    case 232: return std::make_unique<DecodedLOP32I5>();
    case 233: return std::make_unique<DecodedLOP32I4>();
    case 234: return std::make_unique<DecodedPLOP34_0>();
    case 235: return std::make_unique<DecodedPLOP34_1>();
    case 236: return std::make_unique<DecodedPSETP5_0>();
    case 237: return std::make_unique<DecodedPSETP5_1>();
    case 238: return std::make_unique<DecodedPSETP3>();
    case 239: return std::make_unique<DecodedFMUL32I3>();
    case 240: return std::make_unique<DecodedFSWZADD4>();
    case 241: return std::make_unique<DecodedFFMA32I4>();
    case 242: return std::make_unique<DecodedIMUL32I3>();
    case 243: return std::make_unique<DecodedIMUL32I4>();
    case 244: return std::make_unique<DecodedPREEXIT0>();
    case 245: return std::make_unique<DecodedACQBULK0>();
    case 246: return std::make_unique<DecodedELECT3_0>();
    case 247: return std::make_unique<DecodedELECT3_1>();
    case 248: return std::make_unique<DecodedHFMA2_32I5>();
    case 249: return std::make_unique<DecodedHMUL24>();
    case 250: return std::make_unique<DecodedHMUL2_32I4>();
    case 251: return std::make_unique<DecodedIADD32I4>();
    case 252: return std::make_unique<DecodedIADD32I5>();
    case 253: return std::make_unique<DecodedLDSM3>();
    case 254: return std::make_unique<DecodedHMNMX25>();
    case 255: return std::make_unique<DecodedHMNMX27>();
    case 256: return std::make_unique<DecodedSTSM3>();
    case 257: return std::make_unique<DecodedUVIRTCOUNT2_0>();
    case 258: return std::make_unique<DecodedUVIRTCOUNT2_1>();
    case 259: return std::make_unique<DecodedACQSHMINIT0>();
    case 260: return std::make_unique<DecodedUMOV3>();
    case 261: return std::make_unique<DecodedVOTEU3>();
    case 262: return std::make_unique<DecodedUPLOP35>();
    case 263: return std::make_unique<DecodedUPLOP36_0>();
    case 264: return std::make_unique<DecodedUPLOP36_1>();
    case 265: return std::make_unique<DecodedUPLOP36_2>();
    case 266: return std::make_unique<DecodedUPLOP36_3>();
    case 267: return std::make_unique<DecodedUPLOP38_0>();
    case 268: return std::make_unique<DecodedUPLOP38_1>();
    case 269: return std::make_unique<DecodedUPLOP38_2>();
    case 270: return std::make_unique<DecodedUPLOP38_3>();
    case 271: return std::make_unique<DecodedUPSETP6>();
    case 272: return std::make_unique<DecodedUPSETP4>();
    case 273: return std::make_unique<DecodedCS2UR3>();
    case 274: return std::make_unique<DecodedNOP0>();
    case 275: return std::make_unique<DecodedS2R2>();
    case 276: return std::make_unique<DecodedDEPBAR3_0>();
    case 277: return std::make_unique<DecodedDEPBAR3_1>();
    case 278: return std::make_unique<DecodedDEPBAR1>();
    case 279: return std::make_unique<DecodedDEPBAR0>();
    case 280: return std::make_unique<DecodedENDCOLLECTIVE1>();
    case 281: return std::make_unique<DecodedAL2P3>();
    case 282: return std::make_unique<DecodedISBERD3>();
    case 283: return std::make_unique<DecodedPIXLD2>();
    case 284: return std::make_unique<DecodedISBEWR3>();
    case 285: return std::make_unique<DecodedBSYNC2>();
    case 286: return std::make_unique<DecodedBREAK2>();
    case 287: return std::make_unique<DecodedBSSY3>();
    case 288: return std::make_unique<DecodedYIELD1>();
    case 289: return std::make_unique<DecodedBRA2>();
    case 290: return std::make_unique<DecodedWARPSYNC1>();
    case 291: return std::make_unique<DecodedBRX3>();
    case 292: return std::make_unique<DecodedJMP2>();
    case 293: return std::make_unique<DecodedJMX3>();
    case 294: return std::make_unique<DecodedEXIT1>();
    case 295: return std::make_unique<DecodedLEPC2>();
    case 296: return std::make_unique<DecodedRTT0>();
    case 297: return std::make_unique<DecodedRET3>();
    case 298: return std::make_unique<DecodedRET2>();
    case 299: return std::make_unique<DecodedIDE1>();
    case 300: return std::make_unique<DecodedKILL1>();
    case 301: return std::make_unique<DecodedBPT1>();
    case 302: return std::make_unique<DecodedNANOSLEEP1>();
    case 303: return std::make_unique<DecodedLD4>();
    case 304: return std::make_unique<DecodedLDL3>();
    case 305: return std::make_unique<DecodedLDS3>();
    case 306: return std::make_unique<DecodedREDG3>();
    case 307: return std::make_unique<DecodedCCTL2_0>();
    case 308: return std::make_unique<DecodedCCTL2_1>();
    case 309: return std::make_unique<DecodedCCTL3_0>();
    case 310: return std::make_unique<DecodedCCTL3_1>();
    case 311: return std::make_unique<DecodedCCTL3_2>();
    case 312: return std::make_unique<DecodedCCTL3_3>();
    case 313: return std::make_unique<DecodedCCTLL0>();
    case 314: return std::make_unique<DecodedCCTLL2_0>();
    case 315: return std::make_unique<DecodedCCTLL2_1>();
    case 316: return std::make_unique<DecodedMEMBAR0>();
    case 317: return std::make_unique<DecodedSULD5>();
    case 318: return std::make_unique<DecodedSULD5_0>();
    case 319: return std::make_unique<DecodedSULD5_1>();
    case 320: return std::make_unique<DecodedSUST4>();
    case 321: return std::make_unique<DecodedSUST4_0>();
    case 322: return std::make_unique<DecodedSUST4_1>();
    case 323: return std::make_unique<DecodedERRBAR0>();
    case 324: return std::make_unique<DecodedLDGDEPBAR0>();
    case 325: return std::make_unique<DecodedSUQUERY6>();
    case 326: return std::make_unique<DecodedSUQUERY6_0>();
    case 327: return std::make_unique<DecodedSUQUERY6_1>();
    case 328: return std::make_unique<DecodedUTMACMDFLUSH1>();
    case 329: return std::make_unique<DecodedUTMACCTL1>();
    case 330: return std::make_unique<DecodedS2UR3>();
    case 331: return std::make_unique<DecodedTTUMACROFUSE1>();
    case 332: return std::make_unique<DecodedBAR0>();
    case 333: return std::make_unique<DecodedCCTL4_0>();
    case 334: return std::make_unique<DecodedCCTL4_1>();
    case 335: return std::make_unique<DecodedLDC5_0>();
    case 336: return std::make_unique<DecodedLDC5_1>();
    case 337: return std::make_unique<DecodedUVIADD4>();
    case 338: return std::make_unique<DecodedUVIMNMX5>();
    case 339: return std::make_unique<DecodedUIABS3>();
    case 340: return std::make_unique<DecodedUI2I3>();
    case 341: return std::make_unique<DecodedUI2IP5>();
    case 342: return std::make_unique<DecodedUFMNMX5>();
    case 343: return std::make_unique<DecodedUFMNMX6>();
    case 344: return std::make_unique<DecodedUFSEL5>();
    case 345: return std::make_unique<DecodedUFSET5>();
    case 346: return std::make_unique<DecodedUFSET4>();
    case 347: return std::make_unique<DecodedUFSETP6>();
    case 348: return std::make_unique<DecodedUFSETP4>();
    case 349: return std::make_unique<DecodedUFADD4>();
    case 350: return std::make_unique<DecodedUFHADD4>();
    case 351: return std::make_unique<DecodedUFFMA5>();
    case 352: return std::make_unique<DecodedUFHFMA5>();
    case 353: return std::make_unique<DecodedUFMUL4>();
    case 354: return std::make_unique<DecodedUF2IP5>();
    case 355: return std::make_unique<DecodedUI2F3>();
    case 356: return std::make_unique<DecodedUF2F3>();
    case 357: return std::make_unique<DecodedUF2I3>();
    case 358: return std::make_unique<DecodedUFRND3>();
    case 359: return std::make_unique<DecodedUI2FP3>();
    case 360: return std::make_unique<DecodedUIMNMX8>();
    case 361: return std::make_unique<DecodedUIMNMX7>();
    case 362: return std::make_unique<DecodedUSEL5>();
    case 363: return std::make_unique<DecodedUISETP6>();
    case 364: return std::make_unique<DecodedUISETP7>();
    case 365: return std::make_unique<DecodedUISETP4>();
    case 366: return std::make_unique<DecodedUISETP5>();
    case 367: return std::make_unique<DecodedUIADD37>();
    case 368: return std::make_unique<DecodedUIADD39>();
    case 369: return std::make_unique<DecodedULEA7_0>();
    case 370: return std::make_unique<DecodedULEA7_1>();
    case 371: return std::make_unique<DecodedULEA6>();
    case 372: return std::make_unique<DecodedULEA8>();
    case 373: return std::make_unique<DecodedULOP6>();
    case 374: return std::make_unique<DecodedULOP5>();
    case 375: return std::make_unique<DecodedULOP38>();
    case 376: return std::make_unique<DecodedULOP37_0>();
    case 377: return std::make_unique<DecodedULOP37_1>();
    case 378: return std::make_unique<DecodedULOP36>();
    case 379: return std::make_unique<DecodedUPRMT5>();
    case 380: return std::make_unique<DecodedUIADD3_647>();
    case 381: return std::make_unique<DecodedUIADD3_649>();
    case 382: return std::make_unique<DecodedUSHF5>();
    case 383: return std::make_unique<DecodedUSHL4_0>();
    case 384: return std::make_unique<DecodedUSHL4_1>();
    case 385: return std::make_unique<DecodedUSHR4>();
    case 386: return std::make_unique<DecodedUSGXT4>();
    case 387: return std::make_unique<DecodedUBMSK4>();
    case 388: return std::make_unique<DecodedUIMAD5>();
    case 389: return std::make_unique<DecodedUIMAD6_0>();
    case 390: return std::make_unique<DecodedUIMAD6_1>();
    case 391: return std::make_unique<DecodedUIMAD7>();
    case 392: return std::make_unique<DecodedUF2FP3>();
    case 393: return std::make_unique<DecodedUF2FP4_0>();
    case 394: return std::make_unique<DecodedUF2FP4_1>();
    case 395: return std::make_unique<DecodedUF2FP5>();
    case 396: return std::make_unique<DecodedUFLO4>();
    case 397: return std::make_unique<DecodedUBREV3>();
    case 398: return std::make_unique<DecodedUPOPC3>();
    case 399: return std::make_unique<DecodedLDCU7>();
    case 400: return std::make_unique<DecodedLDCU6_0>();
    case 401: return std::make_unique<DecodedLDCU6_1>();
    case 402: return std::make_unique<DecodedLDCU6_2>();
    case 403: return std::make_unique<DecodedLDTRAM4>();
    case 404: return std::make_unique<DecodedSYNCS6>();
    case 405: return std::make_unique<DecodedUTMALDG4>();
    case 406: return std::make_unique<DecodedUTMALDG6>();
    case 407: return std::make_unique<DecodedUTMASTG3>();
    case 408: return std::make_unique<DecodedUTMASTG5>();
    case 409: return std::make_unique<DecodedUTMAREDG3>();
    case 410: return std::make_unique<DecodedUTMAREDG5>();
    case 411: return std::make_unique<DecodedUTMAPF4>();
    case 412: return std::make_unique<DecodedUTMAPF6>();
    case 413: return std::make_unique<DecodedUBLKCP4>();
    case 414: return std::make_unique<DecodedUBLKCP6>();
    case 415: return std::make_unique<DecodedUBLKRED4>();
    case 416: return std::make_unique<DecodedUBLKRED6>();
    case 417: return std::make_unique<DecodedUBLKPF3>();
    case 418: return std::make_unique<DecodedUBLKPF5>();
    case 419: return std::make_unique<DecodedUCGABARSET2>();
    case 420: return std::make_unique<DecodedUCGABAR_SET2>();
    case 421: return std::make_unique<DecodedUSETMAXREG3>();
    case 422: return std::make_unique<DecodedUSETMAXREG2>();
    case 423: return std::make_unique<DecodedUSETSHMSZ2>();
    case 424: return std::make_unique<DecodedUGETNEXTWORKID3>();
    case 425: return std::make_unique<DecodedUMEMSETS5>();
    case 426: return std::make_unique<DecodedULEPC2>();
    case 427: return std::make_unique<DecodedMOV4_0>();
    case 428: return std::make_unique<DecodedMOV4_1>();
    case 429: return std::make_unique<DecodedIPA6>();
    case 430: return std::make_unique<DecodedBRA3_0>();
    case 431: return std::make_unique<DecodedBRA3_1>();
    case 432: return std::make_unique<DecodedJMP3_0>();
    case 433: return std::make_unique<DecodedJMP3_1>();
    case 434: return std::make_unique<DecodedSYNCS5_0>();
    case 435: return std::make_unique<DecodedSYNCS5_1>();
    case 436: return std::make_unique<DecodedSYNCS5_2>();
    case 437: return std::make_unique<DecodedLDCU8_0>();
    case 438: return std::make_unique<DecodedLDCU8_1>();
    case 439: return std::make_unique<DecodedSYNCS4_0>();
    case 440: return std::make_unique<DecodedSYNCS4_1>();
    case 441: return std::make_unique<DecodedSYNCS4_2>();
    case 442: return std::make_unique<DecodedUTMALDG3>();
    case 443: return std::make_unique<DecodedUTMALDG5>();
    case 444: return std::make_unique<DecodedUTMAPF3>();
    case 445: return std::make_unique<DecodedUTMAPF5>();
    case 446: return std::make_unique<DecodedUCGABARGET2>();
    case 447: return std::make_unique<DecodedUCGABAR_GET2>();
    case 448: return std::make_unique<DecodedELECT2>();
    case 449: return std::make_unique<DecodedLDSM4>();
    case 450: return std::make_unique<DecodedSTSM4>();
    case 451: return std::make_unique<DecodedUP2UR5>();
    case 452: return std::make_unique<DecodedUP2UR3>();
    case 453: return std::make_unique<DecodedUR2UP4>();
    case 454: return std::make_unique<DecodedULOP32I6>();
    case 455: return std::make_unique<DecodedULOP32I5>();
    case 456: return std::make_unique<DecodedUCLEA6>();
    case 457: return std::make_unique<DecodedUCLEA6_0>();
    case 458: return std::make_unique<DecodedBRXU3>();
    case 459: return std::make_unique<DecodedJMXU3>();
    case 460: return std::make_unique<DecodedLDG8>();
    case 461: return std::make_unique<DecodedLDG7_0>();
    case 462: return std::make_unique<DecodedLDG7_1>();
    case 463: return std::make_unique<DecodedSTG7>();
    case 464: return std::make_unique<DecodedSTG6>();
    case 465: return std::make_unique<DecodedLD6>();
    case 466: return std::make_unique<DecodedLD5>();
    case 467: return std::make_unique<DecodedLDG6>();
    case 468: return std::make_unique<DecodedLDL5>();
    case 469: return std::make_unique<DecodedLDL4>();
    case 470: return std::make_unique<DecodedLDS4>();
    case 471: return std::make_unique<DecodedST5>();
    case 472: return std::make_unique<DecodedST4>();
    case 473: return std::make_unique<DecodedSTG5>();
    case 474: return std::make_unique<DecodedSTG4>();
    case 475: return std::make_unique<DecodedSTL5>();
    case 476: return std::make_unique<DecodedSTL4>();
    case 477: return std::make_unique<DecodedSTS4>();
    case 478: return std::make_unique<DecodedATOM8>();
    case 479: return std::make_unique<DecodedREDS4>();
    case 480: return std::make_unique<DecodedREDG4>();
    case 481: return std::make_unique<DecodedREDG5>();
    case 482: return std::make_unique<DecodedATOMG7>();
    case 483: return std::make_unique<DecodedLDGMC4>();
    case 484: return std::make_unique<DecodedLDGMC5>();
    case 485: return std::make_unique<DecodedQSPC5>();
    case 486: return std::make_unique<DecodedLDCU5>();
    case 487: return std::make_unique<DecodedLDCU4>();
    case 488: return std::make_unique<DecodedARRIVES3>();
    case 489: return std::make_unique<DecodedSYNCS3>();
    case 490: return std::make_unique<DecodedUTMACCTL2>();
    case 491: return std::make_unique<DecodedUCGABARARV1>();
    case 492: return std::make_unique<DecodedUCGABAR_ARV1>();
    case 493: return std::make_unique<DecodedUSETSHMSZ1>();
    case 494: return std::make_unique<DecodedULEPC3>();
    case 495: return std::make_unique<DecodedTEX8>();
    case 496: return std::make_unique<DecodedTEX8_0>();
    case 497: return std::make_unique<DecodedTLD48>();
    case 498: return std::make_unique<DecodedTLD48_0>();
    case 499: return std::make_unique<DecodedTLD8>();
    case 500: return std::make_unique<DecodedTLD8_0>();
    case 501: return std::make_unique<DecodedTXD8>();
    case 502: return std::make_unique<DecodedTXD8_0>();
    case 503: return std::make_unique<DecodedFOOTPRINT6>();
    case 504: return std::make_unique<DecodedLDGSTS6_0>();
    case 505: return std::make_unique<DecodedLDGSTS6_1>();
    case 506: return std::make_unique<DecodedLDGSTS8>();
    case 507: return std::make_unique<DecodedSUQUERY7>();
    case 508: return std::make_unique<DecodedSUQUERY7_0>();
    case 509: return std::make_unique<DecodedSTAS4>();
    case 510: return std::make_unique<DecodedREDAS4>();
    case 511: return std::make_unique<DecodedUCGABARWAIT1>();
    case 512: return std::make_unique<DecodedUCGABAR_WAIT1>();
    case 513: return std::make_unique<DecodedHMMA9>();
    case 514: return std::make_unique<DecodedTLD49>();
    case 515: return std::make_unique<DecodedTLD49_0>();
    case 516: return std::make_unique<DecodedTLD49_1>();
    case 517: return std::make_unique<DecodedTLD9>();
    case 518: return std::make_unique<DecodedTLD9_0>();
    case 519: return std::make_unique<DecodedTLD9_1>();
    case 520: return std::make_unique<DecodedTMML7>();
    case 521: return std::make_unique<DecodedTXD9>();
    case 522: return std::make_unique<DecodedTXD9_0>();
    case 523: return std::make_unique<DecodedTXD9_1>();
    case 524: return std::make_unique<DecodedTXQ6>();
    case 525: return std::make_unique<DecodedFOOTPRINT7>();
    case 526: return std::make_unique<DecodedSUATOM7>();
    case 527: return std::make_unique<DecodedSUATOM7_0>();
    case 528: return std::make_unique<DecodedSULD6>();
    case 529: return std::make_unique<DecodedSULD6_0>();
    case 530: return std::make_unique<DecodedSUST5>();
    case 531: return std::make_unique<DecodedSUST5_0>();
    case 532: return std::make_unique<DecodedSURED5>();
    case 533: return std::make_unique<DecodedSURED5_0>();
    case 534: return std::make_unique<DecodedLDGSTS7>();
    case 535: return std::make_unique<DecodedVIMNMX35>();
    case 536: return std::make_unique<DecodedIADD6>();
    case 537: return std::make_unique<DecodedVABSDIFF5>();
    case 538: return std::make_unique<DecodedVABSDIFF45>();
    case 539: return std::make_unique<DecodedIMNMX4>();
    case 540: return std::make_unique<DecodedSCATTER6>();
    case 541: return std::make_unique<DecodedBITEXTRACT4>();
    case 542: return std::make_unique<DecodedGATHER7>();
    case 543: return std::make_unique<DecodedGENMETADATA6_0>();
    case 544: return std::make_unique<DecodedGENMETADATA6_1>();
    case 545: return std::make_unique<DecodedVIADDMNMX5>();
    case 546: return std::make_unique<DecodedVHMNMX5>();
    case 547: return std::make_unique<DecodedVIMNMX6>();
    case 548: return std::make_unique<DecodedFFMA24>();
    case 549: return std::make_unique<DecodedFMUL23>();
    case 550: return std::make_unique<DecodedFADD23>();
    case 551: return std::make_unique<DecodedFMNMX35>();
    case 552: return std::make_unique<DecodedQFMA44>();
    case 553: return std::make_unique<DecodedQMUL43>();
    case 554: return std::make_unique<DecodedQADD43>();
    case 555: return std::make_unique<DecodedCREDUX2>();
    case 556: return std::make_unique<DecodedSUATOM5>();
    case 557: return std::make_unique<DecodedSURED3>();
    case 558: return std::make_unique<DecodedVHMNMX6>();
    case 559: return std::make_unique<DecodedSULD4>();
    case 560: return std::make_unique<DecodedSUST3>();
    case 561: return std::make_unique<DecodedSUQUERY5>();
    case 562: return std::make_unique<DecodedUTCBAR1>();
    case 563: return std::make_unique<DecodedUMOV_643>();
    case 564: return std::make_unique<DecodedUSTGR4>();
    case 565: return std::make_unique<DecodedUREDGR4>();
    case 566: return std::make_unique<DecodedUTCATOMSWS5>();
    case 567: return std::make_unique<DecodedUTCBAR4>();
    case 568: return std::make_unique<DecodedUTCATOMSWS4>();
    case 569: return std::make_unique<DecodedUTCHMMA14_0>();
    case 570: return std::make_unique<DecodedUTCHMMA14_1>();
    case 571: return std::make_unique<DecodedUTCIMMA13_0>();
    case 572: return std::make_unique<DecodedUTCIMMA13_1>();
    case 573: return std::make_unique<DecodedUTCOMMA14_0>();
    case 574: return std::make_unique<DecodedUTCOMMA14_1>();
    case 575: return std::make_unique<DecodedUTCQMMA13_0>();
    case 576: return std::make_unique<DecodedUTCQMMA13_1>();
    case 577: return std::make_unique<DecodedUTCATOMSWS3>();
    case 578: return std::make_unique<DecodedUTCSTSWS2>();
    case 579: return std::make_unique<DecodedUTCLDSWS2>();
    case 580: return std::make_unique<DecodedUTCSHIFT4>();
    case 581: return std::make_unique<DecodedUTCCP6>();
    case 582: return std::make_unique<DecodedSTT5>();
    case 583: return std::make_unique<DecodedSTTM5>();
    case 584: return std::make_unique<DecodedLDT5>();
    case 585: return std::make_unique<DecodedLDTM5>();
    case 586: return std::make_unique<DecodedTEX7>();
    case 587: return std::make_unique<DecodedTLD47>();
    case 588: return std::make_unique<DecodedTLD7>();
    case 589: return std::make_unique<DecodedTXD7>();
    case 590: return std::make_unique<DecodedUTCMXQMMA14_0>();
    case 591: return std::make_unique<DecodedUTCMXQMMA14_1>();
    case 592: return std::make_unique<DecodedUTCQMMA14_0>();
    case 593: return std::make_unique<DecodedUTCQMMA14_1>();
    case 594: return std::make_unique<DecodedSPMETADATA6>();
    case 595: return std::make_unique<DecodedHFMA2_MMA4>();
    case 596: return std::make_unique<DecodedHFMA2_MMA5_0>();
    case 597: return std::make_unique<DecodedHFMA2_MMA5_1>();
    case 598: return std::make_unique<DecodedHFMA2_MMA5_2>();
    case 599: return std::make_unique<DecodedBMMA5>();
    case 600: return std::make_unique<DecodedHFMA2_MMA6_0>();
    case 601: return std::make_unique<DecodedHFMA2_MMA6_1>();
    case 602: return std::make_unique<DecodedRED3>();
    case 603: return std::make_unique<DecodedWARPGROUP0>();
    case 604: return std::make_unique<DecodedWARPGROUP2>();
    case 605: return std::make_unique<DecodedULDC5_0>();
    case 606: return std::make_unique<DecodedULDC5_1>();
    case 607: return std::make_unique<DecodedULDC5_2>();
    case 608: return std::make_unique<DecodedTEX10>();
    case 609: return std::make_unique<DecodedTLD410>();
    case 610: return std::make_unique<DecodedTLD10>();
    case 611: return std::make_unique<DecodedTMML8_0>();
    case 612: return std::make_unique<DecodedTMML8_1>();
    case 613: return std::make_unique<DecodedTMML9>();
    case 614: return std::make_unique<DecodedTXD10>();
    case 615: return std::make_unique<DecodedTXQ7_0>();
    case 616: return std::make_unique<DecodedTXQ7_1>();
    case 617: return std::make_unique<DecodedTXQ8>();
    case 618: return std::make_unique<DecodedFOOTPRINT8_0>();
    case 619: return std::make_unique<DecodedFOOTPRINT8_1>();
    case 620: return std::make_unique<DecodedFOOTPRINT9>();
    case 621: return std::make_unique<DecodedCCTLT2>();
    case 622: return std::make_unique<DecodedHGMMA7_0>();
    case 623: return std::make_unique<DecodedHGMMA7_1>();
    case 624: return std::make_unique<DecodedHGMMA9_0>();
    case 625: return std::make_unique<DecodedHGMMA9_1>();
    case 626: return std::make_unique<DecodedIGMMA7_0>();
    case 627: return std::make_unique<DecodedIGMMA7_1>();
    case 628: return std::make_unique<DecodedIGMMA9_0>();
    case 629: return std::make_unique<DecodedIGMMA9_1>();
    case 630: return std::make_unique<DecodedBGMMA7_0>();
    case 631: return std::make_unique<DecodedBGMMA7_1>();
    case 632: return std::make_unique<DecodedQGMMA7_0>();
    case 633: return std::make_unique<DecodedQGMMA7_1>();
    case 634: return std::make_unique<DecodedQGMMA9_0>();
    case 635: return std::make_unique<DecodedQGMMA9_1>();
    case 636: return std::make_unique<DecodedULDC4>();
    case 637: return std::make_unique<DecodedRED4>();
    case 638: return std::make_unique<DecodedRED5>();
    case 639: return std::make_unique<DecodedHGMMA6>();
    case 640: return std::make_unique<DecodedHGMMA8>();
    case 641: return std::make_unique<DecodedIGMMA6>();
    case 642: return std::make_unique<DecodedIGMMA8>();
    case 643: return std::make_unique<DecodedBGMMA6>();
    case 644: return std::make_unique<DecodedQGMMA6>();
    case 645: return std::make_unique<DecodedQGMMA8>();
    case 646: return std::make_unique<DecodedULDC6>();
    case 647: return std::make_unique<DecodedWARPGROUPSET1>();
    case 648: return std::make_unique<DecodedWARPGROUPSET2>();
    default: return nullptr;
    }
}

inline void fill_by_variant(std::uint32_t vi, const FillIn& in, void* storage) {
    if (vi >= isa::kNumVariants || !storage) return;
    const auto& mf = kShapeManifests[vi];
    auto fill = [&](OperandValue& op, unsigned pos) {
        const auto& role = mf.ops[pos];
        op.kind = static_cast<std::uint8_t>(role.kind);
        op.flags = in.flags(role.slot);
        operand_set_value(op, role.kind, in.value(role.slot));
    };
    switch (mf.group) {
    case 0: {
        auto& out = *static_cast<DecodedMOV2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.b, 1);
        out.size = static_cast<decltype(out.size)>(in.value("size"));
        out.nonconformity = static_cast<decltype(out.nonconformity)>(in.value("nonconformity"));
        break;
    }
    case 1: {
        auto& out = *static_cast<DecodedMOV3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.b, 1);
        fill(out.PixMaskU04, 2);
        break;
    }
    case 2: {
        auto& out = *static_cast<DecodedP2R4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Pr, 1);
        fill(out.Ra, 2);
        fill(out.b, 3);
        out.insert = static_cast<decltype(out.insert)>(in.value("insert"));
        break;
    }
    case 3: {
        auto& out = *static_cast<DecodedR2P3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.PR, 0);
        fill(out.Ra, 1);
        fill(out.b, 2);
        out.a_bsel = static_cast<decltype(out.a_bsel)>(in.value("a_bsel"));
        break;
    }
    case 4: {
        auto& out = *static_cast<DecodedSEL4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.b, 2);
        fill(out.Pp, 3);
        out.size = static_cast<decltype(out.size)>(in.value("size"));
        break;
    }
    case 5: {
        auto& out = *static_cast<DecodedFSEL4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.b, 2);
        fill(out.Pp, 3);
        out.ftz = static_cast<decltype(out.ftz)>(in.value("ftz"));
        break;
    }
    case 6: {
        auto& out = *static_cast<DecodedFMNMX4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.b, 2);
        fill(out.Pp, 3);
        out.ftz = static_cast<decltype(out.ftz)>(in.value("ftz"));
        out.nan = static_cast<decltype(out.nan)>(in.value("nan"));
        out.xorsign = static_cast<decltype(out.xorsign)>(in.value("xorsign"));
        break;
    }
    case 7: {
        auto& out = *static_cast<DecodedFMNMX5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Pu, 1);
        fill(out.Ra, 2);
        fill(out.b, 3);
        fill(out.Pp, 4);
        out.ftz = static_cast<decltype(out.ftz)>(in.value("ftz"));
        out.nan = static_cast<decltype(out.nan)>(in.value("nan"));
        out.xorsign = static_cast<decltype(out.xorsign)>(in.value("xorsign"));
        out.is_A = static_cast<decltype(out.is_A)>(in.value("is_A"));
        break;
    }
    case 8: {
        auto& out = *static_cast<DecodedFSET4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.b, 2);
        fill(out.Pp, 3);
        out.bf = static_cast<decltype(out.bf)>(in.value("bf"));
        out.fcomp = static_cast<decltype(out.fcomp)>(in.value("fcomp"));
        out.ftz = static_cast<decltype(out.ftz)>(in.value("ftz"));
        out.bop = static_cast<decltype(out.bop)>(in.value("bop"));
        break;
    }
    case 9: {
        auto& out = *static_cast<DecodedFSET3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.b, 2);
        out.bf = static_cast<decltype(out.bf)>(in.value("bf"));
        out.fcomp = static_cast<decltype(out.fcomp)>(in.value("fcomp"));
        out.ftz = static_cast<decltype(out.ftz)>(in.value("ftz"));
        break;
    }
    case 10: {
        auto& out = *static_cast<DecodedFSETP5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Pv, 1);
        fill(out.Ra, 2);
        fill(out.b, 3);
        fill(out.Pp, 4);
        out.fcomp = static_cast<decltype(out.fcomp)>(in.value("fcomp"));
        out.ftz = static_cast<decltype(out.ftz)>(in.value("ftz"));
        out.bop = static_cast<decltype(out.bop)>(in.value("bop"));
        break;
    }
    case 11: {
        auto& out = *static_cast<DecodedFSETP3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Ra, 1);
        fill(out.b, 2);
        out.fcomp = static_cast<decltype(out.fcomp)>(in.value("fcomp"));
        out.ftz = static_cast<decltype(out.ftz)>(in.value("ftz"));
        break;
    }
    case 12: {
        auto& out = *static_cast<DecodedISETP6*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Pv, 1);
        fill(out.Ra, 2);
        fill(out.b, 3);
        fill(out.Pp, 4);
        fill(out.Pr, 5);
        out.icmp = static_cast<decltype(out.icmp)>(in.value("icmp"));
        out.fmt = static_cast<decltype(out.fmt)>(in.value("fmt"));
        out.bop = static_cast<decltype(out.bop)>(in.value("bop"));
        out.ex = static_cast<decltype(out.ex)>(in.value("ex"));
        break;
    }
    case 13: {
        auto& out = *static_cast<DecodedISETP5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Pv, 1);
        fill(out.Ra, 2);
        fill(out.b, 3);
        fill(out.Pp, 4);
        out.icmp = static_cast<decltype(out.icmp)>(in.value("icmp"));
        out.fmt = static_cast<decltype(out.fmt)>(in.value("fmt"));
        out.bop = static_cast<decltype(out.bop)>(in.value("bop"));
        break;
    }
    case 14: {
        auto& out = *static_cast<DecodedISETP4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Ra, 1);
        fill(out.b, 2);
        fill(out.Pr, 3);
        out.icmp = static_cast<decltype(out.icmp)>(in.value("icmp"));
        out.fmt = static_cast<decltype(out.fmt)>(in.value("fmt"));
        out.ex = static_cast<decltype(out.ex)>(in.value("ex"));
        break;
    }
    case 15: {
        auto& out = *static_cast<DecodedISETP3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Ra, 1);
        fill(out.b, 2);
        out.icmp = static_cast<decltype(out.icmp)>(in.value("icmp"));
        out.fmt = static_cast<decltype(out.fmt)>(in.value("fmt"));
        break;
    }
    case 16: {
        auto& out = *static_cast<DecodedIADD36*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Pu, 1);
        fill(out.Pv, 2);
        fill(out.Ra, 3);
        fill(out.b, 4);
        fill(out.Rc, 5);
        break;
    }
    case 17: {
        auto& out = *static_cast<DecodedIADD38*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Pu, 1);
        fill(out.Pv, 2);
        fill(out.Ra, 3);
        fill(out.b, 4);
        fill(out.Rc, 5);
        fill(out.Pp, 6);
        fill(out.Pq, 7);
        out.X = static_cast<decltype(out.X)>(in.value("X"));
        break;
    }
    case 18: {
        auto& out = *static_cast<DecodedISCADD5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Pu, 1);
        fill(out.Ra, 2);
        fill(out.b, 3);
        fill(out.scaleU5, 4);
        break;
    }
    case 19: {
        auto& out = *static_cast<DecodedLEA6_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Pu, 1);
        fill(out.Ra, 2);
        fill(out.b, 3);
        fill(out.c, 4);
        fill(out.scaleU5, 5);
        out.hilo = static_cast<decltype(out.hilo)>(in.value("hilo"));
        break;
    }
    case 20: {
        auto& out = *static_cast<DecodedLEA6_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Pu, 1);
        fill(out.Ra, 2);
        fill(out.b, 3);
        fill(out.scaleU5, 4);
        fill(out.Pp, 5);
        out.hilo = static_cast<decltype(out.hilo)>(in.value("hilo"));
        out.X = static_cast<decltype(out.X)>(in.value("X"));
        out.sx32 = static_cast<decltype(out.sx32)>(in.value("sx32"));
        break;
    }
    case 21: {
        auto& out = *static_cast<DecodedLEA5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Pu, 1);
        fill(out.Ra, 2);
        fill(out.b, 3);
        fill(out.scaleU5, 4);
        out.hilo = static_cast<decltype(out.hilo)>(in.value("hilo"));
        out.sx32 = static_cast<decltype(out.sx32)>(in.value("sx32"));
        break;
    }
    case 22: {
        auto& out = *static_cast<DecodedLEA7*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Pu, 1);
        fill(out.Ra, 2);
        fill(out.b, 3);
        fill(out.c, 4);
        fill(out.scaleU5, 5);
        fill(out.Pp, 6);
        out.hilo = static_cast<decltype(out.hilo)>(in.value("hilo"));
        out.X = static_cast<decltype(out.X)>(in.value("X"));
        break;
    }
    case 23: {
        auto& out = *static_cast<DecodedLOP5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd, 1);
        fill(out.Ra, 2);
        fill(out.b, 3);
        fill(out.Pp, 4);
        out.lop = static_cast<decltype(out.lop)>(in.value("lop"));
        out.pop = static_cast<decltype(out.pop)>(in.value("pop"));
        break;
    }
    case 24: {
        auto& out = *static_cast<DecodedLOP4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd, 1);
        fill(out.Ra, 2);
        fill(out.b, 3);
        out.lop = static_cast<decltype(out.lop)>(in.value("lop"));
        break;
    }
    case 25: {
        auto& out = *static_cast<DecodedLOP37*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd, 1);
        fill(out.Ra, 2);
        fill(out.b, 3);
        fill(out.Rc, 4);
        fill(out.imm8, 5);
        fill(out.Pp, 6);
        out.lut = static_cast<decltype(out.lut)>(in.value("lut"));
        out.pop = static_cast<decltype(out.pop)>(in.value("pop"));
        break;
    }
    case 26: {
        auto& out = *static_cast<DecodedLOP36_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd, 1);
        fill(out.Ra, 2);
        fill(out.b, 3);
        fill(out.Rc, 4);
        fill(out.Pp, 5);
        out.lop = static_cast<decltype(out.lop)>(in.value("lop"));
        out.pop = static_cast<decltype(out.pop)>(in.value("pop"));
        break;
    }
    case 27: {
        auto& out = *static_cast<DecodedLOP36_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd, 1);
        fill(out.Ra, 2);
        fill(out.b, 3);
        fill(out.Rc, 4);
        fill(out.imm8, 5);
        out.lut = static_cast<decltype(out.lut)>(in.value("lut"));
        break;
    }
    case 28: {
        auto& out = *static_cast<DecodedLOP35*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd, 1);
        fill(out.Ra, 2);
        fill(out.b, 3);
        fill(out.Rc, 4);
        out.lop = static_cast<decltype(out.lop)>(in.value("lop"));
        break;
    }
    case 29: {
        auto& out = *static_cast<DecodedIABS2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.b, 1);
        break;
    }
    case 30: {
        auto& out = *static_cast<DecodedPRMT4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.b, 2);
        fill(out.c, 3);
        out.pmode = static_cast<decltype(out.pmode)>(in.value("pmode"));
        break;
    }
    case 31: {
        auto& out = *static_cast<DecodedIMNMX7*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Pv, 1);
        fill(out.Rd, 2);
        fill(out.Ra, 3);
        fill(out.b, 4);
        fill(out.Pp, 5);
        fill(out.Pq, 6);
        out.fmt = static_cast<decltype(out.fmt)>(in.value("fmt"));
        break;
    }
    case 32: {
        auto& out = *static_cast<DecodedIMNMX6*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Pv, 1);
        fill(out.Rd, 2);
        fill(out.Ra, 3);
        fill(out.b, 4);
        fill(out.Pp, 5);
        out.fmt = static_cast<decltype(out.fmt)>(in.value("fmt"));
        break;
    }
    case 33: {
        auto& out = *static_cast<DecodedSHF4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.b, 2);
        fill(out.c, 3);
        out.dir = static_cast<decltype(out.dir)>(in.value("dir"));
        out.cw = static_cast<decltype(out.cw)>(in.value("cw"));
        out.fmt = static_cast<decltype(out.fmt)>(in.value("fmt"));
        out.hilo = static_cast<decltype(out.hilo)>(in.value("hilo"));
        out.xor_ = static_cast<decltype(out.xor_)>(in.value("xor"));
        break;
    }
    case 34: {
        auto& out = *static_cast<DecodedSHL3_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Sa, 1);
        fill(out.Rb, 2);
        out.cw = static_cast<decltype(out.cw)>(in.value("cw"));
        break;
    }
    case 35: {
        auto& out = *static_cast<DecodedSHL3_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.b, 2);
        out.cw = static_cast<decltype(out.cw)>(in.value("cw"));
        break;
    }
    case 36: {
        auto& out = *static_cast<DecodedSHR3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.b, 2);
        out.cw = static_cast<decltype(out.cw)>(in.value("cw"));
        out.fmt = static_cast<decltype(out.fmt)>(in.value("fmt"));
        break;
    }
    case 37: {
        auto& out = *static_cast<DecodedSGXT3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.b, 2);
        out.cw = static_cast<decltype(out.cw)>(in.value("cw"));
        out.fmt = static_cast<decltype(out.fmt)>(in.value("fmt"));
        break;
    }
    case 38: {
        auto& out = *static_cast<DecodedBMSK3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.b, 2);
        out.cw = static_cast<decltype(out.cw)>(in.value("cw"));
        break;
    }
    case 39: {
        auto& out = *static_cast<DecodedPLOP35_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Pp, 1);
        fill(out.Pq, 2);
        fill(out.Pr, 3);
        fill(out.uimm8, 4);
        out.lut = static_cast<decltype(out.lut)>(in.value("lut"));
        break;
    }
    case 40: {
        auto& out = *static_cast<DecodedPLOP35_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Pp, 1);
        fill(out.Pq, 2);
        fill(out.UPr, 3);
        fill(out.uimm8, 4);
        out.lut = static_cast<decltype(out.lut)>(in.value("lut"));
        break;
    }
    case 41: {
        auto& out = *static_cast<DecodedPLOP35_2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Pp, 1);
        fill(out.b, 2);
        fill(out.Pr, 3);
        fill(out.uimm8, 4);
        out.lut = static_cast<decltype(out.lut)>(in.value("lut"));
        out.sign_b = static_cast<decltype(out.sign_b)>(in.value("sign_b"));
        out.sign = static_cast<decltype(out.sign)>(in.value("sign"));
        break;
    }
    case 42: {
        auto& out = *static_cast<DecodedPLOP35_3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Pp, 1);
        fill(out.b, 2);
        fill(out.Rc, 3);
        fill(out.uimm8, 4);
        out.lut = static_cast<decltype(out.lut)>(in.value("lut"));
        out.sign_b = static_cast<decltype(out.sign_b)>(in.value("sign_b"));
        out.sign_c = static_cast<decltype(out.sign_c)>(in.value("sign_c"));
        out.sign = static_cast<decltype(out.sign)>(in.value("sign"));
        break;
    }
    case 43: {
        auto& out = *static_cast<DecodedPLOP35_4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Ra, 1);
        fill(out.b, 2);
        fill(out.Rc, 3);
        fill(out.uimm8, 4);
        out.lut = static_cast<decltype(out.lut)>(in.value("lut"));
        out.sign_a = static_cast<decltype(out.sign_a)>(in.value("sign_a"));
        out.sign_b = static_cast<decltype(out.sign_b)>(in.value("sign_b"));
        out.sign_c = static_cast<decltype(out.sign_c)>(in.value("sign_c"));
        out.sign = static_cast<decltype(out.sign)>(in.value("sign"));
        break;
    }
    case 44: {
        auto& out = *static_cast<DecodedPLOP37_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Pv, 1);
        fill(out.Pp, 2);
        fill(out.Pq, 3);
        fill(out.Pr, 4);
        fill(out.uimm8, 5);
        fill(out.vimm8, 6);
        out.lut = static_cast<decltype(out.lut)>(in.value("lut"));
        break;
    }
    case 45: {
        auto& out = *static_cast<DecodedPLOP37_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Pv, 1);
        fill(out.Pp, 2);
        fill(out.Pq, 3);
        fill(out.UPr, 4);
        fill(out.uimm8, 5);
        fill(out.vimm8, 6);
        out.lut = static_cast<decltype(out.lut)>(in.value("lut"));
        break;
    }
    case 46: {
        auto& out = *static_cast<DecodedPLOP37_2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Pv, 1);
        fill(out.Pp, 2);
        fill(out.b, 3);
        fill(out.Pr, 4);
        fill(out.uimm8, 5);
        fill(out.vimm8, 6);
        out.lut = static_cast<decltype(out.lut)>(in.value("lut"));
        out.sign_b = static_cast<decltype(out.sign_b)>(in.value("sign_b"));
        out.sign = static_cast<decltype(out.sign)>(in.value("sign"));
        break;
    }
    case 47: {
        auto& out = *static_cast<DecodedPLOP37_3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Pv, 1);
        fill(out.Pp, 2);
        fill(out.b, 3);
        fill(out.Rc, 4);
        fill(out.uimm8, 5);
        fill(out.vimm8, 6);
        out.lut = static_cast<decltype(out.lut)>(in.value("lut"));
        out.sign_b = static_cast<decltype(out.sign_b)>(in.value("sign_b"));
        out.sign_c = static_cast<decltype(out.sign_c)>(in.value("sign_c"));
        out.sign = static_cast<decltype(out.sign)>(in.value("sign"));
        break;
    }
    case 48: {
        auto& out = *static_cast<DecodedPLOP37_4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Pv, 1);
        fill(out.Ra, 2);
        fill(out.b, 3);
        fill(out.Rc, 4);
        fill(out.uimm8, 5);
        fill(out.vimm8, 6);
        out.lut = static_cast<decltype(out.lut)>(in.value("lut"));
        out.sign_a = static_cast<decltype(out.sign_a)>(in.value("sign_a"));
        out.sign_b = static_cast<decltype(out.sign_b)>(in.value("sign_b"));
        out.sign_c = static_cast<decltype(out.sign_c)>(in.value("sign_c"));
        out.sign = static_cast<decltype(out.sign)>(in.value("sign"));
        break;
    }
    case 49: {
        auto& out = *static_cast<DecodedFMUL3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.b, 2);
        out.fmz = static_cast<decltype(out.fmz)>(in.value("fmz"));
        out.scale = static_cast<decltype(out.scale)>(in.value("scale"));
        out.rnd = static_cast<decltype(out.rnd)>(in.value("rnd"));
        out.sat = static_cast<decltype(out.sat)>(in.value("sat"));
        break;
    }
    case 50: {
        auto& out = *static_cast<DecodedFADD3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.c, 2);
        out.ftz = static_cast<decltype(out.ftz)>(in.value("ftz"));
        out.rnd = static_cast<decltype(out.rnd)>(in.value("rnd"));
        out.sat = static_cast<decltype(out.sat)>(in.value("sat"));
        break;
    }
    case 51: {
        auto& out = *static_cast<DecodedFHADD3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.c, 2);
        out.mode16 = static_cast<decltype(out.mode16)>(in.value("mode16"));
        out.rnd = static_cast<decltype(out.rnd)>(in.value("rnd"));
        out.sat = static_cast<decltype(out.sat)>(in.value("sat"));
        out.extract_a = static_cast<decltype(out.extract_a)>(in.value("extract_a"));
        break;
    }
    case 52: {
        auto& out = *static_cast<DecodedFFMA4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.b, 2);
        fill(out.c, 3);
        out.fmz = static_cast<decltype(out.fmz)>(in.value("fmz"));
        out.rnd = static_cast<decltype(out.rnd)>(in.value("rnd"));
        out.sat = static_cast<decltype(out.sat)>(in.value("sat"));
        break;
    }
    case 53: {
        auto& out = *static_cast<DecodedFHFMA4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.b, 2);
        fill(out.c, 3);
        out.mode16 = static_cast<decltype(out.mode16)>(in.value("mode16"));
        out.rnd = static_cast<decltype(out.rnd)>(in.value("rnd"));
        out.sat = static_cast<decltype(out.sat)>(in.value("sat"));
        out.extract_a = static_cast<decltype(out.extract_a)>(in.value("extract_a"));
        out.extract_b = static_cast<decltype(out.extract_b)>(in.value("extract_b"));
        break;
    }
    case 54: {
        auto& out = *static_cast<DecodedIMAD4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.b, 2);
        fill(out.c, 3);
        out.wide = static_cast<decltype(out.wide)>(in.value("wide"));
        out.fmt = static_cast<decltype(out.fmt)>(in.value("fmt"));
        out.pseudo_opcode = static_cast<decltype(out.pseudo_opcode)>(in.value("pseudo_opcode"));
        break;
    }
    case 55: {
        auto& out = *static_cast<DecodedIMAD5_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Pu, 1);
        fill(out.Ra, 2);
        fill(out.b, 3);
        fill(out.c, 4);
        out.wide = static_cast<decltype(out.wide)>(in.value("wide"));
        out.fmt = static_cast<decltype(out.fmt)>(in.value("fmt"));
        out.pseudo_opcode = static_cast<decltype(out.pseudo_opcode)>(in.value("pseudo_opcode"));
        break;
    }
    case 56: {
        auto& out = *static_cast<DecodedIMAD5_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Sb, 2);
        fill(out.Rc, 3);
        fill(out.GetPseudoOpRIR, 4);
        out.wide = static_cast<decltype(out.wide)>(in.value("wide"));
        out.pseudo_opcode = static_cast<decltype(out.pseudo_opcode)>(in.value("pseudo_opcode"));
        out.fmt = static_cast<decltype(out.fmt)>(in.value("fmt"));
        break;
    }
    case 57: {
        auto& out = *static_cast<DecodedIMAD5_2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Rb, 2);
        fill(out.Sc, 3);
        fill(out.GetPseudoOpRRI, 4);
        out.wide = static_cast<decltype(out.wide)>(in.value("wide"));
        out.pseudo_opcode = static_cast<decltype(out.pseudo_opcode)>(in.value("pseudo_opcode"));
        out.fmt = static_cast<decltype(out.fmt)>(in.value("fmt"));
        break;
    }
    case 58: {
        auto& out = *static_cast<DecodedIMAD5_3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Rb, 2);
        fill(out.Rc, 3);
        fill(out.GetPseudoOpRRR, 4);
        out.wide = static_cast<decltype(out.wide)>(in.value("wide"));
        out.pseudo_opcode = static_cast<decltype(out.pseudo_opcode)>(in.value("pseudo_opcode"));
        out.fmt = static_cast<decltype(out.fmt)>(in.value("fmt"));
        break;
    }
    case 59: {
        auto& out = *static_cast<DecodedIMAD5_4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.b, 2);
        fill(out.c, 3);
        fill(out.Pp, 4);
        out.wide = static_cast<decltype(out.wide)>(in.value("wide"));
        out.fmt = static_cast<decltype(out.fmt)>(in.value("fmt"));
        out.X = static_cast<decltype(out.X)>(in.value("X"));
        out.pseudo_opcode = static_cast<decltype(out.pseudo_opcode)>(in.value("pseudo_opcode"));
        break;
    }
    case 60: {
        auto& out = *static_cast<DecodedIMAD5_5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Sb, 2);
        fill(out.Rc, 3);
        fill(out.GetPseudoOpRCR, 4);
        out.wide = static_cast<decltype(out.wide)>(in.value("wide"));
        out.pseudo_opcode = static_cast<decltype(out.pseudo_opcode)>(in.value("pseudo_opcode"));
        out.fmt = static_cast<decltype(out.fmt)>(in.value("fmt"));
        break;
    }
    case 61: {
        auto& out = *static_cast<DecodedIMAD5_6*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Rb, 2);
        fill(out.Sc, 3);
        fill(out.GetPseudoOpRRC, 4);
        out.wide = static_cast<decltype(out.wide)>(in.value("wide"));
        out.pseudo_opcode = static_cast<decltype(out.pseudo_opcode)>(in.value("pseudo_opcode"));
        out.fmt = static_cast<decltype(out.fmt)>(in.value("fmt"));
        break;
    }
    case 62: {
        auto& out = *static_cast<DecodedIMUL3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.b, 2);
        out.wide = static_cast<decltype(out.wide)>(in.value("wide"));
        out.fmt = static_cast<decltype(out.fmt)>(in.value("fmt"));
        break;
    }
    case 63: {
        auto& out = *static_cast<DecodedIMAD6*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Pu, 1);
        fill(out.Ra, 2);
        fill(out.b, 3);
        fill(out.c, 4);
        fill(out.Pp, 5);
        out.wide = static_cast<decltype(out.wide)>(in.value("wide"));
        out.fmt = static_cast<decltype(out.fmt)>(in.value("fmt"));
        out.X = static_cast<decltype(out.X)>(in.value("X"));
        out.pseudo_opcode = static_cast<decltype(out.pseudo_opcode)>(in.value("pseudo_opcode"));
        break;
    }
    case 64: {
        auto& out = *static_cast<DecodedIMUL4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Pu, 1);
        fill(out.Ra, 2);
        fill(out.b, 3);
        out.wide = static_cast<decltype(out.wide)>(in.value("wide"));
        out.fmt = static_cast<decltype(out.fmt)>(in.value("fmt"));
        break;
    }
    case 65: {
        auto& out = *static_cast<DecodedIMUL4_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.b, 2);
        fill(out.c, 3);
        out.wide = static_cast<decltype(out.wide)>(in.value("wide"));
        out.xor_ = static_cast<decltype(out.xor_)>(in.value("xor"));
        out.fmt = static_cast<decltype(out.fmt)>(in.value("fmt"));
        break;
    }
    case 66: {
        auto& out = *static_cast<DecodedIDP4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.b, 2);
        fill(out.Rc, 3);
        out.mode = static_cast<decltype(out.mode)>(in.value("mode"));
        out.SrcAFmt = static_cast<decltype(out.SrcAFmt)>(in.value("SrcAFmt"));
        out.SrcBFmt = static_cast<decltype(out.SrcBFmt)>(in.value("SrcBFmt"));
        break;
    }
    case 67: {
        auto& out = *static_cast<DecodedIDP4A4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.b, 2);
        fill(out.Rc, 3);
        out.SrcAFmt = static_cast<decltype(out.SrcAFmt)>(in.value("SrcAFmt"));
        out.SrcBFmt = static_cast<decltype(out.SrcBFmt)>(in.value("SrcBFmt"));
        break;
    }
    case 68: {
        auto& out = *static_cast<DecodedDMUL3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.b, 2);
        out.rnd = static_cast<decltype(out.rnd)>(in.value("rnd"));
        break;
    }
    case 69: {
        auto& out = *static_cast<DecodedDADD3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.c, 2);
        out.rnd = static_cast<decltype(out.rnd)>(in.value("rnd"));
        break;
    }
    case 70: {
        auto& out = *static_cast<DecodedDSETP5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Pv, 1);
        fill(out.Ra, 2);
        fill(out.c, 3);
        fill(out.Pp, 4);
        out.test = static_cast<decltype(out.test)>(in.value("test"));
        out.bop = static_cast<decltype(out.bop)>(in.value("bop"));
        break;
    }
    case 71: {
        auto& out = *static_cast<DecodedDSETP3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Ra, 1);
        fill(out.c, 2);
        out.test = static_cast<decltype(out.test)>(in.value("test"));
        break;
    }
    case 72: {
        auto& out = *static_cast<DecodedDFMA4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.b, 2);
        fill(out.c, 3);
        out.rnd = static_cast<decltype(out.rnd)>(in.value("rnd"));
        break;
    }
    case 73: {
        auto& out = *static_cast<DecodedCLMAD4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.b, 2);
        fill(out.c, 3);
        out.hilo = static_cast<decltype(out.hilo)>(in.value("hilo"));
        break;
    }
    case 74: {
        auto& out = *static_cast<DecodedHADD23*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.c, 2);
        out.ofmt = static_cast<decltype(out.ofmt)>(in.value("ofmt"));
        out.ftz = static_cast<decltype(out.ftz)>(in.value("ftz"));
        out.sat = static_cast<decltype(out.sat)>(in.value("sat"));
        out.iswzA = static_cast<decltype(out.iswzA)>(in.value("iswzA"));
        out.iswzB_as_C = static_cast<decltype(out.iswzB_as_C)>(in.value("iswzB_as_C"));
        out.iswzB = static_cast<decltype(out.iswzB)>(in.value("iswzB"));
        break;
    }
    case 75: {
        auto& out = *static_cast<DecodedHFMA24*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.b, 2);
        fill(out.c, 3);
        out.ofmt = static_cast<decltype(out.ofmt)>(in.value("ofmt"));
        out.fmz = static_cast<decltype(out.fmz)>(in.value("fmz"));
        out.satrelu = static_cast<decltype(out.satrelu)>(in.value("satrelu"));
        out.iswzA = static_cast<decltype(out.iswzA)>(in.value("iswzA"));
        out.iswzB = static_cast<decltype(out.iswzB)>(in.value("iswzB"));
        out.iswzC = static_cast<decltype(out.iswzC)>(in.value("iswzC"));
        out.MMA = static_cast<decltype(out.MMA)>(in.value("MMA"));
        out.iswzA_forced_H1_H0 = static_cast<decltype(out.iswzA_forced_H1_H0)>(in.value("iswzA_forced_H1_H0"));
        out.iswzB_forced_H1_H0 = static_cast<decltype(out.iswzB_forced_H1_H0)>(in.value("iswzB_forced_H1_H0"));
        out.iswzC_forced_H1_H0 = static_cast<decltype(out.iswzC_forced_H1_H0)>(in.value("iswzC_forced_H1_H0"));
        out.iswzC_as_B = static_cast<decltype(out.iswzC_as_B)>(in.value("iswzC_as_B"));
        out.iswzB_as_C = static_cast<decltype(out.iswzB_as_C)>(in.value("iswzB_as_C"));
        out.iswzC_as_B_forced_H1_H0 = static_cast<decltype(out.iswzC_as_B_forced_H1_H0)>(in.value("iswzC_as_B_forced_H1_H0"));
        out.iswzB_as_C_forced_H1_H0 = static_cast<decltype(out.iswzB_as_C_forced_H1_H0)>(in.value("iswzB_as_C_forced_H1_H0"));
        break;
    }
    case 76: {
        auto& out = *static_cast<DecodedHFMA25_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Sb, 2);
        fill(out.Sb1, 3);
        fill(out.Rc, 4);
        out.ofmt = static_cast<decltype(out.ofmt)>(in.value("ofmt"));
        out.fmz = static_cast<decltype(out.fmz)>(in.value("fmz"));
        out.satrelu = static_cast<decltype(out.satrelu)>(in.value("satrelu"));
        out.iswzA = static_cast<decltype(out.iswzA)>(in.value("iswzA"));
        out.iswzC = static_cast<decltype(out.iswzC)>(in.value("iswzC"));
        out.MMA = static_cast<decltype(out.MMA)>(in.value("MMA"));
        out.iswzA_forced_H1_H0 = static_cast<decltype(out.iswzA_forced_H1_H0)>(in.value("iswzA_forced_H1_H0"));
        out.iswzC_forced_H1_H0 = static_cast<decltype(out.iswzC_forced_H1_H0)>(in.value("iswzC_forced_H1_H0"));
        break;
    }
    case 77: {
        auto& out = *static_cast<DecodedHFMA25_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.b, 2);
        fill(out.c, 3);
        fill(out.Pp, 4);
        out.MMA = static_cast<decltype(out.MMA)>(in.value("MMA"));
        out.ofmt = static_cast<decltype(out.ofmt)>(in.value("ofmt"));
        out.fmz = static_cast<decltype(out.fmz)>(in.value("fmz"));
        out.satrelu = static_cast<decltype(out.satrelu)>(in.value("satrelu"));
        out.iswzA_forced_H1_H0 = static_cast<decltype(out.iswzA_forced_H1_H0)>(in.value("iswzA_forced_H1_H0"));
        out.iswzB_forced_H1_H0 = static_cast<decltype(out.iswzB_forced_H1_H0)>(in.value("iswzB_forced_H1_H0"));
        out.iswzC_forced_H1_H0 = static_cast<decltype(out.iswzC_forced_H1_H0)>(in.value("iswzC_forced_H1_H0"));
        out.iswzA = static_cast<decltype(out.iswzA)>(in.value("iswzA"));
        out.iswzB = static_cast<decltype(out.iswzB)>(in.value("iswzB"));
        out.iswzC = static_cast<decltype(out.iswzC)>(in.value("iswzC"));
        out.iswzC_as_B_forced_H1_H0 = static_cast<decltype(out.iswzC_as_B_forced_H1_H0)>(in.value("iswzC_as_B_forced_H1_H0"));
        out.iswzB_as_C_forced_H1_H0 = static_cast<decltype(out.iswzB_as_C_forced_H1_H0)>(in.value("iswzB_as_C_forced_H1_H0"));
        out.iswzC_as_B = static_cast<decltype(out.iswzC_as_B)>(in.value("iswzC_as_B"));
        out.iswzB_as_C = static_cast<decltype(out.iswzB_as_C)>(in.value("iswzB_as_C"));
        break;
    }
    case 78: {
        auto& out = *static_cast<DecodedHFMA25_2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Rb, 2);
        fill(out.Sc, 3);
        fill(out.Sc1, 4);
        out.ofmt = static_cast<decltype(out.ofmt)>(in.value("ofmt"));
        out.fmz = static_cast<decltype(out.fmz)>(in.value("fmz"));
        out.satrelu = static_cast<decltype(out.satrelu)>(in.value("satrelu"));
        out.iswzA = static_cast<decltype(out.iswzA)>(in.value("iswzA"));
        out.iswzC_as_B = static_cast<decltype(out.iswzC_as_B)>(in.value("iswzC_as_B"));
        out.MMA = static_cast<decltype(out.MMA)>(in.value("MMA"));
        out.iswzA_forced_H1_H0 = static_cast<decltype(out.iswzA_forced_H1_H0)>(in.value("iswzA_forced_H1_H0"));
        out.iswzC_as_B_forced_H1_H0 = static_cast<decltype(out.iswzC_as_B_forced_H1_H0)>(in.value("iswzC_as_B_forced_H1_H0"));
        break;
    }
    case 79: {
        auto& out = *static_cast<DecodedHMUL23*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.b, 2);
        out.ofmt = static_cast<decltype(out.ofmt)>(in.value("ofmt"));
        out.fmz = static_cast<decltype(out.fmz)>(in.value("fmz"));
        out.sat = static_cast<decltype(out.sat)>(in.value("sat"));
        out.iswzA = static_cast<decltype(out.iswzA)>(in.value("iswzA"));
        out.iswzB = static_cast<decltype(out.iswzB)>(in.value("iswzB"));
        break;
    }
    case 80: {
        auto& out = *static_cast<DecodedHSET24_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.c, 2);
        fill(out.Pp, 3);
        out.ofmt = static_cast<decltype(out.ofmt)>(in.value("ofmt"));
        out.bval = static_cast<decltype(out.bval)>(in.value("bval"));
        out.cmp = static_cast<decltype(out.cmp)>(in.value("cmp"));
        out.ftz = static_cast<decltype(out.ftz)>(in.value("ftz"));
        out.bop = static_cast<decltype(out.bop)>(in.value("bop"));
        out.iswzA = static_cast<decltype(out.iswzA)>(in.value("iswzA"));
        out.iswzB_as_C = static_cast<decltype(out.iswzB_as_C)>(in.value("iswzB_as_C"));
        out.iswzB = static_cast<decltype(out.iswzB)>(in.value("iswzB"));
        break;
    }
    case 81: {
        auto& out = *static_cast<DecodedHSET24_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Sc, 2);
        fill(out.Sc1, 3);
        out.ofmt = static_cast<decltype(out.ofmt)>(in.value("ofmt"));
        out.bval = static_cast<decltype(out.bval)>(in.value("bval"));
        out.cmp = static_cast<decltype(out.cmp)>(in.value("cmp"));
        out.ftz = static_cast<decltype(out.ftz)>(in.value("ftz"));
        out.iswzA = static_cast<decltype(out.iswzA)>(in.value("iswzA"));
        break;
    }
    case 82: {
        auto& out = *static_cast<DecodedHSET23*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.c, 2);
        out.ofmt = static_cast<decltype(out.ofmt)>(in.value("ofmt"));
        out.bval = static_cast<decltype(out.bval)>(in.value("bval"));
        out.cmp = static_cast<decltype(out.cmp)>(in.value("cmp"));
        out.ftz = static_cast<decltype(out.ftz)>(in.value("ftz"));
        out.iswzA = static_cast<decltype(out.iswzA)>(in.value("iswzA"));
        out.iswzB_as_C = static_cast<decltype(out.iswzB_as_C)>(in.value("iswzB_as_C"));
        out.iswzB = static_cast<decltype(out.iswzB)>(in.value("iswzB"));
        break;
    }
    case 83: {
        auto& out = *static_cast<DecodedHSETP25_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Pv, 1);
        fill(out.Ra, 2);
        fill(out.c, 3);
        fill(out.Pp, 4);
        out.ofmt = static_cast<decltype(out.ofmt)>(in.value("ofmt"));
        out.cmp = static_cast<decltype(out.cmp)>(in.value("cmp"));
        out.h_and = static_cast<decltype(out.h_and)>(in.value("h_and"));
        out.ftz = static_cast<decltype(out.ftz)>(in.value("ftz"));
        out.bop = static_cast<decltype(out.bop)>(in.value("bop"));
        out.iswzA = static_cast<decltype(out.iswzA)>(in.value("iswzA"));
        out.iswzB_as_C = static_cast<decltype(out.iswzB_as_C)>(in.value("iswzB_as_C"));
        out.iswzB = static_cast<decltype(out.iswzB)>(in.value("iswzB"));
        break;
    }
    case 84: {
        auto& out = *static_cast<DecodedHSETP25_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Pv, 1);
        fill(out.Ra, 2);
        fill(out.Sc, 3);
        fill(out.Sc1, 4);
        out.ofmt = static_cast<decltype(out.ofmt)>(in.value("ofmt"));
        out.cmp = static_cast<decltype(out.cmp)>(in.value("cmp"));
        out.h_and = static_cast<decltype(out.h_and)>(in.value("h_and"));
        out.ftz = static_cast<decltype(out.ftz)>(in.value("ftz"));
        out.iswzA = static_cast<decltype(out.iswzA)>(in.value("iswzA"));
        break;
    }
    case 85: {
        auto& out = *static_cast<DecodedHSETP24*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Pv, 1);
        fill(out.Ra, 2);
        fill(out.c, 3);
        out.ofmt = static_cast<decltype(out.ofmt)>(in.value("ofmt"));
        out.cmp = static_cast<decltype(out.cmp)>(in.value("cmp"));
        out.h_and = static_cast<decltype(out.h_and)>(in.value("h_and"));
        out.ftz = static_cast<decltype(out.ftz)>(in.value("ftz"));
        out.iswzA = static_cast<decltype(out.iswzA)>(in.value("iswzA"));
        out.iswzB_as_C = static_cast<decltype(out.iswzB_as_C)>(in.value("iswzB_as_C"));
        out.iswzB = static_cast<decltype(out.iswzB)>(in.value("iswzB"));
        break;
    }
    case 86: {
        auto& out = *static_cast<DecodedIADD4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Pu, 1);
        fill(out.Ra, 2);
        fill(out.b, 3);
        out.size = static_cast<decltype(out.size)>(in.value("size"));
        break;
    }
    case 87: {
        auto& out = *static_cast<DecodedIADD5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Pu, 1);
        fill(out.Ra, 2);
        fill(out.b, 3);
        fill(out.Pp, 4);
        out.size = static_cast<decltype(out.size)>(in.value("size"));
        out.X = static_cast<decltype(out.X)>(in.value("X"));
        break;
    }
    case 88: {
        auto& out = *static_cast<DecodedIADD5_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Pu, 1);
        fill(out.Ra, 2);
        fill(out.b, 3);
        fill(out.Rc, 4);
        out.xor_ = static_cast<decltype(out.xor_)>(in.value("xor"));
        break;
    }
    case 89: {
        auto& out = *static_cast<DecodedVIADD3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.b, 2);
        out.fmt = static_cast<decltype(out.fmt)>(in.value("fmt"));
        out.isat = static_cast<decltype(out.isat)>(in.value("isat"));
        break;
    }
    case 90: {
        auto& out = *static_cast<DecodedIMMA5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Rb, 2);
        fill(out.Rc, 3);
        fill(out.UPp, 4);
        out.size = static_cast<decltype(out.size)>(in.value("size"));
        out.srcFmtA = static_cast<decltype(out.srcFmtA)>(in.value("srcFmtA"));
        out.srcFmtB = static_cast<decltype(out.srcFmtB)>(in.value("srcFmtB"));
        out.SAT_ = static_cast<decltype(out.SAT_)>(in.value("SAT"));
        out.row_A = static_cast<decltype(out.row_A)>(in.value("row_A"));
        out.col_B = static_cast<decltype(out.col_B)>(in.value("col_B"));
        break;
    }
    case 91: {
        auto& out = *static_cast<DecodedIMMA7*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Rb, 2);
        fill(out.Rc, 3);
        fill(out.UPp, 4);
        fill(out.Re, 5);
        fill(out.id, 6);
        out.sp = static_cast<decltype(out.sp)>(in.value("sp"));
        out.spformat = static_cast<decltype(out.spformat)>(in.value("spformat"));
        out.size = static_cast<decltype(out.size)>(in.value("size"));
        out.srcFmtA = static_cast<decltype(out.srcFmtA)>(in.value("srcFmtA"));
        out.srcFmtB = static_cast<decltype(out.srcFmtB)>(in.value("srcFmtB"));
        out.SAT_ = static_cast<decltype(out.SAT_)>(in.value("SAT"));
        out.row_A = static_cast<decltype(out.row_A)>(in.value("row_A"));
        out.col_B = static_cast<decltype(out.col_B)>(in.value("col_B"));
        out.reuse_src_e = static_cast<decltype(out.reuse_src_e)>(in.value("reuse_src_e"));
        break;
    }
    case 92: {
        auto& out = *static_cast<DecodedI2I2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.b, 1);
        out.dstfmt = static_cast<decltype(out.dstfmt)>(in.value("dstfmt"));
        out.srcfmt = static_cast<decltype(out.srcfmt)>(in.value("srcfmt"));
        out.SAT = static_cast<decltype(out.SAT)>(in.value("SAT"));
        break;
    }
    case 93: {
        auto& out = *static_cast<DecodedI2IP4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.b, 2);
        fill(out.Rc, 3);
        out.dstfmt = static_cast<decltype(out.dstfmt)>(in.value("dstfmt"));
        out.srcfmt = static_cast<decltype(out.srcfmt)>(in.value("srcfmt"));
        out.satrelu = static_cast<decltype(out.satrelu)>(in.value("satrelu"));
        out.extract_limited = static_cast<decltype(out.extract_limited)>(in.value("extract_limited"));
        break;
    }
    case 94: {
        auto& out = *static_cast<DecodedMOVM2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.mode = static_cast<decltype(out.mode)>(in.value("mode"));
        break;
    }
    case 95: {
        auto& out = *static_cast<DecodedHMMA7_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Rb, 2);
        fill(out.Rc, 3);
        fill(out.UPp, 4);
        fill(out.Re, 5);
        fill(out.id, 6);
        out.sp = static_cast<decltype(out.sp)>(in.value("sp"));
        out.spformat = static_cast<decltype(out.spformat)>(in.value("spformat"));
        out.size = static_cast<decltype(out.size)>(in.value("size"));
        out.dstfmt = static_cast<decltype(out.dstfmt)>(in.value("dstfmt"));
        out.srcfmt = static_cast<decltype(out.srcfmt)>(in.value("srcfmt"));
        out.reuse_src_e = static_cast<decltype(out.reuse_src_e)>(in.value("reuse_src_e"));
        break;
    }
    case 96: {
        auto& out = *static_cast<DecodedHMMA7_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.indexURd, 0);
        fill(out.URd, 1);
        fill(out.Ra, 2);
        fill(out.Rb, 3);
        fill(out.indexURc, 4);
        fill(out.URc, 5);
        fill(out.UPp, 6);
        out.size = static_cast<decltype(out.size)>(in.value("size"));
        out.dstfmt = static_cast<decltype(out.dstfmt)>(in.value("dstfmt"));
        out.srcfmt = static_cast<decltype(out.srcfmt)>(in.value("srcfmt"));
        break;
    }
    case 97: {
        auto& out = *static_cast<DecodedHMMA5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Rb, 2);
        fill(out.Rc, 3);
        fill(out.UPp, 4);
        out.size = static_cast<decltype(out.size)>(in.value("size"));
        out.dstfmt = static_cast<decltype(out.dstfmt)>(in.value("dstfmt"));
        out.srcfmt = static_cast<decltype(out.srcfmt)>(in.value("srcfmt"));
        break;
    }
    case 98: {
        auto& out = *static_cast<DecodedF2FP2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.b, 1);
        out.relu = static_cast<decltype(out.relu)>(in.value("relu"));
        out.dstfmt = static_cast<decltype(out.dstfmt)>(in.value("dstfmt"));
        out.srcfmt = static_cast<decltype(out.srcfmt)>(in.value("srcfmt"));
        out.merge = static_cast<decltype(out.merge)>(in.value("merge"));
        out.rndMode = static_cast<decltype(out.rndMode)>(in.value("rndMode"));
        out.selB = static_cast<decltype(out.selB)>(in.value("selB"));
        out.extract_B = static_cast<decltype(out.extract_B)>(in.value("extract_B"));
        out.satfinite = static_cast<decltype(out.satfinite)>(in.value("satfinite"));
        break;
    }
    case 99: {
        auto& out = *static_cast<DecodedF2FP3_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.b, 2);
        out.satfinite = static_cast<decltype(out.satfinite)>(in.value("satfinite"));
        out.relu = static_cast<decltype(out.relu)>(in.value("relu"));
        out.dstfmt = static_cast<decltype(out.dstfmt)>(in.value("dstfmt"));
        out.srcfmt = static_cast<decltype(out.srcfmt)>(in.value("srcfmt"));
        out.merge = static_cast<decltype(out.merge)>(in.value("merge"));
        out.rndMode = static_cast<decltype(out.rndMode)>(in.value("rndMode"));
        break;
    }
    case 100: {
        auto& out = *static_cast<DecodedF2FP3_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.b, 1);
        fill(out.c, 2);
        out.satfinite = static_cast<decltype(out.satfinite)>(in.value("satfinite"));
        out.relu = static_cast<decltype(out.relu)>(in.value("relu"));
        out.dstfmt = static_cast<decltype(out.dstfmt)>(in.value("dstfmt"));
        out.srcfmt = static_cast<decltype(out.srcfmt)>(in.value("srcfmt"));
        out.merge = static_cast<decltype(out.merge)>(in.value("merge"));
        out.rndMode = static_cast<decltype(out.rndMode)>(in.value("rndMode"));
        out.extract = static_cast<decltype(out.extract)>(in.value("extract"));
        out.satnarrow = static_cast<decltype(out.satnarrow)>(in.value("satnarrow"));
        out.selB = static_cast<decltype(out.selB)>(in.value("selB"));
        out.iswzC = static_cast<decltype(out.iswzC)>(in.value("iswzC"));
        out.extract_B = static_cast<decltype(out.extract_B)>(in.value("extract_B"));
        break;
    }
    case 101: {
        auto& out = *static_cast<DecodedF2FP4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.b, 2);
        fill(out.c, 3);
        out.satfinite = static_cast<decltype(out.satfinite)>(in.value("satfinite"));
        out.relu = static_cast<decltype(out.relu)>(in.value("relu"));
        out.dstfmt = static_cast<decltype(out.dstfmt)>(in.value("dstfmt"));
        out.srcfmt = static_cast<decltype(out.srcfmt)>(in.value("srcfmt"));
        out.merge = static_cast<decltype(out.merge)>(in.value("merge"));
        out.rndMode = static_cast<decltype(out.rndMode)>(in.value("rndMode"));
        out.extract = static_cast<decltype(out.extract)>(in.value("extract"));
        out.satnarrow = static_cast<decltype(out.satnarrow)>(in.value("satnarrow"));
        break;
    }
    case 102: {
        auto& out = *static_cast<DecodedDMMA5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Rb, 2);
        fill(out.Rc, 3);
        fill(out.UPp, 4);
        out.size = static_cast<decltype(out.size)>(in.value("size"));
        out.rnd = static_cast<decltype(out.rnd)>(in.value("rnd"));
        break;
    }
    case 103: {
        auto& out = *static_cast<DecodedHMNMX24*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.b, 2);
        fill(out.Pp, 3);
        out.ofmt = static_cast<decltype(out.ofmt)>(in.value("ofmt"));
        out.ftz = static_cast<decltype(out.ftz)>(in.value("ftz"));
        out.nan = static_cast<decltype(out.nan)>(in.value("nan"));
        out.xorsign = static_cast<decltype(out.xorsign)>(in.value("xorsign"));
        out.iswzA = static_cast<decltype(out.iswzA)>(in.value("iswzA"));
        out.iswzB = static_cast<decltype(out.iswzB)>(in.value("iswzB"));
        break;
    }
    case 104: {
        auto& out = *static_cast<DecodedHMNMX26*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Pu, 1);
        fill(out.Pv, 2);
        fill(out.Ra, 3);
        fill(out.b, 4);
        fill(out.Pp, 5);
        out.ofmt = static_cast<decltype(out.ofmt)>(in.value("ofmt"));
        out.ftz = static_cast<decltype(out.ftz)>(in.value("ftz"));
        out.nan = static_cast<decltype(out.nan)>(in.value("nan"));
        out.xorsign = static_cast<decltype(out.xorsign)>(in.value("xorsign"));
        out.isA = static_cast<decltype(out.isA)>(in.value("isA"));
        out.iswzA = static_cast<decltype(out.iswzA)>(in.value("iswzA"));
        out.iswzB = static_cast<decltype(out.iswzB)>(in.value("iswzB"));
        break;
    }
    case 105: {
        auto& out = *static_cast<DecodedF2IP4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.b, 2);
        fill(out.c, 3);
        out.dstfmt = static_cast<decltype(out.dstfmt)>(in.value("dstfmt"));
        out.srcfmt = static_cast<decltype(out.srcfmt)>(in.value("srcfmt"));
        out.rnd = static_cast<decltype(out.rnd)>(in.value("rnd"));
        out.ntz = static_cast<decltype(out.ntz)>(in.value("ntz"));
        out.relu = static_cast<decltype(out.relu)>(in.value("relu"));
        out.extract = static_cast<decltype(out.extract)>(in.value("extract"));
        break;
    }
    case 106: {
        auto& out = *static_cast<DecodedI2FP2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.b, 1);
        out.dstfmt = static_cast<decltype(out.dstfmt)>(in.value("dstfmt"));
        out.srcfmt = static_cast<decltype(out.srcfmt)>(in.value("srcfmt"));
        out.rnd = static_cast<decltype(out.rnd)>(in.value("rnd"));
        out.selB = static_cast<decltype(out.selB)>(in.value("selB"));
        break;
    }
    case 107: {
        auto& out = *static_cast<DecodedVIMNMX4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.b, 2);
        fill(out.Pp, 3);
        out.fmt = static_cast<decltype(out.fmt)>(in.value("fmt"));
        out.relu = static_cast<decltype(out.relu)>(in.value("relu"));
        break;
    }
    case 108: {
        auto& out = *static_cast<DecodedQMMA5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Rb, 2);
        fill(out.Rc, 3);
        fill(out.UPp, 4);
        out.size = static_cast<decltype(out.size)>(in.value("size"));
        out.dstfmt = static_cast<decltype(out.dstfmt)>(in.value("dstfmt"));
        out.srcFmtA = static_cast<decltype(out.srcFmtA)>(in.value("srcFmtA"));
        out.srcFmtB = static_cast<decltype(out.srcFmtB)>(in.value("srcFmtB"));
        out.row_A = static_cast<decltype(out.row_A)>(in.value("row_A"));
        out.col_B = static_cast<decltype(out.col_B)>(in.value("col_B"));
        break;
    }
    case 109: {
        auto& out = *static_cast<DecodedQMMA7*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Rb, 2);
        fill(out.Rc, 3);
        fill(out.UPp, 4);
        fill(out.Re, 5);
        fill(out.sparseId, 6);
        out.sp = static_cast<decltype(out.sp)>(in.value("sp"));
        out.spformat = static_cast<decltype(out.spformat)>(in.value("spformat"));
        out.size = static_cast<decltype(out.size)>(in.value("size"));
        out.dstfmt = static_cast<decltype(out.dstfmt)>(in.value("dstfmt"));
        out.srcFmtA = static_cast<decltype(out.srcFmtA)>(in.value("srcFmtA"));
        out.srcFmtB = static_cast<decltype(out.srcFmtB)>(in.value("srcFmtB"));
        out.row_A = static_cast<decltype(out.row_A)>(in.value("row_A"));
        out.col_B = static_cast<decltype(out.col_B)>(in.value("col_B"));
        break;
    }
    case 110: {
        auto& out = *static_cast<DecodedR2UR3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.URd, 1);
        fill(out.Ra, 2);
        out.OR = static_cast<decltype(out.OR)>(in.value("OR"));
        out.nonconformity = static_cast<decltype(out.nonconformity)>(in.value("nonconformity"));
        break;
    }
    case 111: {
        auto& out = *static_cast<DecodedFLO3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Pu, 1);
        fill(out.b, 2);
        out.fmt = static_cast<decltype(out.fmt)>(in.value("fmt"));
        out.sh = static_cast<decltype(out.sh)>(in.value("sh"));
        break;
    }
    case 112: {
        auto& out = *static_cast<DecodedBREV2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.b, 1);
        break;
    }
    case 113: {
        auto& out = *static_cast<DecodedFCHK3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Ra, 1);
        fill(out.b, 2);
        out.mode = static_cast<decltype(out.mode)>(in.value("mode"));
        break;
    }
    case 114: {
        auto& out = *static_cast<DecodedF2F2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.b, 1);
        out.ftz = static_cast<decltype(out.ftz)>(in.value("ftz"));
        out.dstfmt_srcfmt = static_cast<decltype(out.dstfmt_srcfmt)>(in.value("dstfmt.srcfmt"));
        out.rnd = static_cast<decltype(out.rnd)>(in.value("rnd"));
        out.hsel = static_cast<decltype(out.hsel)>(in.value("hsel"));
        break;
    }
    case 115: {
        auto& out = *static_cast<DecodedF2I2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.b, 1);
        out.ftz = static_cast<decltype(out.ftz)>(in.value("ftz"));
        out.dstfmt = static_cast<decltype(out.dstfmt)>(in.value("dstfmt"));
        out.srcfmt = static_cast<decltype(out.srcfmt)>(in.value("srcfmt"));
        out.rnd = static_cast<decltype(out.rnd)>(in.value("rnd"));
        out.ntz = static_cast<decltype(out.ntz)>(in.value("ntz"));
        out.hsel = static_cast<decltype(out.hsel)>(in.value("hsel"));
        break;
    }
    case 116: {
        auto& out = *static_cast<DecodedI2F2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.b, 1);
        out.dstfmt = static_cast<decltype(out.dstfmt)>(in.value("dstfmt"));
        out.srcfmt = static_cast<decltype(out.srcfmt)>(in.value("srcfmt"));
        out.rnd = static_cast<decltype(out.rnd)>(in.value("rnd"));
        out.hsel = static_cast<decltype(out.hsel)>(in.value("hsel"));
        out.bsel = static_cast<decltype(out.bsel)>(in.value("bsel"));
        break;
    }
    case 117: {
        auto& out = *static_cast<DecodedFRND2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.b, 1);
        out.ftz = static_cast<decltype(out.ftz)>(in.value("ftz"));
        out.fmt = static_cast<decltype(out.fmt)>(in.value("fmt"));
        out.rnd = static_cast<decltype(out.rnd)>(in.value("rnd"));
        out.hsel = static_cast<decltype(out.hsel)>(in.value("hsel"));
        break;
    }
    case 118: {
        auto& out = *static_cast<DecodedMUFU2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.b, 1);
        out.mufuop = static_cast<decltype(out.mufuop)>(in.value("mufuop"));
        out.fmt = static_cast<decltype(out.fmt)>(in.value("fmt"));
        out.extract = static_cast<decltype(out.extract)>(in.value("extract"));
        break;
    }
    case 119: {
        auto& out = *static_cast<DecodedPOPC2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.b, 1);
        break;
    }
    case 120: {
        auto& out = *static_cast<DecodedB2R2_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Pu, 1);
        out.mode = static_cast<decltype(out.mode)>(in.value("mode"));
        break;
    }
    case 121: {
        auto& out = *static_cast<DecodedB2R2_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.barname, 1);
        out.mode = static_cast<decltype(out.mode)>(in.value("mode"));
        break;
    }
    case 122: {
        auto& out = *static_cast<DecodedB2R1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        out.mode = static_cast<decltype(out.mode)>(in.value("mode"));
        break;
    }
    case 123: {
        auto& out = *static_cast<DecodedBAR2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        out.barname = static_cast<std::uint8_t>(in.value("barname"));
        fill(out.b, 0);
        fill(out.c, 1);
        out.barmode = static_cast<decltype(out.barmode)>(in.value("barmode"));
        out.defer_blocking = static_cast<decltype(out.defer_blocking)>(in.value("defer_blocking"));
        break;
    }
    case 124: {
        auto& out = *static_cast<DecodedBAR3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        out.barname = static_cast<std::uint8_t>(in.value("barname"));
        fill(out.b, 0);
        fill(out.c, 1);
        fill(out.Pp, 2);
        out.barmode = static_cast<decltype(out.barmode)>(in.value("barmode"));
        out.op = static_cast<decltype(out.op)>(in.value("op"));
        out.defer_blocking = static_cast<decltype(out.defer_blocking)>(in.value("defer_blocking"));
        break;
    }
    case 125: {
        auto& out = *static_cast<DecodedR2B2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.barname, 0);
        fill(out.Rb, 1);
        out.mode = static_cast<decltype(out.mode)>(in.value("mode"));
        break;
    }
    case 126: {
        auto& out = *static_cast<DecodedSETCTAID1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Ra, 0);
        out.dim = static_cast<decltype(out.dim)>(in.value("dim"));
        break;
    }
    case 127: {
        auto& out = *static_cast<DecodedALD4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.srcAttr, 1);
        fill(out.Ra, 2);
        fill(out.Rb, 3);
        out.io = static_cast<decltype(out.io)>(in.value("io"));
        out.p = static_cast<decltype(out.p)>(in.value("p"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        break;
    }
    case 128: {
        auto& out = *static_cast<DecodedALD5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.srcAttr, 1);
        fill(out.a, 2);
        fill(out.off, 3);
        fill(out.Rb, 4);
        out.io = static_cast<decltype(out.io)>(in.value("io"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.p = static_cast<decltype(out.p)>(in.value("p"));
        break;
    }
    case 129: {
        auto& out = *static_cast<DecodedAST4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.srcAttr, 0);
        fill(out.Ra, 1);
        fill(out.Rb, 2);
        fill(out.Rc, 3);
        out.p = static_cast<decltype(out.p)>(in.value("p"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        break;
    }
    case 130: {
        auto& out = *static_cast<DecodedAST5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.srcAttr, 0);
        fill(out.a, 1);
        fill(out.off, 2);
        fill(out.Rb, 3);
        fill(out.Rc, 4);
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.p = static_cast<decltype(out.p)>(in.value("p"));
        break;
    }
    case 131: {
        auto& out = *static_cast<DecodedOUT3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.b, 2);
        out.type = static_cast<decltype(out.type)>(in.value("type"));
        break;
    }
    case 132: {
        auto& out = *static_cast<DecodedOUT1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Ra, 0);
        out.type = static_cast<decltype(out.type)>(in.value("type"));
        break;
    }
    case 133: {
        auto& out = *static_cast<DecodedIPA4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Pu, 1);
        fill(out.srcAttr, 2);
        fill(out.attr, 3);
        out.ipaop = static_cast<decltype(out.ipaop)>(in.value("ipaop"));
        out.msi = static_cast<decltype(out.msi)>(in.value("msi"));
        break;
    }
    case 134: {
        auto& out = *static_cast<DecodedIPA5_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Pu, 1);
        fill(out.srcAttr, 2);
        fill(out.URa, 3);
        fill(out.URa_offset, 4);
        out.ipaop = static_cast<decltype(out.ipaop)>(in.value("ipaop"));
        out.msi = static_cast<decltype(out.msi)>(in.value("msi"));
        break;
    }
    case 135: {
        auto& out = *static_cast<DecodedIPA5_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Pu, 1);
        fill(out.srcAttr, 2);
        fill(out.attr, 3);
        fill(out.b, 4);
        out.ipaop = static_cast<decltype(out.ipaop)>(in.value("ipaop"));
        out.msi = static_cast<decltype(out.msi)>(in.value("msi"));
        break;
    }
    case 136: {
        auto& out = *static_cast<DecodedCCTL0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        out.cache = static_cast<decltype(out.cache)>(in.value("cache"));
        out.ldc = static_cast<decltype(out.ldc)>(in.value("ldc"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.depth = static_cast<decltype(out.depth)>(in.value("depth"));
        out.ldcu = static_cast<decltype(out.ldcu)>(in.value("ldcu"));
        break;
    }
    case 137: {
        auto& out = *static_cast<DecodedCALL3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pp, 0);
        fill(out.a, 1);
        fill(out.off, 2);
        out.abs = static_cast<decltype(out.abs)>(in.value("abs"));
        out.depth = static_cast<decltype(out.depth)>(in.value("depth"));
        out.rel = static_cast<decltype(out.rel)>(in.value("rel"));
        out.rel_imm = static_cast<decltype(out.rel_imm)>(in.value("rel_imm"));
        break;
    }
    case 138: {
        auto& out = *static_cast<DecodedCALL2_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pp, 0);
        fill(out.Sa, 1);
        out.abs = static_cast<decltype(out.abs)>(in.value("abs"));
        out.depth = static_cast<decltype(out.depth)>(in.value("depth"));
        out.rel = static_cast<decltype(out.rel)>(in.value("rel"));
        out.rel_imm = static_cast<decltype(out.rel_imm)>(in.value("rel_imm"));
        break;
    }
    case 139: {
        auto& out = *static_cast<DecodedCALL2_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pp, 0);
        fill(out.a, 1);
        out.rel = static_cast<decltype(out.rel)>(in.value("rel"));
        out.depth = static_cast<decltype(out.depth)>(in.value("depth"));
        break;
    }
    case 140: {
        auto& out = *static_cast<DecodedWARPSYNC2_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pp, 0);
        fill(out.Ra, 1);
        out.div = static_cast<decltype(out.div)>(in.value("div"));
        break;
    }
    case 141: {
        auto& out = *static_cast<DecodedWARPSYNC2_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pp, 0);
        fill(out.sImm, 1);
        out.div = static_cast<decltype(out.div)>(in.value("div"));
        out.all = static_cast<decltype(out.all)>(in.value("all"));
        out.rel = static_cast<decltype(out.rel)>(in.value("rel"));
        break;
    }
    case 142: {
        auto& out = *static_cast<DecodedWARPSYNC3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pp, 0);
        fill(out.Ra, 1);
        fill(out.sImm, 2);
        out.div = static_cast<decltype(out.div)>(in.value("div"));
        out.rel = static_cast<decltype(out.rel)>(in.value("rel"));
        break;
    }
    case 143: {
        auto& out = *static_cast<DecodedLEPC1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        break;
    }
    case 144: {
        auto& out = *static_cast<DecodedRPCMOV2_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.RpcN, 1);
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        break;
    }
    case 145: {
        auto& out = *static_cast<DecodedRPCMOV2_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rpc, 0);
        fill(out.b, 1);
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        break;
    }
    case 146: {
        auto& out = *static_cast<DecodedRPCMOV2_2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.RpcN, 0);
        fill(out.b, 1);
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        break;
    }
    case 147: {
        auto& out = *static_cast<DecodedBMOV2_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.cbu_state, 1);
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.clear = static_cast<decltype(out.clear)>(in.value("clear"));
        break;
    }
    case 148: {
        auto& out = *static_cast<DecodedBMOV2_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.atexit_pc, 0);
        fill(out.b, 1);
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        break;
    }
    case 149: {
        auto& out = *static_cast<DecodedBMOV2_2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.barReg, 0);
        fill(out.Ba, 1);
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.clear = static_cast<decltype(out.clear)>(in.value("clear"));
        break;
    }
    case 150: {
        auto& out = *static_cast<DecodedBMOV2_3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.barReg, 0);
        fill(out.cbu_state, 1);
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        break;
    }
    case 151: {
        auto& out = *static_cast<DecodedBMOV2_4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.cbu_state, 0);
        fill(out.b, 1);
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.pquad = static_cast<decltype(out.pquad)>(in.value("pquad"));
        break;
    }
    case 152: {
        auto& out = *static_cast<DecodedBMOV2_5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.cbu_state, 0);
        fill(out.barReg, 1);
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.pquad = static_cast<decltype(out.pquad)>(in.value("pquad"));
        break;
    }
    case 153: {
        auto& out = *static_cast<DecodedNANOTRAP2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pp, 0);
        fill(out.b, 1);
        out.rand = static_cast<decltype(out.rand)>(in.value("rand"));
        break;
    }
    case 154: {
        auto& out = *static_cast<DecodedNANOSLEEP2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pp, 0);
        fill(out.b, 1);
        out.rand = static_cast<decltype(out.rand)>(in.value("rand"));
        out.warp = static_cast<decltype(out.warp)>(in.value("warp"));
        out.syncs = static_cast<decltype(out.syncs)>(in.value("syncs"));
        break;
    }
    case 155: {
        auto& out = *static_cast<DecodedTEX9*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd2, 1);
        fill(out.Rd, 2);
        fill(out.Ra, 3);
        fill(out.Rb, 4);
        fill(out.URc, 5);
        fill(out.URe, 6);
        fill(out.paramA, 7);
        fill(out.wmsk, 8);
        out.b = static_cast<decltype(out.b)>(in.value("b"));
        out.rm16 = static_cast<decltype(out.rm16)>(in.value("rm16"));
        out.lodlc = static_cast<decltype(out.lodlc)>(in.value("lodlc"));
        out.aoffi = static_cast<decltype(out.aoffi)>(in.value("aoffi"));
        out.uai = static_cast<decltype(out.uai)>(in.value("uai"));
        out.dc = static_cast<decltype(out.dc)>(in.value("dc"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.div = static_cast<decltype(out.div)>(in.value("div"));
        out.nodep = static_cast<decltype(out.nodep)>(in.value("nodep"));
        out.scr = static_cast<decltype(out.scr)>(in.value("scr"));
        break;
    }
    case 156: {
        auto& out = *static_cast<DecodedTEX9_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd2, 1);
        fill(out.Rd, 2);
        fill(out.Ra, 3);
        fill(out.Rb, 4);
        fill(out.bank5, 5);
        fill(out.tsPtrIdx, 6);
        fill(out.paramA, 7);
        fill(out.wmsk, 8);
        out.f16rm = static_cast<decltype(out.f16rm)>(in.value("f16rm"));
        out.lodlc = static_cast<decltype(out.lodlc)>(in.value("lodlc"));
        out.aoffi = static_cast<decltype(out.aoffi)>(in.value("aoffi"));
        out.dc = static_cast<decltype(out.dc)>(in.value("dc"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.ndv = static_cast<decltype(out.ndv)>(in.value("ndv"));
        out.nodep = static_cast<decltype(out.nodep)>(in.value("nodep"));
        out.b = static_cast<decltype(out.b)>(in.value("b"));
        out.scr = static_cast<decltype(out.scr)>(in.value("scr"));
        break;
    }
    case 157: {
        auto& out = *static_cast<DecodedTEX9_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd2, 1);
        fill(out.Rd, 2);
        fill(out.Ra, 3);
        fill(out.Rb, 4);
        fill(out.URc, 5);
        fill(out.tid8, 6);
        fill(out.paramA, 7);
        fill(out.wmsk, 8);
        out.scr = static_cast<decltype(out.scr)>(in.value("scr"));
        out.f16rm = static_cast<decltype(out.f16rm)>(in.value("f16rm"));
        out.lodlc = static_cast<decltype(out.lodlc)>(in.value("lodlc"));
        out.aoffi = static_cast<decltype(out.aoffi)>(in.value("aoffi"));
        out.dc = static_cast<decltype(out.dc)>(in.value("dc"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.ndv = static_cast<decltype(out.ndv)>(in.value("ndv"));
        out.nodep = static_cast<decltype(out.nodep)>(in.value("nodep"));
        break;
    }
    case 158: {
        auto& out = *static_cast<DecodedTMML6*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd2, 0);
        fill(out.Rd, 1);
        fill(out.Ra, 2);
        fill(out.Rb, 3);
        fill(out.paramA, 4);
        fill(out.wmsk, 5);
        out.b = static_cast<decltype(out.b)>(in.value("b"));
        out.lod = static_cast<decltype(out.lod)>(in.value("lod"));
        out.div = static_cast<decltype(out.div)>(in.value("div"));
        out.nodep = static_cast<decltype(out.nodep)>(in.value("nodep"));
        out.ndv = static_cast<decltype(out.ndv)>(in.value("ndv"));
        break;
    }
    case 159: {
        auto& out = *static_cast<DecodedTXQ5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd2, 0);
        fill(out.Rd, 1);
        fill(out.Ra, 2);
        fill(out.query, 3);
        fill(out.wmsk, 4);
        out.b = static_cast<decltype(out.b)>(in.value("b"));
        out.nodep = static_cast<decltype(out.nodep)>(in.value("nodep"));
        break;
    }
    case 160: {
        auto& out = *static_cast<DecodedLDG5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd, 1);
        fill(out.Ra, 2);
        fill(out.Ra_offset, 3);
        fill(out.Pnz, 4);
        out.e = static_cast<decltype(out.e)>(in.value("e"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sp2 = static_cast<decltype(out.sp2)>(in.value("sp2"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        break;
    }
    case 161: {
        auto& out = *static_cast<DecodedST3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Ra, 0);
        fill(out.Ra_offset, 1);
        fill(out.Rb, 2);
        out.e = static_cast<decltype(out.e)>(in.value("e"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        break;
    }
    case 162: {
        auto& out = *static_cast<DecodedSTG3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Ra, 0);
        fill(out.Ra_offset, 1);
        fill(out.Rb, 2);
        out.e = static_cast<decltype(out.e)>(in.value("e"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        out.order = static_cast<decltype(out.order)>(in.value("order"));
        break;
    }
    case 163: {
        auto& out = *static_cast<DecodedSTL3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Ra, 0);
        fill(out.Ra_offset, 1);
        fill(out.Rb, 2);
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        break;
    }
    case 164: {
        auto& out = *static_cast<DecodedSTS3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Ra, 0);
        fill(out.Ra_offset, 1);
        fill(out.Rb, 2);
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.stride = static_cast<decltype(out.stride)>(in.value("stride"));
        break;
    }
    case 165: {
        auto& out = *static_cast<DecodedSHFL5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd, 1);
        fill(out.Ra, 2);
        fill(out.b, 3);
        fill(out.c, 4);
        out.shflmd = static_cast<decltype(out.shflmd)>(in.value("shflmd"));
        break;
    }
    case 166: {
        auto& out = *static_cast<DecodedATOM6_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd, 1);
        fill(out.Ra, 2);
        fill(out.Ra_URc, 3);
        fill(out.Ra_offset, 4);
        fill(out.wr_early, 5);
        out.e = static_cast<decltype(out.e)>(in.value("e"));
        out.op = static_cast<decltype(out.op)>(in.value("op"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        out.input_reg_sz_32_100_dist = static_cast<decltype(out.input_reg_sz_32_100_dist)>(in.value("input_reg_sz_32_100_dist"));
        out.input_reg_sz_64_100_dist = static_cast<decltype(out.input_reg_sz_64_100_dist)>(in.value("input_reg_sz_64_100_dist"));
        out.input_reg_sz_32_dist = static_cast<decltype(out.input_reg_sz_32_dist)>(in.value("input_reg_sz_32_dist"));
        out.input_reg_sz_64_dist = static_cast<decltype(out.input_reg_sz_64_dist)>(in.value("input_reg_sz_64_dist"));
        break;
    }
    case 167: {
        auto& out = *static_cast<DecodedATOM6_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd, 1);
        fill(out.Ra, 2);
        fill(out.Ra_offset, 3);
        fill(out.Rb, 4);
        fill(out.wr_early, 5);
        out.e = static_cast<decltype(out.e)>(in.value("e"));
        out.op = static_cast<decltype(out.op)>(in.value("op"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        break;
    }
    case 168: {
        auto& out = *static_cast<DecodedATOM7_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd, 1);
        fill(out.Ra, 2);
        fill(out.Ra_URc, 3);
        fill(out.Ra_offset, 4);
        fill(out.Rb, 5);
        fill(out.wr_early, 6);
        out.e = static_cast<decltype(out.e)>(in.value("e"));
        out.op = static_cast<decltype(out.op)>(in.value("op"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        out.input_reg_sz_32_100_dist = static_cast<decltype(out.input_reg_sz_32_100_dist)>(in.value("input_reg_sz_32_100_dist"));
        out.input_reg_sz_64_100_dist = static_cast<decltype(out.input_reg_sz_64_100_dist)>(in.value("input_reg_sz_64_100_dist"));
        out.input_reg_sz_32_dist = static_cast<decltype(out.input_reg_sz_32_dist)>(in.value("input_reg_sz_32_dist"));
        out.input_reg_sz_64_dist = static_cast<decltype(out.input_reg_sz_64_dist)>(in.value("input_reg_sz_64_dist"));
        break;
    }
    case 169: {
        auto& out = *static_cast<DecodedATOM7_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd, 1);
        fill(out.Ra, 2);
        fill(out.Ra_offset, 3);
        fill(out.Rb, 4);
        fill(out.Rc, 5);
        fill(out.wr_early, 6);
        out.e = static_cast<decltype(out.e)>(in.value("e"));
        out.cas = static_cast<decltype(out.cas)>(in.value("cas"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        out.spin = static_cast<decltype(out.spin)>(in.value("spin"));
        break;
    }
    case 170: {
        auto& out = *static_cast<DecodedATOMS4_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Ra_URc, 2);
        fill(out.Ra_offset, 3);
        out.op = static_cast<decltype(out.op)>(in.value("op"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.stride = static_cast<decltype(out.stride)>(in.value("stride"));
        break;
    }
    case 171: {
        auto& out = *static_cast<DecodedATOMS4_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Ra_offset, 2);
        fill(out.Rb, 3);
        out.op = static_cast<decltype(out.op)>(in.value("op"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.stride = static_cast<decltype(out.stride)>(in.value("stride"));
        break;
    }
    case 172: {
        auto& out = *static_cast<DecodedREDS3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Ra, 0);
        fill(out.Ra_offset, 1);
        fill(out.Rb, 2);
        out.op = static_cast<decltype(out.op)>(in.value("op"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.stride = static_cast<decltype(out.stride)>(in.value("stride"));
        break;
    }
    case 173: {
        auto& out = *static_cast<DecodedATOMS5_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Ra, 1);
        fill(out.Ra_offset, 2);
        fill(out.Rb, 3);
        fill(out.Rc, 4);
        out.cas = static_cast<decltype(out.cas)>(in.value("cas"));
        out.spin = static_cast<decltype(out.spin)>(in.value("spin"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.stride = static_cast<decltype(out.stride)>(in.value("stride"));
        break;
    }
    case 174: {
        auto& out = *static_cast<DecodedATOMS5_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Ra_URc, 2);
        fill(out.Ra_offset, 3);
        fill(out.Rb, 4);
        out.op = static_cast<decltype(out.op)>(in.value("op"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.stride = static_cast<decltype(out.stride)>(in.value("stride"));
        break;
    }
    case 175: {
        auto& out = *static_cast<DecodedATOMS5_2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Ra_offset, 2);
        fill(out.Rb, 3);
        fill(out.Rc, 4);
        out.cas = static_cast<decltype(out.cas)>(in.value("cas"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.stride = static_cast<decltype(out.stride)>(in.value("stride"));
        out.spin = static_cast<decltype(out.spin)>(in.value("spin"));
        break;
    }
    case 176: {
        auto& out = *static_cast<DecodedCCTLT0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        break;
    }
    case 177: {
        auto& out = *static_cast<DecodedCCTLT1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.b, 0);
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        break;
    }
    case 178: {
        auto& out = *static_cast<DecodedSUATOM6*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd, 1);
        fill(out.Ra, 2);
        fill(out.Rb, 3);
        fill(out.c, 4);
        fill(out.URe, 5);
        out.d = static_cast<decltype(out.d)>(in.value("d"));
        out.ba = static_cast<decltype(out.ba)>(in.value("ba"));
        out.dim = static_cast<decltype(out.dim)>(in.value("dim"));
        out.uai = static_cast<decltype(out.uai)>(in.value("uai"));
        out.op = static_cast<decltype(out.op)>(in.value("op"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        out.clamp = static_cast<decltype(out.clamp)>(in.value("clamp"));
        break;
    }
    case 179: {
        auto& out = *static_cast<DecodedSUATOM6_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd, 1);
        fill(out.Ra, 2);
        fill(out.Rb, 3);
        fill(out.bank5, 4);
        fill(out.tsPtrIdx, 5);
        out.d = static_cast<decltype(out.d)>(in.value("d"));
        out.ba = static_cast<decltype(out.ba)>(in.value("ba"));
        out.dim = static_cast<decltype(out.dim)>(in.value("dim"));
        out.op = static_cast<decltype(out.op)>(in.value("op"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        out.clamp = static_cast<decltype(out.clamp)>(in.value("clamp"));
        break;
    }
    case 180: {
        auto& out = *static_cast<DecodedSUATOM6_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd, 1);
        fill(out.Ra, 2);
        fill(out.Rb, 3);
        fill(out.URc, 4);
        fill(out.tid8, 5);
        out.d = static_cast<decltype(out.d)>(in.value("d"));
        out.ba = static_cast<decltype(out.ba)>(in.value("ba"));
        out.dim = static_cast<decltype(out.dim)>(in.value("dim"));
        out.op = static_cast<decltype(out.op)>(in.value("op"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        out.clamp = static_cast<decltype(out.clamp)>(in.value("clamp"));
        break;
    }
    case 181: {
        auto& out = *static_cast<DecodedSURED4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Ra, 0);
        fill(out.Rb, 1);
        fill(out.c, 2);
        fill(out.URe, 3);
        out.d = static_cast<decltype(out.d)>(in.value("d"));
        out.ba = static_cast<decltype(out.ba)>(in.value("ba"));
        out.dim = static_cast<decltype(out.dim)>(in.value("dim"));
        out.uai = static_cast<decltype(out.uai)>(in.value("uai"));
        out.op = static_cast<decltype(out.op)>(in.value("op"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        out.clamp = static_cast<decltype(out.clamp)>(in.value("clamp"));
        break;
    }
    case 182: {
        auto& out = *static_cast<DecodedSURED4_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Ra, 0);
        fill(out.Rb, 1);
        fill(out.bank5, 2);
        fill(out.tsPtrIdx, 3);
        out.d = static_cast<decltype(out.d)>(in.value("d"));
        out.ba = static_cast<decltype(out.ba)>(in.value("ba"));
        out.dim = static_cast<decltype(out.dim)>(in.value("dim"));
        out.op = static_cast<decltype(out.op)>(in.value("op"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        out.clamp = static_cast<decltype(out.clamp)>(in.value("clamp"));
        break;
    }
    case 183: {
        auto& out = *static_cast<DecodedSURED4_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Ra, 0);
        fill(out.Rb, 1);
        fill(out.URc, 2);
        fill(out.tid8, 3);
        out.d = static_cast<decltype(out.d)>(in.value("d"));
        out.ba = static_cast<decltype(out.ba)>(in.value("ba"));
        out.dim = static_cast<decltype(out.dim)>(in.value("dim"));
        out.op = static_cast<decltype(out.op)>(in.value("op"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        out.clamp = static_cast<decltype(out.clamp)>(in.value("clamp"));
        break;
    }
    case 184: {
        auto& out = *static_cast<DecodedMATCH3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd, 1);
        fill(out.Ra, 2);
        out.op = static_cast<decltype(out.op)>(in.value("op"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        break;
    }
    case 185: {
        auto& out = *static_cast<DecodedMATCH2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        out.op = static_cast<decltype(out.op)>(in.value("op"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        break;
    }
    case 186: {
        auto& out = *static_cast<DecodedATOMG5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd, 1);
        fill(out.Ra, 2);
        fill(out.Ra_offset, 3);
        fill(out.Rb, 4);
        out.e = static_cast<decltype(out.e)>(in.value("e"));
        out.op = static_cast<decltype(out.op)>(in.value("op"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        break;
    }
    case 187: {
        auto& out = *static_cast<DecodedSYNCS0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        out.op = static_cast<decltype(out.op)>(in.value("op"));
        out.cctl_mode = static_cast<decltype(out.cctl_mode)>(in.value("cctl_mode"));
        out.cctlop = static_cast<decltype(out.cctlop)>(in.value("cctlop"));
        break;
    }
    case 188: {
        auto& out = *static_cast<DecodedATOMG6_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd, 1);
        fill(out.Ra, 2);
        fill(out.Ra_URc, 3);
        fill(out.Ra_offset, 4);
        fill(out.Rb, 5);
        out.e = static_cast<decltype(out.e)>(in.value("e"));
        out.op = static_cast<decltype(out.op)>(in.value("op"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        out.input_reg_sz_32_100_dist = static_cast<decltype(out.input_reg_sz_32_100_dist)>(in.value("input_reg_sz_32_100_dist"));
        out.input_reg_sz_64_100_dist = static_cast<decltype(out.input_reg_sz_64_100_dist)>(in.value("input_reg_sz_64_100_dist"));
        out.input_reg_sz_32_dist = static_cast<decltype(out.input_reg_sz_32_dist)>(in.value("input_reg_sz_32_dist"));
        out.input_reg_sz_64_dist = static_cast<decltype(out.input_reg_sz_64_dist)>(in.value("input_reg_sz_64_dist"));
        break;
    }
    case 189: {
        auto& out = *static_cast<DecodedATOMG6_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd, 1);
        fill(out.Ra, 2);
        fill(out.Ra_offset, 3);
        fill(out.Rb, 4);
        fill(out.Rc, 5);
        out.e = static_cast<decltype(out.e)>(in.value("e"));
        out.cas = static_cast<decltype(out.cas)>(in.value("cas"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        break;
    }
    case 190: {
        auto& out = *static_cast<DecodedQSPC3_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Ra, 1);
        fill(out.Ra_offset, 2);
        out.e = static_cast<decltype(out.e)>(in.value("e"));
        out.space = static_cast<decltype(out.space)>(in.value("space"));
        break;
    }
    case 191: {
        auto& out = *static_cast<DecodedQSPC3_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Ra_offset, 2);
        out.e = static_cast<decltype(out.e)>(in.value("e"));
        out.space = static_cast<decltype(out.space)>(in.value("space"));
        break;
    }
    case 192: {
        auto& out = *static_cast<DecodedQSPC4_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd, 1);
        fill(out.Ra, 2);
        fill(out.Ra_offset, 3);
        out.e = static_cast<decltype(out.e)>(in.value("e"));
        out.space = static_cast<decltype(out.space)>(in.value("space"));
        break;
    }
    case 193: {
        auto& out = *static_cast<DecodedQSPC4_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Ra, 1);
        fill(out.Ra_URb, 2);
        fill(out.Ra_offset, 3);
        out.e = static_cast<decltype(out.e)>(in.value("e"));
        out.space = static_cast<decltype(out.space)>(in.value("space"));
        out.input_reg_sz_32_dist = static_cast<decltype(out.input_reg_sz_32_dist)>(in.value("input_reg_sz_32_dist"));
        out.input_reg_sz_64_dist = static_cast<decltype(out.input_reg_sz_64_dist)>(in.value("input_reg_sz_64_dist"));
        break;
    }
    case 194: {
        auto& out = *static_cast<DecodedQSPC4_2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Ra_URb, 2);
        fill(out.Ra_offset, 3);
        out.e = static_cast<decltype(out.e)>(in.value("e"));
        out.space = static_cast<decltype(out.space)>(in.value("space"));
        out.input_reg_sz_32_dist = static_cast<decltype(out.input_reg_sz_32_dist)>(in.value("input_reg_sz_32_dist"));
        out.input_reg_sz_64_dist = static_cast<decltype(out.input_reg_sz_64_dist)>(in.value("input_reg_sz_64_dist"));
        break;
    }
    case 195: {
        auto& out = *static_cast<DecodedGETLMEMBASE1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        break;
    }
    case 196: {
        auto& out = *static_cast<DecodedSETLMEMBASE1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Ra, 0);
        break;
    }
    case 197: {
        auto& out = *static_cast<DecodedREDUX2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.URd, 0);
        fill(out.Ra, 1);
        out.op = static_cast<decltype(out.op)>(in.value("op"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        break;
    }
    case 198: {
        auto& out = *static_cast<DecodedFENCE0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        out.type = static_cast<decltype(out.type)>(in.value("type"));
        out.syncType = static_cast<decltype(out.syncType)>(in.value("syncType"));
        out.memType = static_cast<decltype(out.memType)>(in.value("memType"));
        break;
    }
    case 199: {
        auto& out = *static_cast<DecodedTTUOPEN0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        out.dual = static_cast<decltype(out.dual)>(in.value("dual"));
        break;
    }
    case 200: {
        auto& out = *static_cast<DecodedTTUST4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.ttuAddr, 0);
        fill(out.ImmU16, 1);
        fill(out.Rb, 2);
        fill(out.Rc, 3);
        break;
    }
    case 201: {
        auto& out = *static_cast<DecodedTTUCLOSE1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        break;
    }
    case 202: {
        auto& out = *static_cast<DecodedTTULD5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd2, 1);
        fill(out.Rd, 2);
        fill(out.ttuAddr, 3);
        fill(out.ImmU16, 4);
        out.close = static_cast<decltype(out.close)>(in.value("close"));
        break;
    }
    case 203: {
        auto& out = *static_cast<DecodedTTUGO0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        break;
    }
    case 204: {
        auto& out = *static_cast<DecodedTTUCCTL0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        out.ivall = static_cast<decltype(out.ivall)>(in.value("ivall"));
        break;
    }
    case 205: {
        auto& out = *static_cast<DecodedFADD32I3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Sc, 2);
        out.ftz = static_cast<decltype(out.ftz)>(in.value("ftz"));
        break;
    }
    case 206: {
        auto& out = *static_cast<DecodedHADD24_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Sb, 2);
        fill(out.Sc, 3);
        out.ofmt = static_cast<decltype(out.ofmt)>(in.value("ofmt"));
        out.ftz = static_cast<decltype(out.ftz)>(in.value("ftz"));
        out.sat = static_cast<decltype(out.sat)>(in.value("sat"));
        out.iswzA = static_cast<decltype(out.iswzA)>(in.value("iswzA"));
        break;
    }
    case 207: {
        auto& out = *static_cast<DecodedHADD24_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Sc, 2);
        fill(out.Sc1, 3);
        out.ofmt = static_cast<decltype(out.ofmt)>(in.value("ofmt"));
        out.ftz = static_cast<decltype(out.ftz)>(in.value("ftz"));
        out.sat = static_cast<decltype(out.sat)>(in.value("sat"));
        out.iswzA = static_cast<decltype(out.iswzA)>(in.value("iswzA"));
        break;
    }
    case 208: {
        auto& out = *static_cast<DecodedHADD2_32I4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Sc, 2);
        fill(out.Sc1, 3);
        out.ftz = static_cast<decltype(out.ftz)>(in.value("ftz"));
        out.sat = static_cast<decltype(out.sat)>(in.value("sat"));
        out.iswzA = static_cast<decltype(out.iswzA)>(in.value("iswzA"));
        break;
    }
    case 209: {
        auto& out = *static_cast<DecodedHFMA26_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Sb, 2);
        fill(out.Sb1, 3);
        fill(out.Rc, 4);
        fill(out.Pp, 5);
        out.MMA = static_cast<decltype(out.MMA)>(in.value("MMA"));
        out.ofmt = static_cast<decltype(out.ofmt)>(in.value("ofmt"));
        out.fmz = static_cast<decltype(out.fmz)>(in.value("fmz"));
        out.satrelu = static_cast<decltype(out.satrelu)>(in.value("satrelu"));
        out.iswzA_forced_H1_H0 = static_cast<decltype(out.iswzA_forced_H1_H0)>(in.value("iswzA_forced_H1_H0"));
        out.iswzC_forced_H1_H0 = static_cast<decltype(out.iswzC_forced_H1_H0)>(in.value("iswzC_forced_H1_H0"));
        out.iswzA = static_cast<decltype(out.iswzA)>(in.value("iswzA"));
        out.iswzC = static_cast<decltype(out.iswzC)>(in.value("iswzC"));
        break;
    }
    case 210: {
        auto& out = *static_cast<DecodedHFMA26_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Rb, 2);
        fill(out.Sc, 3);
        fill(out.Sc1, 4);
        fill(out.Pp, 5);
        out.MMA = static_cast<decltype(out.MMA)>(in.value("MMA"));
        out.ofmt = static_cast<decltype(out.ofmt)>(in.value("ofmt"));
        out.fmz = static_cast<decltype(out.fmz)>(in.value("fmz"));
        out.satrelu = static_cast<decltype(out.satrelu)>(in.value("satrelu"));
        out.iswzA_forced_H1_H0 = static_cast<decltype(out.iswzA_forced_H1_H0)>(in.value("iswzA_forced_H1_H0"));
        out.iswzC_as_B_forced_H1_H0 = static_cast<decltype(out.iswzC_as_B_forced_H1_H0)>(in.value("iswzC_as_B_forced_H1_H0"));
        out.iswzA = static_cast<decltype(out.iswzA)>(in.value("iswzA"));
        out.iswzC_as_B = static_cast<decltype(out.iswzC_as_B)>(in.value("iswzC_as_B"));
        break;
    }
    case 211: {
        auto& out = *static_cast<DecodedHSET25*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Sc, 2);
        fill(out.Sc1, 3);
        fill(out.Pp, 4);
        out.ofmt = static_cast<decltype(out.ofmt)>(in.value("ofmt"));
        out.bval = static_cast<decltype(out.bval)>(in.value("bval"));
        out.cmp = static_cast<decltype(out.cmp)>(in.value("cmp"));
        out.ftz = static_cast<decltype(out.ftz)>(in.value("ftz"));
        out.bop = static_cast<decltype(out.bop)>(in.value("bop"));
        out.iswzA = static_cast<decltype(out.iswzA)>(in.value("iswzA"));
        break;
    }
    case 212: {
        auto& out = *static_cast<DecodedHSETP26*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Pv, 1);
        fill(out.Ra, 2);
        fill(out.Sc, 3);
        fill(out.Sc1, 4);
        fill(out.Pp, 5);
        out.ofmt = static_cast<decltype(out.ofmt)>(in.value("ofmt"));
        out.cmp = static_cast<decltype(out.cmp)>(in.value("cmp"));
        out.h_and = static_cast<decltype(out.h_and)>(in.value("h_and"));
        out.ftz = static_cast<decltype(out.ftz)>(in.value("ftz"));
        out.bop = static_cast<decltype(out.bop)>(in.value("bop"));
        out.iswzA = static_cast<decltype(out.iswzA)>(in.value("iswzA"));
        break;
    }
    case 213: {
        auto& out = *static_cast<DecodedQMMA8*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Rb, 2);
        fill(out.Rc, 3);
        fill(out.UPp, 4);
        fill(out.Re, 5);
        fill(out.Rh, 6);
        fill(out.URi, 7);
        out.sf = static_cast<decltype(out.sf)>(in.value("sf"));
        out.size = static_cast<decltype(out.size)>(in.value("size"));
        out.dstfmt = static_cast<decltype(out.dstfmt)>(in.value("dstfmt"));
        out.srcFmtA = static_cast<decltype(out.srcFmtA)>(in.value("srcFmtA"));
        out.srcFmtB = static_cast<decltype(out.srcFmtB)>(in.value("srcFmtB"));
        out.scalefmt = static_cast<decltype(out.scalefmt)>(in.value("scalefmt"));
        out.scaleVectorSz = static_cast<decltype(out.scaleVectorSz)>(in.value("scaleVectorSz"));
        out.reuse_src_h = static_cast<decltype(out.reuse_src_h)>(in.value("reuse_src_h"));
        break;
    }
    case 214: {
        auto& out = *static_cast<DecodedQMMA9*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Rb, 2);
        fill(out.Rc, 3);
        fill(out.UPp, 4);
        fill(out.Re, 5);
        fill(out.Rh, 6);
        fill(out.URi, 7);
        fill(out.sparseId, 8);
        out.sf = static_cast<decltype(out.sf)>(in.value("sf"));
        out.sp = static_cast<decltype(out.sp)>(in.value("sp"));
        out.spformat = static_cast<decltype(out.spformat)>(in.value("spformat"));
        out.size = static_cast<decltype(out.size)>(in.value("size"));
        out.dstfmt = static_cast<decltype(out.dstfmt)>(in.value("dstfmt"));
        out.srcFmtA = static_cast<decltype(out.srcFmtA)>(in.value("srcFmtA"));
        out.srcFmtB = static_cast<decltype(out.srcFmtB)>(in.value("srcFmtB"));
        out.scalefmt = static_cast<decltype(out.scalefmt)>(in.value("scalefmt"));
        out.scaleVectorSz = static_cast<decltype(out.scaleVectorSz)>(in.value("scaleVectorSz"));
        out.reuse_src_h = static_cast<decltype(out.reuse_src_h)>(in.value("reuse_src_h"));
        break;
    }
    case 215: {
        auto& out = *static_cast<DecodedMXQMMA8*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Rb, 2);
        fill(out.Rc, 3);
        fill(out.UPp, 4);
        fill(out.Re, 5);
        fill(out.Rh, 6);
        fill(out.URi, 7);
        out.sf = static_cast<decltype(out.sf)>(in.value("sf"));
        out.size = static_cast<decltype(out.size)>(in.value("size"));
        out.dstfmt = static_cast<decltype(out.dstfmt)>(in.value("dstfmt"));
        out.srcFmtA = static_cast<decltype(out.srcFmtA)>(in.value("srcFmtA"));
        out.srcFmtB = static_cast<decltype(out.srcFmtB)>(in.value("srcFmtB"));
        out.scalefmt = static_cast<decltype(out.scalefmt)>(in.value("scalefmt"));
        out.scaleVectorSz = static_cast<decltype(out.scaleVectorSz)>(in.value("scaleVectorSz"));
        out.reuse_src_h = static_cast<decltype(out.reuse_src_h)>(in.value("reuse_src_h"));
        break;
    }
    case 216: {
        auto& out = *static_cast<DecodedOMMA8*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Rb, 2);
        fill(out.Rc, 3);
        fill(out.UPp, 4);
        fill(out.Re, 5);
        fill(out.Rh, 6);
        fill(out.URi, 7);
        out.sf = static_cast<decltype(out.sf)>(in.value("sf"));
        out.size = static_cast<decltype(out.size)>(in.value("size"));
        out.dstfmt = static_cast<decltype(out.dstfmt)>(in.value("dstfmt"));
        out.srcFmtA = static_cast<decltype(out.srcFmtA)>(in.value("srcFmtA"));
        out.srcFmtB = static_cast<decltype(out.srcFmtB)>(in.value("srcFmtB"));
        out.scalefmt = static_cast<decltype(out.scalefmt)>(in.value("scalefmt"));
        out.scaleVectorSz = static_cast<decltype(out.scaleVectorSz)>(in.value("scaleVectorSz"));
        out.reuse_src_h = static_cast<decltype(out.reuse_src_h)>(in.value("reuse_src_h"));
        break;
    }
    case 217: {
        auto& out = *static_cast<DecodedOMMA9*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Rb, 2);
        fill(out.Rc, 3);
        fill(out.UPp, 4);
        fill(out.Re, 5);
        fill(out.Rh, 6);
        fill(out.URi, 7);
        fill(out.sparseId, 8);
        out.sf = static_cast<decltype(out.sf)>(in.value("sf"));
        out.sp = static_cast<decltype(out.sp)>(in.value("sp"));
        out.spformat = static_cast<decltype(out.spformat)>(in.value("spformat"));
        out.size = static_cast<decltype(out.size)>(in.value("size"));
        out.dstfmt = static_cast<decltype(out.dstfmt)>(in.value("dstfmt"));
        out.srcFmtA = static_cast<decltype(out.srcFmtA)>(in.value("srcFmtA"));
        out.srcFmtB = static_cast<decltype(out.srcFmtB)>(in.value("srcFmtB"));
        out.scalefmt = static_cast<decltype(out.scalefmt)>(in.value("scalefmt"));
        out.scaleVectorSz = static_cast<decltype(out.scaleVectorSz)>(in.value("scaleVectorSz"));
        out.reuse_src_h = static_cast<decltype(out.reuse_src_h)>(in.value("reuse_src_h"));
        break;
    }
    case 218: {
        auto& out = *static_cast<DecodedMOV64IUR2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.b, 1);
        break;
    }
    case 219: {
        auto& out = *static_cast<DecodedCGAERRBAR0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        break;
    }
    case 220: {
        auto& out = *static_cast<DecodedPMTRIG2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pp, 0);
        fill(out.imm, 1);
        break;
    }
    case 221: {
        auto& out = *static_cast<DecodedMOV32I3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Sb, 1);
        fill(out.PixMaskU04, 2);
        break;
    }
    case 222: {
        auto& out = *static_cast<DecodedP2R2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Pr, 1);
        out.insert = static_cast<decltype(out.insert)>(in.value("insert"));
        break;
    }
    case 223: {
        auto& out = *static_cast<DecodedCS2R2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.SRa, 1);
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        break;
    }
    case 224: {
        auto& out = *static_cast<DecodedVOTE3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Pu, 1);
        fill(out.Pp, 2);
        out.voteop = static_cast<decltype(out.voteop)>(in.value("voteop"));
        break;
    }
    case 225: {
        auto& out = *static_cast<DecodedCSMTEST1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Sa, 0);
        out.vtgmode = static_cast<decltype(out.vtgmode)>(in.value("vtgmode"));
        break;
    }
    case 226: {
        auto& out = *static_cast<DecodedCSMTEST4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Pv, 1);
        fill(out.Sa, 2);
        fill(out.Pp, 3);
        out.vtgmode = static_cast<decltype(out.vtgmode)>(in.value("vtgmode"));
        out.ccmp = static_cast<decltype(out.ccmp)>(in.value("ccmp"));
        out.bop = static_cast<decltype(out.bop)>(in.value("bop"));
        break;
    }
    case 227: {
        auto& out = *static_cast<DecodedCSMTEST2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Sa, 1);
        out.vtgmode = static_cast<decltype(out.vtgmode)>(in.value("vtgmode"));
        out.ccmp = static_cast<decltype(out.ccmp)>(in.value("ccmp"));
        break;
    }
    case 228: {
        auto& out = *static_cast<DecodedVOTE_VTG1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Sa, 0);
        out.vtgmode = static_cast<decltype(out.vtgmode)>(in.value("vtgmode"));
        break;
    }
    case 229: {
        auto& out = *static_cast<DecodedVOTE_VTG4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Pv, 1);
        fill(out.Sa, 2);
        fill(out.Pp, 3);
        out.vtgmode = static_cast<decltype(out.vtgmode)>(in.value("vtgmode"));
        out.ccmp = static_cast<decltype(out.ccmp)>(in.value("ccmp"));
        out.bop = static_cast<decltype(out.bop)>(in.value("bop"));
        break;
    }
    case 230: {
        auto& out = *static_cast<DecodedVOTE_VTG2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Sa, 1);
        out.vtgmode = static_cast<decltype(out.vtgmode)>(in.value("vtgmode"));
        out.ccmp = static_cast<decltype(out.ccmp)>(in.value("ccmp"));
        break;
    }
    case 231: {
        auto& out = *static_cast<DecodedISCADD32I5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Pu, 1);
        fill(out.Ra, 2);
        fill(out.Sb, 3);
        fill(out.scaleU5, 4);
        break;
    }
    case 232: {
        auto& out = *static_cast<DecodedLOP32I5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd, 1);
        fill(out.Ra, 2);
        fill(out.Sb, 3);
        fill(out.Pp, 4);
        out.lop = static_cast<decltype(out.lop)>(in.value("lop"));
        out.pop = static_cast<decltype(out.pop)>(in.value("pop"));
        break;
    }
    case 233: {
        auto& out = *static_cast<DecodedLOP32I4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd, 1);
        fill(out.Ra, 2);
        fill(out.Sb, 3);
        out.lop = static_cast<decltype(out.lop)>(in.value("lop"));
        break;
    }
    case 234: {
        auto& out = *static_cast<DecodedPLOP34_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Pp, 1);
        fill(out.Pq, 2);
        fill(out.Pr, 3);
        out.lop = static_cast<decltype(out.lop)>(in.value("lop"));
        break;
    }
    case 235: {
        auto& out = *static_cast<DecodedPLOP34_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Pp, 1);
        fill(out.Pq, 2);
        fill(out.UPr, 3);
        out.lop = static_cast<decltype(out.lop)>(in.value("lop"));
        break;
    }
    case 236: {
        auto& out = *static_cast<DecodedPSETP5_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Pv, 1);
        fill(out.Pp, 2);
        fill(out.Pq, 3);
        fill(out.Pr, 4);
        out.bop0 = static_cast<decltype(out.bop0)>(in.value("bop0"));
        out.bop1 = static_cast<decltype(out.bop1)>(in.value("bop1"));
        break;
    }
    case 237: {
        auto& out = *static_cast<DecodedPSETP5_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Pv, 1);
        fill(out.Pp, 2);
        fill(out.Pq, 3);
        fill(out.UPr, 4);
        out.bop0 = static_cast<decltype(out.bop0)>(in.value("bop0"));
        out.bop1 = static_cast<decltype(out.bop1)>(in.value("bop1"));
        break;
    }
    case 238: {
        auto& out = *static_cast<DecodedPSETP3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Pp, 1);
        fill(out.Pq, 2);
        out.bop0 = static_cast<decltype(out.bop0)>(in.value("bop0"));
        break;
    }
    case 239: {
        auto& out = *static_cast<DecodedFMUL32I3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Sb, 2);
        out.fmz = static_cast<decltype(out.fmz)>(in.value("fmz"));
        out.sat = static_cast<decltype(out.sat)>(in.value("sat"));
        break;
    }
    case 240: {
        auto& out = *static_cast<DecodedFSWZADD4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Rc, 2);
        fill(out.npCtrl, 3);
        out.ftz = static_cast<decltype(out.ftz)>(in.value("ftz"));
        out.rnd = static_cast<decltype(out.rnd)>(in.value("rnd"));
        out.div = static_cast<decltype(out.div)>(in.value("div"));
        out.ndv = static_cast<decltype(out.ndv)>(in.value("ndv"));
        break;
    }
    case 241: {
        auto& out = *static_cast<DecodedFFMA32I4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Sb, 2);
        fill(out.Rc, 3);
        out.fmz = static_cast<decltype(out.fmz)>(in.value("fmz"));
        out.sat = static_cast<decltype(out.sat)>(in.value("sat"));
        break;
    }
    case 242: {
        auto& out = *static_cast<DecodedIMUL32I3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Sb, 2);
        out.wide = static_cast<decltype(out.wide)>(in.value("wide"));
        out.fmt = static_cast<decltype(out.fmt)>(in.value("fmt"));
        break;
    }
    case 243: {
        auto& out = *static_cast<DecodedIMUL32I4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Pu, 1);
        fill(out.Ra, 2);
        fill(out.Sb, 3);
        out.wide = static_cast<decltype(out.wide)>(in.value("wide"));
        out.fmt = static_cast<decltype(out.fmt)>(in.value("fmt"));
        break;
    }
    case 244: {
        auto& out = *static_cast<DecodedPREEXIT0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        break;
    }
    case 245: {
        auto& out = *static_cast<DecodedACQBULK0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        break;
    }
    case 246: {
        auto& out = *static_cast<DecodedELECT3_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.URd, 1);
        fill(out.Pp, 2);
        out.ignoreKill = static_cast<decltype(out.ignoreKill)>(in.value("ignoreKill"));
        break;
    }
    case 247: {
        auto& out = *static_cast<DecodedELECT3_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.URd, 1);
        fill(out.URa, 2);
        out.ignoreKill = static_cast<decltype(out.ignoreKill)>(in.value("ignoreKill"));
        break;
    }
    case 248: {
        auto& out = *static_cast<DecodedHFMA2_32I5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Sb, 2);
        fill(out.Sb1, 3);
        fill(out.Rc, 4);
        out.fmz = static_cast<decltype(out.fmz)>(in.value("fmz"));
        out.iswzA = static_cast<decltype(out.iswzA)>(in.value("iswzA"));
        out.iswzC = static_cast<decltype(out.iswzC)>(in.value("iswzC"));
        break;
    }
    case 249: {
        auto& out = *static_cast<DecodedHMUL24*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Sb, 2);
        fill(out.Sb1, 3);
        out.ofmt = static_cast<decltype(out.ofmt)>(in.value("ofmt"));
        out.fmz = static_cast<decltype(out.fmz)>(in.value("fmz"));
        out.sat = static_cast<decltype(out.sat)>(in.value("sat"));
        out.iswzA = static_cast<decltype(out.iswzA)>(in.value("iswzA"));
        break;
    }
    case 250: {
        auto& out = *static_cast<DecodedHMUL2_32I4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Sb, 2);
        fill(out.Sb1, 3);
        out.fmz = static_cast<decltype(out.fmz)>(in.value("fmz"));
        out.sat = static_cast<decltype(out.sat)>(in.value("sat"));
        out.iswzA = static_cast<decltype(out.iswzA)>(in.value("iswzA"));
        break;
    }
    case 251: {
        auto& out = *static_cast<DecodedIADD32I4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Pu, 1);
        fill(out.Ra, 2);
        fill(out.Sb, 3);
        break;
    }
    case 252: {
        auto& out = *static_cast<DecodedIADD32I5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Pu, 1);
        fill(out.Ra, 2);
        fill(out.Sb, 3);
        fill(out.Pp, 4);
        out.X = static_cast<decltype(out.X)>(in.value("X"));
        break;
    }
    case 253: {
        auto& out = *static_cast<DecodedLDSM3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Ra_offset, 2);
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.mode = static_cast<decltype(out.mode)>(in.value("mode"));
        out.num = static_cast<decltype(out.num)>(in.value("num"));
        out.pseudo_op = static_cast<decltype(out.pseudo_op)>(in.value("pseudo_op"));
        break;
    }
    case 254: {
        auto& out = *static_cast<DecodedHMNMX25*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Sb, 2);
        fill(out.Sb1, 3);
        fill(out.Pp, 4);
        out.ofmt = static_cast<decltype(out.ofmt)>(in.value("ofmt"));
        out.ftz = static_cast<decltype(out.ftz)>(in.value("ftz"));
        out.nan = static_cast<decltype(out.nan)>(in.value("nan"));
        out.xorsign = static_cast<decltype(out.xorsign)>(in.value("xorsign"));
        out.iswzA = static_cast<decltype(out.iswzA)>(in.value("iswzA"));
        break;
    }
    case 255: {
        auto& out = *static_cast<DecodedHMNMX27*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Pu, 1);
        fill(out.Pv, 2);
        fill(out.Ra, 3);
        fill(out.Sb, 4);
        fill(out.Sb1, 5);
        fill(out.Pp, 6);
        out.ofmt = static_cast<decltype(out.ofmt)>(in.value("ofmt"));
        out.ftz = static_cast<decltype(out.ftz)>(in.value("ftz"));
        out.nan = static_cast<decltype(out.nan)>(in.value("nan"));
        out.xorsign = static_cast<decltype(out.xorsign)>(in.value("xorsign"));
        out.isA = static_cast<decltype(out.isA)>(in.value("isA"));
        out.iswzA = static_cast<decltype(out.iswzA)>(in.value("iswzA"));
        break;
    }
    case 256: {
        auto& out = *static_cast<DecodedSTSM3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Ra, 0);
        fill(out.Ra_offset, 1);
        fill(out.Rb, 2);
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.mode = static_cast<decltype(out.mode)>(in.value("mode"));
        out.num = static_cast<decltype(out.num)>(in.value("num"));
        break;
    }
    case 257: {
        auto& out = *static_cast<DecodedUVIRTCOUNT2_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.Sa, 1);
        out.op = static_cast<decltype(out.op)>(in.value("op"));
        out.pool = static_cast<decltype(out.pool)>(in.value("pool"));
        out.one = static_cast<decltype(out.one)>(in.value("one"));
        break;
    }
    case 258: {
        auto& out = *static_cast<DecodedUVIRTCOUNT2_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URa, 1);
        out.op = static_cast<decltype(out.op)>(in.value("op"));
        out.pool = static_cast<decltype(out.pool)>(in.value("pool"));
        out.one = static_cast<decltype(out.one)>(in.value("one"));
        break;
    }
    case 259: {
        auto& out = *static_cast<DecodedACQSHMINIT0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        break;
    }
    case 260: {
        auto& out = *static_cast<DecodedUMOV3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.b, 2);
        out.size = static_cast<decltype(out.size)>(in.value("size"));
        break;
    }
    case 261: {
        auto& out = *static_cast<DecodedVOTEU3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.URd, 0);
        fill(out.UPu, 1);
        fill(out.Pp, 2);
        out.voteop = static_cast<decltype(out.voteop)>(in.value("voteop"));
        break;
    }
    case 262: {
        auto& out = *static_cast<DecodedUPLOP35*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.UPu, 1);
        fill(out.UPp, 2);
        fill(out.UPq, 3);
        fill(out.UPr, 4);
        out.lop = static_cast<decltype(out.lop)>(in.value("lop"));
        break;
    }
    case 263: {
        auto& out = *static_cast<DecodedUPLOP36_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.UPu, 1);
        fill(out.UPp, 2);
        fill(out.UPq, 3);
        fill(out.UPr, 4);
        fill(out.uimm8, 5);
        out.lut = static_cast<decltype(out.lut)>(in.value("lut"));
        break;
    }
    case 264: {
        auto& out = *static_cast<DecodedUPLOP36_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.UPu, 1);
        fill(out.UPp, 2);
        fill(out.URb, 3);
        fill(out.UPr, 4);
        fill(out.uimm8, 5);
        out.lut = static_cast<decltype(out.lut)>(in.value("lut"));
        out.sign_b = static_cast<decltype(out.sign_b)>(in.value("sign_b"));
        break;
    }
    case 265: {
        auto& out = *static_cast<DecodedUPLOP36_2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.UPu, 1);
        fill(out.UPp, 2);
        fill(out.URb, 3);
        fill(out.URc, 4);
        fill(out.uimm8, 5);
        out.lut = static_cast<decltype(out.lut)>(in.value("lut"));
        out.sign_b = static_cast<decltype(out.sign_b)>(in.value("sign_b"));
        out.sign_c = static_cast<decltype(out.sign_c)>(in.value("sign_c"));
        break;
    }
    case 266: {
        auto& out = *static_cast<DecodedUPLOP36_3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.UPu, 1);
        fill(out.URa, 2);
        fill(out.URb, 3);
        fill(out.URc, 4);
        fill(out.uimm8, 5);
        out.lut = static_cast<decltype(out.lut)>(in.value("lut"));
        out.sign_a = static_cast<decltype(out.sign_a)>(in.value("sign_a"));
        out.sign_b = static_cast<decltype(out.sign_b)>(in.value("sign_b"));
        out.sign_c = static_cast<decltype(out.sign_c)>(in.value("sign_c"));
        break;
    }
    case 267: {
        auto& out = *static_cast<DecodedUPLOP38_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.UPu, 1);
        fill(out.UPv, 2);
        fill(out.UPp, 3);
        fill(out.UPq, 4);
        fill(out.UPr, 5);
        fill(out.uimm8, 6);
        fill(out.vimm8, 7);
        out.lut = static_cast<decltype(out.lut)>(in.value("lut"));
        break;
    }
    case 268: {
        auto& out = *static_cast<DecodedUPLOP38_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.UPu, 1);
        fill(out.UPv, 2);
        fill(out.UPp, 3);
        fill(out.URb, 4);
        fill(out.UPr, 5);
        fill(out.uimm8, 6);
        fill(out.vimm8, 7);
        out.lut = static_cast<decltype(out.lut)>(in.value("lut"));
        out.sign_b = static_cast<decltype(out.sign_b)>(in.value("sign_b"));
        break;
    }
    case 269: {
        auto& out = *static_cast<DecodedUPLOP38_2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.UPu, 1);
        fill(out.UPv, 2);
        fill(out.UPp, 3);
        fill(out.URb, 4);
        fill(out.URc, 5);
        fill(out.uimm8, 6);
        fill(out.vimm8, 7);
        out.lut = static_cast<decltype(out.lut)>(in.value("lut"));
        out.sign_b = static_cast<decltype(out.sign_b)>(in.value("sign_b"));
        out.sign_c = static_cast<decltype(out.sign_c)>(in.value("sign_c"));
        break;
    }
    case 270: {
        auto& out = *static_cast<DecodedUPLOP38_3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.UPu, 1);
        fill(out.UPv, 2);
        fill(out.URa, 3);
        fill(out.URb, 4);
        fill(out.URc, 5);
        fill(out.uimm8, 6);
        fill(out.vimm8, 7);
        out.lut = static_cast<decltype(out.lut)>(in.value("lut"));
        out.sign_a = static_cast<decltype(out.sign_a)>(in.value("sign_a"));
        out.sign_b = static_cast<decltype(out.sign_b)>(in.value("sign_b"));
        out.sign_c = static_cast<decltype(out.sign_c)>(in.value("sign_c"));
        break;
    }
    case 271: {
        auto& out = *static_cast<DecodedUPSETP6*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.UPu, 1);
        fill(out.UPv, 2);
        fill(out.UPp, 3);
        fill(out.UPq, 4);
        fill(out.UPr, 5);
        out.bop0 = static_cast<decltype(out.bop0)>(in.value("bop0"));
        out.bop1 = static_cast<decltype(out.bop1)>(in.value("bop1"));
        break;
    }
    case 272: {
        auto& out = *static_cast<DecodedUPSETP4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.UPu, 1);
        fill(out.UPp, 2);
        fill(out.UPq, 3);
        out.bop0 = static_cast<decltype(out.bop0)>(in.value("bop0"));
        break;
    }
    case 273: {
        auto& out = *static_cast<DecodedCS2UR3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.SRa, 2);
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        break;
    }
    case 274: {
        auto& out = *static_cast<DecodedNOP0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        break;
    }
    case 275: {
        auto& out = *static_cast<DecodedS2R2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.SRa, 1);
        break;
    }
    case 276: {
        auto& out = *static_cast<DecodedDEPBAR3_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.sbidx, 0);
        fill(out.URb, 1);
        fill(out.scoreboard_list, 2);
        out.le = static_cast<decltype(out.le)>(in.value("le"));
        break;
    }
    case 277: {
        auto& out = *static_cast<DecodedDEPBAR3_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.sbidx, 0);
        fill(out.cnt, 1);
        fill(out.scoreboard_list, 2);
        out.le = static_cast<decltype(out.le)>(in.value("le"));
        break;
    }
    case 278: {
        auto& out = *static_cast<DecodedDEPBAR1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.scoreboard_list, 0);
        break;
    }
    case 279: {
        auto& out = *static_cast<DecodedDEPBAR0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        out.le = static_cast<decltype(out.le)>(in.value("le"));
        break;
    }
    case 280: {
        auto& out = *static_cast<DecodedENDCOLLECTIVE1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pp, 0);
        break;
    }
    case 281: {
        auto& out = *static_cast<DecodedAL2P3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Ra_offset, 2);
        out.io = static_cast<decltype(out.io)>(in.value("io"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        break;
    }
    case 282: {
        auto& out = *static_cast<DecodedISBERD3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Ra_offset, 2);
        out.io = static_cast<decltype(out.io)>(in.value("io"));
        out.base = static_cast<decltype(out.base)>(in.value("base"));
        out.skew = static_cast<decltype(out.skew)>(in.value("skew"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        break;
    }
    case 283: {
        auto& out = *static_cast<DecodedPIXLD2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Pu, 1);
        out.mode = static_cast<decltype(out.mode)>(in.value("mode"));
        break;
    }
    case 284: {
        auto& out = *static_cast<DecodedISBEWR3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Ra, 0);
        fill(out.Ra_offset, 1);
        fill(out.Rb, 2);
        out.io = static_cast<decltype(out.io)>(in.value("io"));
        out.base = static_cast<decltype(out.base)>(in.value("base"));
        out.skew = static_cast<decltype(out.skew)>(in.value("skew"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        break;
    }
    case 285: {
        auto& out = *static_cast<DecodedBSYNC2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pp, 0);
        fill(out.barReg, 1);
        out.reliability = static_cast<decltype(out.reliability)>(in.value("reliability"));
        break;
    }
    case 286: {
        auto& out = *static_cast<DecodedBREAK2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pp, 0);
        fill(out.barReg, 1);
        out.reliability = static_cast<decltype(out.reliability)>(in.value("reliability"));
        break;
    }
    case 287: {
        auto& out = *static_cast<DecodedBSSY3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pp, 0);
        fill(out.barReg, 1);
        fill(out.Sa, 2);
        out.rel = static_cast<decltype(out.rel)>(in.value("rel"));
        out.reliability = static_cast<decltype(out.reliability)>(in.value("reliability"));
        break;
    }
    case 288: {
        auto& out = *static_cast<DecodedYIELD1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pp, 0);
        break;
    }
    case 289: {
        auto& out = *static_cast<DecodedBRA2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pp, 0);
        fill(out.sImm, 1);
        out.depth = static_cast<decltype(out.depth)>(in.value("depth"));
        out.cond = static_cast<decltype(out.cond)>(in.value("cond"));
        out.usel = static_cast<decltype(out.usel)>(in.value("usel"));
        out.nottid0 = static_cast<decltype(out.nottid0)>(in.value("nottid0"));
        out.rel = static_cast<decltype(out.rel)>(in.value("rel"));
        break;
    }
    case 290: {
        auto& out = *static_cast<DecodedWARPSYNC1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pp, 0);
        out.all = static_cast<decltype(out.all)>(in.value("all"));
        break;
    }
    case 291: {
        auto& out = *static_cast<DecodedBRX3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pp, 0);
        fill(out.Ra, 1);
        fill(out.Ra_offset, 2);
        out.depth = static_cast<decltype(out.depth)>(in.value("depth"));
        out.rel = static_cast<decltype(out.rel)>(in.value("rel"));
        break;
    }
    case 292: {
        auto& out = *static_cast<DecodedJMP2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pp, 0);
        fill(out.Sa, 1);
        out.depth = static_cast<decltype(out.depth)>(in.value("depth"));
        out.cond = static_cast<decltype(out.cond)>(in.value("cond"));
        out.usel = static_cast<decltype(out.usel)>(in.value("usel"));
        out.rel = static_cast<decltype(out.rel)>(in.value("rel"));
        break;
    }
    case 293: {
        auto& out = *static_cast<DecodedJMX3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pp, 0);
        fill(out.Ra, 1);
        fill(out.Ra_offset, 2);
        out.depth = static_cast<decltype(out.depth)>(in.value("depth"));
        out.rel = static_cast<decltype(out.rel)>(in.value("rel"));
        break;
    }
    case 294: {
        auto& out = *static_cast<DecodedEXIT1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pp, 0);
        out.mode = static_cast<decltype(out.mode)>(in.value("mode"));
        out.no_atexit = static_cast<decltype(out.no_atexit)>(in.value("no_atexit"));
        break;
    }
    case 295: {
        auto& out = *static_cast<DecodedLEPC2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.sImm58, 1);
        out.rel = static_cast<decltype(out.rel)>(in.value("rel"));
        break;
    }
    case 296: {
        auto& out = *static_cast<DecodedRTT0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        break;
    }
    case 297: {
        auto& out = *static_cast<DecodedRET3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pp, 0);
        fill(out.a, 1);
        fill(out.off, 2);
        out.addr = static_cast<decltype(out.addr)>(in.value("addr"));
        out.depth = static_cast<decltype(out.depth)>(in.value("depth"));
        out.rel_imm = static_cast<decltype(out.rel_imm)>(in.value("rel_imm"));
        break;
    }
    case 298: {
        auto& out = *static_cast<DecodedRET2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pp, 0);
        fill(out.a, 1);
        out.addr = static_cast<decltype(out.addr)>(in.value("addr"));
        out.depth = static_cast<decltype(out.depth)>(in.value("depth"));
        break;
    }
    case 299: {
        auto& out = *static_cast<DecodedIDE1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Sb, 0);
        out.action = static_cast<decltype(out.action)>(in.value("action"));
        break;
    }
    case 300: {
        auto& out = *static_cast<DecodedKILL1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pp, 0);
        break;
    }
    case 301: {
        auto& out = *static_cast<DecodedBPT1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Sb, 0);
        out.bpt = static_cast<decltype(out.bpt)>(in.value("bpt"));
        break;
    }
    case 302: {
        auto& out = *static_cast<DecodedNANOSLEEP1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pp, 0);
        out.clear = static_cast<decltype(out.clear)>(in.value("clear"));
        break;
    }
    case 303: {
        auto& out = *static_cast<DecodedLD4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Ra_offset, 2);
        fill(out.Pnz, 3);
        out.e = static_cast<decltype(out.e)>(in.value("e"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sp2 = static_cast<decltype(out.sp2)>(in.value("sp2"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        break;
    }
    case 304: {
        auto& out = *static_cast<DecodedLDL3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Ra_offset, 2);
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        break;
    }
    case 305: {
        auto& out = *static_cast<DecodedLDS3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Ra_offset, 2);
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.stride = static_cast<decltype(out.stride)>(in.value("stride"));
        break;
    }
    case 306: {
        auto& out = *static_cast<DecodedREDG3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Ra, 0);
        fill(out.Ra_offset, 1);
        fill(out.Rb, 2);
        out.e = static_cast<decltype(out.e)>(in.value("e"));
        out.op = static_cast<decltype(out.op)>(in.value("op"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        break;
    }
    case 307: {
        auto& out = *static_cast<DecodedCCTL2_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Ra, 0);
        fill(out.Ra_URb, 1);
        out.e = static_cast<decltype(out.e)>(in.value("e"));
        out.cache = static_cast<decltype(out.cache)>(in.value("cache"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        break;
    }
    case 308: {
        auto& out = *static_cast<DecodedCCTL2_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.a, 0);
        fill(out.off, 1);
        out.e = static_cast<decltype(out.e)>(in.value("e"));
        out.cache = static_cast<decltype(out.cache)>(in.value("cache"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.ldc = static_cast<decltype(out.ldc)>(in.value("ldc"));
        out.depth = static_cast<decltype(out.depth)>(in.value("depth"));
        out.ldcu = static_cast<decltype(out.ldcu)>(in.value("ldcu"));
        break;
    }
    case 309: {
        auto& out = *static_cast<DecodedCCTL3_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Ra, 1);
        fill(out.Ra_URb, 2);
        out.e = static_cast<decltype(out.e)>(in.value("e"));
        out.cache = static_cast<decltype(out.cache)>(in.value("cache"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.qfault = static_cast<decltype(out.qfault)>(in.value("qfault"));
        break;
    }
    case 310: {
        auto& out = *static_cast<DecodedCCTL3_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Ra, 1);
        fill(out.Ra_offset, 2);
        out.e = static_cast<decltype(out.e)>(in.value("e"));
        out.cache = static_cast<decltype(out.cache)>(in.value("cache"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.qfault = static_cast<decltype(out.qfault)>(in.value("qfault"));
        break;
    }
    case 311: {
        auto& out = *static_cast<DecodedCCTL3_2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Ra, 0);
        fill(out.Ra_URb, 1);
        fill(out.sector_count, 2);
        out.e = static_cast<decltype(out.e)>(in.value("e"));
        out.cache = static_cast<decltype(out.cache)>(in.value("cache"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        break;
    }
    case 312: {
        auto& out = *static_cast<DecodedCCTL3_3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Ra, 0);
        fill(out.Ra_offset, 1);
        fill(out.sector_count, 2);
        out.e = static_cast<decltype(out.e)>(in.value("e"));
        out.cache = static_cast<decltype(out.cache)>(in.value("cache"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        break;
    }
    case 313: {
        auto& out = *static_cast<DecodedCCTLL0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        break;
    }
    case 314: {
        auto& out = *static_cast<DecodedCCTLL2_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Ra, 0);
        fill(out.Ra_URb, 1);
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        break;
    }
    case 315: {
        auto& out = *static_cast<DecodedCCTLL2_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Ra, 0);
        fill(out.Ra_offset, 1);
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        break;
    }
    case 316: {
        auto& out = *static_cast<DecodedMEMBAR0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.mmio = static_cast<decltype(out.mmio)>(in.value("mmio"));
        break;
    }
    case 317: {
        auto& out = *static_cast<DecodedSULD5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd, 1);
        fill(out.Ra, 2);
        fill(out.c, 3);
        fill(out.URe, 4);
        out.p = static_cast<decltype(out.p)>(in.value("p"));
        out.dim = static_cast<decltype(out.dim)>(in.value("dim"));
        out.uai = static_cast<decltype(out.uai)>(in.value("uai"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        out.rgba = static_cast<decltype(out.rgba)>(in.value("rgba"));
        out.clamp = static_cast<decltype(out.clamp)>(in.value("clamp"));
        out.d = static_cast<decltype(out.d)>(in.value("d"));
        out.ba = static_cast<decltype(out.ba)>(in.value("ba"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        break;
    }
    case 318: {
        auto& out = *static_cast<DecodedSULD5_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd, 1);
        fill(out.Ra, 2);
        fill(out.bank5, 3);
        fill(out.tsPtrIdx, 4);
        out.p = static_cast<decltype(out.p)>(in.value("p"));
        out.dim = static_cast<decltype(out.dim)>(in.value("dim"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        out.rgba = static_cast<decltype(out.rgba)>(in.value("rgba"));
        out.clamp = static_cast<decltype(out.clamp)>(in.value("clamp"));
        out.d = static_cast<decltype(out.d)>(in.value("d"));
        out.ba = static_cast<decltype(out.ba)>(in.value("ba"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        break;
    }
    case 319: {
        auto& out = *static_cast<DecodedSULD5_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd, 1);
        fill(out.Ra, 2);
        fill(out.URc, 3);
        fill(out.tid8, 4);
        out.p = static_cast<decltype(out.p)>(in.value("p"));
        out.dim = static_cast<decltype(out.dim)>(in.value("dim"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        out.rgba = static_cast<decltype(out.rgba)>(in.value("rgba"));
        out.clamp = static_cast<decltype(out.clamp)>(in.value("clamp"));
        out.d = static_cast<decltype(out.d)>(in.value("d"));
        out.ba = static_cast<decltype(out.ba)>(in.value("ba"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        break;
    }
    case 320: {
        auto& out = *static_cast<DecodedSUST4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Ra, 0);
        fill(out.Rb, 1);
        fill(out.c, 2);
        fill(out.URe, 3);
        out.p = static_cast<decltype(out.p)>(in.value("p"));
        out.dim = static_cast<decltype(out.dim)>(in.value("dim"));
        out.uai = static_cast<decltype(out.uai)>(in.value("uai"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        out.rgba = static_cast<decltype(out.rgba)>(in.value("rgba"));
        out.clamp = static_cast<decltype(out.clamp)>(in.value("clamp"));
        out.d = static_cast<decltype(out.d)>(in.value("d"));
        out.ba = static_cast<decltype(out.ba)>(in.value("ba"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        break;
    }
    case 321: {
        auto& out = *static_cast<DecodedSUST4_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Ra, 0);
        fill(out.Rb, 1);
        fill(out.bank5, 2);
        fill(out.tsPtrIdx, 3);
        out.p = static_cast<decltype(out.p)>(in.value("p"));
        out.dim = static_cast<decltype(out.dim)>(in.value("dim"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        out.rgba = static_cast<decltype(out.rgba)>(in.value("rgba"));
        out.clamp = static_cast<decltype(out.clamp)>(in.value("clamp"));
        out.d = static_cast<decltype(out.d)>(in.value("d"));
        out.ba = static_cast<decltype(out.ba)>(in.value("ba"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        break;
    }
    case 322: {
        auto& out = *static_cast<DecodedSUST4_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Ra, 0);
        fill(out.Rb, 1);
        fill(out.URc, 2);
        fill(out.tid8, 3);
        out.p = static_cast<decltype(out.p)>(in.value("p"));
        out.dim = static_cast<decltype(out.dim)>(in.value("dim"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        out.rgba = static_cast<decltype(out.rgba)>(in.value("rgba"));
        out.clamp = static_cast<decltype(out.clamp)>(in.value("clamp"));
        out.d = static_cast<decltype(out.d)>(in.value("d"));
        out.ba = static_cast<decltype(out.ba)>(in.value("ba"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        break;
    }
    case 323: {
        auto& out = *static_cast<DecodedERRBAR0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        break;
    }
    case 324: {
        auto& out = *static_cast<DecodedLDGDEPBAR0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        break;
    }
    case 325: {
        auto& out = *static_cast<DecodedSUQUERY6*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd, 1);
        fill(out.Ra, 2);
        fill(out.queryType, 3);
        fill(out.c, 4);
        fill(out.URe, 5);
        out.ba = static_cast<decltype(out.ba)>(in.value("ba"));
        out.dim = static_cast<decltype(out.dim)>(in.value("dim"));
        out.uai = static_cast<decltype(out.uai)>(in.value("uai"));
        break;
    }
    case 326: {
        auto& out = *static_cast<DecodedSUQUERY6_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd, 1);
        fill(out.Ra, 2);
        fill(out.queryType, 3);
        fill(out.bank5, 4);
        fill(out.tsPtrIdx, 5);
        out.ba = static_cast<decltype(out.ba)>(in.value("ba"));
        out.dim = static_cast<decltype(out.dim)>(in.value("dim"));
        break;
    }
    case 327: {
        auto& out = *static_cast<DecodedSUQUERY6_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd, 1);
        fill(out.Ra, 2);
        fill(out.queryType, 3);
        fill(out.URc, 4);
        fill(out.tid8, 5);
        out.ba = static_cast<decltype(out.ba)>(in.value("ba"));
        out.dim = static_cast<decltype(out.dim)>(in.value("dim"));
        break;
    }
    case 328: {
        auto& out = *static_cast<DecodedUTMACMDFLUSH1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        break;
    }
    case 329: {
        auto& out = *static_cast<DecodedUTMACCTL1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        out.ivall = static_cast<decltype(out.ivall)>(in.value("ivall"));
        out.one = static_cast<decltype(out.one)>(in.value("one"));
        break;
    }
    case 330: {
        auto& out = *static_cast<DecodedS2UR3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.SRa, 2);
        break;
    }
    case 331: {
        auto& out = *static_cast<DecodedTTUMACROFUSE1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Sb, 0);
        break;
    }
    case 332: {
        auto& out = *static_cast<DecodedBAR0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        out.barname = static_cast<std::uint8_t>(in.value("barname"));
        out.barmode = static_cast<decltype(out.barmode)>(in.value("barmode"));
        out.defer_blocking = static_cast<decltype(out.defer_blocking)>(in.value("defer_blocking"));
        break;
    }
    case 333: {
        auto& out = *static_cast<DecodedCCTL4_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Sa, 0);
        fill(out.Sa_bank, 1);
        fill(out.a, 2);
        fill(out.off, 3);
        out.cache = static_cast<decltype(out.cache)>(in.value("cache"));
        out.ldc = static_cast<decltype(out.ldc)>(in.value("ldc"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.depth = static_cast<decltype(out.depth)>(in.value("depth"));
        out.ldcu = static_cast<decltype(out.ldcu)>(in.value("ldcu"));
        break;
    }
    case 334: {
        auto& out = *static_cast<DecodedCCTL4_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Sa, 0);
        fill(out.URa, 1);
        fill(out.b, 2);
        fill(out.Sa_offset, 3);
        out.cache = static_cast<decltype(out.cache)>(in.value("cache"));
        out.ldc = static_cast<decltype(out.ldc)>(in.value("ldc"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.depth = static_cast<decltype(out.depth)>(in.value("depth"));
        out.ldcu = static_cast<decltype(out.ldcu)>(in.value("ldcu"));
        break;
    }
    case 335: {
        auto& out = *static_cast<DecodedLDC5_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Sa, 1);
        fill(out.Sa_bank, 2);
        fill(out.Ra, 3);
        fill(out.Ra_offset, 4);
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.ad = static_cast<decltype(out.ad)>(in.value("ad"));
        break;
    }
    case 336: {
        auto& out = *static_cast<DecodedLDC5_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Sa, 1);
        fill(out.URa, 2);
        fill(out.Rb, 3);
        fill(out.Sa_offset, 4);
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.ad = static_cast<decltype(out.ad)>(in.value("ad"));
        break;
    }
    case 337: {
        auto& out = *static_cast<DecodedUVIADD4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.URa, 2);
        fill(out.b, 3);
        out.fmt = static_cast<decltype(out.fmt)>(in.value("fmt"));
        out.isat = static_cast<decltype(out.isat)>(in.value("isat"));
        break;
    }
    case 338: {
        auto& out = *static_cast<DecodedUVIMNMX5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.URa, 2);
        fill(out.b, 3);
        fill(out.UPp, 4);
        out.fmt = static_cast<decltype(out.fmt)>(in.value("fmt"));
        out.relu = static_cast<decltype(out.relu)>(in.value("relu"));
        break;
    }
    case 339: {
        auto& out = *static_cast<DecodedUIABS3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.b, 2);
        break;
    }
    case 340: {
        auto& out = *static_cast<DecodedUI2I3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.b, 2);
        out.dstfmt = static_cast<decltype(out.dstfmt)>(in.value("dstfmt"));
        out.srcfmt = static_cast<decltype(out.srcfmt)>(in.value("srcfmt"));
        out.SAT = static_cast<decltype(out.SAT)>(in.value("SAT"));
        break;
    }
    case 341: {
        auto& out = *static_cast<DecodedUI2IP5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.URa, 2);
        fill(out.b, 3);
        fill(out.URc, 4);
        out.dstfmt = static_cast<decltype(out.dstfmt)>(in.value("dstfmt"));
        out.srcfmt = static_cast<decltype(out.srcfmt)>(in.value("srcfmt"));
        out.satrelu = static_cast<decltype(out.satrelu)>(in.value("satrelu"));
        out.extract_limited = static_cast<decltype(out.extract_limited)>(in.value("extract_limited"));
        break;
    }
    case 342: {
        auto& out = *static_cast<DecodedUFMNMX5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.URa, 2);
        fill(out.b, 3);
        fill(out.UPp, 4);
        out.ftz = static_cast<decltype(out.ftz)>(in.value("ftz"));
        out.nan = static_cast<decltype(out.nan)>(in.value("nan"));
        out.xorsign = static_cast<decltype(out.xorsign)>(in.value("xorsign"));
        break;
    }
    case 343: {
        auto& out = *static_cast<DecodedUFMNMX6*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.UPu, 2);
        fill(out.URa, 3);
        fill(out.b, 4);
        fill(out.UPp, 5);
        out.ftz = static_cast<decltype(out.ftz)>(in.value("ftz"));
        out.nan = static_cast<decltype(out.nan)>(in.value("nan"));
        out.xorsign = static_cast<decltype(out.xorsign)>(in.value("xorsign"));
        out.is_A = static_cast<decltype(out.is_A)>(in.value("is_A"));
        break;
    }
    case 344: {
        auto& out = *static_cast<DecodedUFSEL5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.URa, 2);
        fill(out.b, 3);
        fill(out.UPp, 4);
        out.ftz = static_cast<decltype(out.ftz)>(in.value("ftz"));
        break;
    }
    case 345: {
        auto& out = *static_cast<DecodedUFSET5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.URa, 2);
        fill(out.b, 3);
        fill(out.UPp, 4);
        out.bf = static_cast<decltype(out.bf)>(in.value("bf"));
        out.fcomp = static_cast<decltype(out.fcomp)>(in.value("fcomp"));
        out.ftz = static_cast<decltype(out.ftz)>(in.value("ftz"));
        out.bop = static_cast<decltype(out.bop)>(in.value("bop"));
        break;
    }
    case 346: {
        auto& out = *static_cast<DecodedUFSET4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.URa, 2);
        fill(out.b, 3);
        out.bf = static_cast<decltype(out.bf)>(in.value("bf"));
        out.fcomp = static_cast<decltype(out.fcomp)>(in.value("fcomp"));
        out.ftz = static_cast<decltype(out.ftz)>(in.value("ftz"));
        break;
    }
    case 347: {
        auto& out = *static_cast<DecodedUFSETP6*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.UPu, 1);
        fill(out.UPv, 2);
        fill(out.URa, 3);
        fill(out.b, 4);
        fill(out.UPp, 5);
        out.fcomp = static_cast<decltype(out.fcomp)>(in.value("fcomp"));
        out.ftz = static_cast<decltype(out.ftz)>(in.value("ftz"));
        out.bop = static_cast<decltype(out.bop)>(in.value("bop"));
        break;
    }
    case 348: {
        auto& out = *static_cast<DecodedUFSETP4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.UPu, 1);
        fill(out.URa, 2);
        fill(out.b, 3);
        out.fcomp = static_cast<decltype(out.fcomp)>(in.value("fcomp"));
        out.ftz = static_cast<decltype(out.ftz)>(in.value("ftz"));
        break;
    }
    case 349: {
        auto& out = *static_cast<DecodedUFADD4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.URa, 2);
        fill(out.c, 3);
        out.ftz = static_cast<decltype(out.ftz)>(in.value("ftz"));
        out.rnd = static_cast<decltype(out.rnd)>(in.value("rnd"));
        out.sat = static_cast<decltype(out.sat)>(in.value("sat"));
        break;
    }
    case 350: {
        auto& out = *static_cast<DecodedUFHADD4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.URa, 2);
        fill(out.URc, 3);
        out.mode16 = static_cast<decltype(out.mode16)>(in.value("mode16"));
        out.rnd = static_cast<decltype(out.rnd)>(in.value("rnd"));
        out.sat = static_cast<decltype(out.sat)>(in.value("sat"));
        out.extract_a = static_cast<decltype(out.extract_a)>(in.value("extract_a"));
        break;
    }
    case 351: {
        auto& out = *static_cast<DecodedUFFMA5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.URa, 2);
        fill(out.b, 3);
        fill(out.c, 4);
        out.fmz = static_cast<decltype(out.fmz)>(in.value("fmz"));
        out.rnd = static_cast<decltype(out.rnd)>(in.value("rnd"));
        out.sat = static_cast<decltype(out.sat)>(in.value("sat"));
        break;
    }
    case 352: {
        auto& out = *static_cast<DecodedUFHFMA5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.URa, 2);
        fill(out.URb, 3);
        fill(out.URc, 4);
        out.mode16 = static_cast<decltype(out.mode16)>(in.value("mode16"));
        out.rnd = static_cast<decltype(out.rnd)>(in.value("rnd"));
        out.sat = static_cast<decltype(out.sat)>(in.value("sat"));
        out.extract_a = static_cast<decltype(out.extract_a)>(in.value("extract_a"));
        out.extract_b = static_cast<decltype(out.extract_b)>(in.value("extract_b"));
        break;
    }
    case 353: {
        auto& out = *static_cast<DecodedUFMUL4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.URa, 2);
        fill(out.b, 3);
        out.fmz = static_cast<decltype(out.fmz)>(in.value("fmz"));
        out.scale = static_cast<decltype(out.scale)>(in.value("scale"));
        out.rnd = static_cast<decltype(out.rnd)>(in.value("rnd"));
        out.sat = static_cast<decltype(out.sat)>(in.value("sat"));
        break;
    }
    case 354: {
        auto& out = *static_cast<DecodedUF2IP5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.URa, 2);
        fill(out.b, 3);
        fill(out.c, 4);
        out.dstfmt = static_cast<decltype(out.dstfmt)>(in.value("dstfmt"));
        out.srcfmt = static_cast<decltype(out.srcfmt)>(in.value("srcfmt"));
        out.rnd = static_cast<decltype(out.rnd)>(in.value("rnd"));
        out.ntz = static_cast<decltype(out.ntz)>(in.value("ntz"));
        out.relu = static_cast<decltype(out.relu)>(in.value("relu"));
        out.extract = static_cast<decltype(out.extract)>(in.value("extract"));
        break;
    }
    case 355: {
        auto& out = *static_cast<DecodedUI2F3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.b, 2);
        out.dstfmt = static_cast<decltype(out.dstfmt)>(in.value("dstfmt"));
        out.srcfmt = static_cast<decltype(out.srcfmt)>(in.value("srcfmt"));
        out.rnd = static_cast<decltype(out.rnd)>(in.value("rnd"));
        out.hsel = static_cast<decltype(out.hsel)>(in.value("hsel"));
        out.bsel = static_cast<decltype(out.bsel)>(in.value("bsel"));
        break;
    }
    case 356: {
        auto& out = *static_cast<DecodedUF2F3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.b, 2);
        out.ftz = static_cast<decltype(out.ftz)>(in.value("ftz"));
        out.dstfmt_srcfmt = static_cast<decltype(out.dstfmt_srcfmt)>(in.value("dstfmt.srcfmt"));
        out.rnd = static_cast<decltype(out.rnd)>(in.value("rnd"));
        out.hsel = static_cast<decltype(out.hsel)>(in.value("hsel"));
        break;
    }
    case 357: {
        auto& out = *static_cast<DecodedUF2I3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.b, 2);
        out.ftz = static_cast<decltype(out.ftz)>(in.value("ftz"));
        out.dstfmt = static_cast<decltype(out.dstfmt)>(in.value("dstfmt"));
        out.srcfmt = static_cast<decltype(out.srcfmt)>(in.value("srcfmt"));
        out.rnd = static_cast<decltype(out.rnd)>(in.value("rnd"));
        out.ntz = static_cast<decltype(out.ntz)>(in.value("ntz"));
        out.hsel = static_cast<decltype(out.hsel)>(in.value("hsel"));
        break;
    }
    case 358: {
        auto& out = *static_cast<DecodedUFRND3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.b, 2);
        out.ftz = static_cast<decltype(out.ftz)>(in.value("ftz"));
        out.fmt = static_cast<decltype(out.fmt)>(in.value("fmt"));
        out.rnd = static_cast<decltype(out.rnd)>(in.value("rnd"));
        out.hsel = static_cast<decltype(out.hsel)>(in.value("hsel"));
        break;
    }
    case 359: {
        auto& out = *static_cast<DecodedUI2FP3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.b, 2);
        out.dstfmt = static_cast<decltype(out.dstfmt)>(in.value("dstfmt"));
        out.srcfmt = static_cast<decltype(out.srcfmt)>(in.value("srcfmt"));
        out.rnd = static_cast<decltype(out.rnd)>(in.value("rnd"));
        break;
    }
    case 360: {
        auto& out = *static_cast<DecodedUIMNMX8*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.UPu, 1);
        fill(out.UPv, 2);
        fill(out.URd, 3);
        fill(out.URa, 4);
        fill(out.b, 5);
        fill(out.UPp, 6);
        fill(out.UPq, 7);
        out.fmt = static_cast<decltype(out.fmt)>(in.value("fmt"));
        break;
    }
    case 361: {
        auto& out = *static_cast<DecodedUIMNMX7*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.UPu, 1);
        fill(out.UPv, 2);
        fill(out.URd, 3);
        fill(out.URa, 4);
        fill(out.b, 5);
        fill(out.UPp, 6);
        out.fmt = static_cast<decltype(out.fmt)>(in.value("fmt"));
        break;
    }
    case 362: {
        auto& out = *static_cast<DecodedUSEL5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.URa, 2);
        fill(out.b, 3);
        fill(out.UPp, 4);
        out.size = static_cast<decltype(out.size)>(in.value("size"));
        break;
    }
    case 363: {
        auto& out = *static_cast<DecodedUISETP6*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.UPu, 1);
        fill(out.UPv, 2);
        fill(out.URa, 3);
        fill(out.b, 4);
        fill(out.UPp, 5);
        out.icmp = static_cast<decltype(out.icmp)>(in.value("icmp"));
        out.fmt = static_cast<decltype(out.fmt)>(in.value("fmt"));
        out.bop = static_cast<decltype(out.bop)>(in.value("bop"));
        break;
    }
    case 364: {
        auto& out = *static_cast<DecodedUISETP7*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.UPu, 1);
        fill(out.UPv, 2);
        fill(out.URa, 3);
        fill(out.b, 4);
        fill(out.UPp, 5);
        fill(out.UPr, 6);
        out.icmp = static_cast<decltype(out.icmp)>(in.value("icmp"));
        out.fmt = static_cast<decltype(out.fmt)>(in.value("fmt"));
        out.bop = static_cast<decltype(out.bop)>(in.value("bop"));
        out.ex = static_cast<decltype(out.ex)>(in.value("ex"));
        break;
    }
    case 365: {
        auto& out = *static_cast<DecodedUISETP4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.UPu, 1);
        fill(out.URa, 2);
        fill(out.b, 3);
        out.icmp = static_cast<decltype(out.icmp)>(in.value("icmp"));
        out.fmt = static_cast<decltype(out.fmt)>(in.value("fmt"));
        break;
    }
    case 366: {
        auto& out = *static_cast<DecodedUISETP5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.UPu, 1);
        fill(out.URa, 2);
        fill(out.b, 3);
        fill(out.UPr, 4);
        out.icmp = static_cast<decltype(out.icmp)>(in.value("icmp"));
        out.fmt = static_cast<decltype(out.fmt)>(in.value("fmt"));
        out.ex = static_cast<decltype(out.ex)>(in.value("ex"));
        break;
    }
    case 367: {
        auto& out = *static_cast<DecodedUIADD37*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.UPu, 2);
        fill(out.UPv, 3);
        fill(out.URa, 4);
        fill(out.b, 5);
        fill(out.URc, 6);
        break;
    }
    case 368: {
        auto& out = *static_cast<DecodedUIADD39*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.UPu, 2);
        fill(out.UPv, 3);
        fill(out.URa, 4);
        fill(out.b, 5);
        fill(out.URc, 6);
        fill(out.UPp, 7);
        fill(out.UPq, 8);
        out.X = static_cast<decltype(out.X)>(in.value("X"));
        break;
    }
    case 369: {
        auto& out = *static_cast<DecodedULEA7_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.UPu, 2);
        fill(out.URa, 3);
        fill(out.b, 4);
        fill(out.c, 5);
        fill(out.scaleU5, 6);
        out.hilo = static_cast<decltype(out.hilo)>(in.value("hilo"));
        break;
    }
    case 370: {
        auto& out = *static_cast<DecodedULEA7_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.UPu, 2);
        fill(out.URa, 3);
        fill(out.b, 4);
        fill(out.scaleU5, 5);
        fill(out.UPp, 6);
        out.hilo = static_cast<decltype(out.hilo)>(in.value("hilo"));
        out.X = static_cast<decltype(out.X)>(in.value("X"));
        out.sx32 = static_cast<decltype(out.sx32)>(in.value("sx32"));
        break;
    }
    case 371: {
        auto& out = *static_cast<DecodedULEA6*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.UPu, 2);
        fill(out.URa, 3);
        fill(out.b, 4);
        fill(out.scaleU5, 5);
        out.hilo = static_cast<decltype(out.hilo)>(in.value("hilo"));
        out.sx32 = static_cast<decltype(out.sx32)>(in.value("sx32"));
        break;
    }
    case 372: {
        auto& out = *static_cast<DecodedULEA8*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.UPu, 2);
        fill(out.URa, 3);
        fill(out.b, 4);
        fill(out.c, 5);
        fill(out.scaleU5, 6);
        fill(out.UPp, 7);
        out.hilo = static_cast<decltype(out.hilo)>(in.value("hilo"));
        out.X = static_cast<decltype(out.X)>(in.value("X"));
        break;
    }
    case 373: {
        auto& out = *static_cast<DecodedULOP6*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.UPu, 1);
        fill(out.URd, 2);
        fill(out.URa, 3);
        fill(out.b, 4);
        fill(out.UPp, 5);
        out.lop = static_cast<decltype(out.lop)>(in.value("lop"));
        out.pop = static_cast<decltype(out.pop)>(in.value("pop"));
        break;
    }
    case 374: {
        auto& out = *static_cast<DecodedULOP5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.UPu, 1);
        fill(out.URd, 2);
        fill(out.URa, 3);
        fill(out.b, 4);
        out.lop = static_cast<decltype(out.lop)>(in.value("lop"));
        out.pop = static_cast<decltype(out.pop)>(in.value("pop"));
        break;
    }
    case 375: {
        auto& out = *static_cast<DecodedULOP38*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.UPu, 1);
        fill(out.URd, 2);
        fill(out.URa, 3);
        fill(out.b, 4);
        fill(out.URc, 5);
        fill(out.imm8, 6);
        fill(out.UPp, 7);
        out.lut = static_cast<decltype(out.lut)>(in.value("lut"));
        out.pop = static_cast<decltype(out.pop)>(in.value("pop"));
        break;
    }
    case 376: {
        auto& out = *static_cast<DecodedULOP37_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.UPu, 1);
        fill(out.URd, 2);
        fill(out.URa, 3);
        fill(out.b, 4);
        fill(out.URc, 5);
        fill(out.UPp, 6);
        out.lop = static_cast<decltype(out.lop)>(in.value("lop"));
        out.pop = static_cast<decltype(out.pop)>(in.value("pop"));
        break;
    }
    case 377: {
        auto& out = *static_cast<DecodedULOP37_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.UPu, 1);
        fill(out.URd, 2);
        fill(out.URa, 3);
        fill(out.b, 4);
        fill(out.URc, 5);
        fill(out.imm8, 6);
        out.lut = static_cast<decltype(out.lut)>(in.value("lut"));
        out.pop = static_cast<decltype(out.pop)>(in.value("pop"));
        break;
    }
    case 378: {
        auto& out = *static_cast<DecodedULOP36*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.UPu, 1);
        fill(out.URd, 2);
        fill(out.URa, 3);
        fill(out.b, 4);
        fill(out.URc, 5);
        out.lop = static_cast<decltype(out.lop)>(in.value("lop"));
        out.pop = static_cast<decltype(out.pop)>(in.value("pop"));
        break;
    }
    case 379: {
        auto& out = *static_cast<DecodedUPRMT5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.URa, 2);
        fill(out.b, 3);
        fill(out.URc, 4);
        out.idx = static_cast<decltype(out.idx)>(in.value("idx"));
        break;
    }
    case 380: {
        auto& out = *static_cast<DecodedUIADD3_647*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.UPu, 2);
        fill(out.UPv, 3);
        fill(out.URa, 4);
        fill(out.b, 5);
        fill(out.URc, 6);
        break;
    }
    case 381: {
        auto& out = *static_cast<DecodedUIADD3_649*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.UPu, 2);
        fill(out.UPv, 3);
        fill(out.URa, 4);
        fill(out.b, 5);
        fill(out.URc, 6);
        fill(out.UPp, 7);
        fill(out.UPq, 8);
        out.X = static_cast<decltype(out.X)>(in.value("X"));
        break;
    }
    case 382: {
        auto& out = *static_cast<DecodedUSHF5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.URa, 2);
        fill(out.b, 3);
        fill(out.c, 4);
        out.dir = static_cast<decltype(out.dir)>(in.value("dir"));
        out.cw = static_cast<decltype(out.cw)>(in.value("cw"));
        out.fmt = static_cast<decltype(out.fmt)>(in.value("fmt"));
        out.hilo = static_cast<decltype(out.hilo)>(in.value("hilo"));
        break;
    }
    case 383: {
        auto& out = *static_cast<DecodedUSHL4_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.Sa, 2);
        fill(out.URb, 3);
        out.cw = static_cast<decltype(out.cw)>(in.value("cw"));
        break;
    }
    case 384: {
        auto& out = *static_cast<DecodedUSHL4_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.URa, 2);
        fill(out.b, 3);
        out.cw = static_cast<decltype(out.cw)>(in.value("cw"));
        break;
    }
    case 385: {
        auto& out = *static_cast<DecodedUSHR4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.URa, 2);
        fill(out.b, 3);
        out.cw = static_cast<decltype(out.cw)>(in.value("cw"));
        out.fmt = static_cast<decltype(out.fmt)>(in.value("fmt"));
        break;
    }
    case 386: {
        auto& out = *static_cast<DecodedUSGXT4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.URa, 2);
        fill(out.b, 3);
        out.cw = static_cast<decltype(out.cw)>(in.value("cw"));
        out.fmt = static_cast<decltype(out.fmt)>(in.value("fmt"));
        break;
    }
    case 387: {
        auto& out = *static_cast<DecodedUBMSK4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.URa, 2);
        fill(out.b, 3);
        out.cw = static_cast<decltype(out.cw)>(in.value("cw"));
        break;
    }
    case 388: {
        auto& out = *static_cast<DecodedUIMAD5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.URa, 2);
        fill(out.b, 3);
        fill(out.c, 4);
        out.wide = static_cast<decltype(out.wide)>(in.value("wide"));
        out.fmt = static_cast<decltype(out.fmt)>(in.value("fmt"));
        break;
    }
    case 389: {
        auto& out = *static_cast<DecodedUIMAD6_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.UPu, 2);
        fill(out.URa, 3);
        fill(out.b, 4);
        fill(out.URc, 5);
        out.wide = static_cast<decltype(out.wide)>(in.value("wide"));
        out.fmt = static_cast<decltype(out.fmt)>(in.value("fmt"));
        break;
    }
    case 390: {
        auto& out = *static_cast<DecodedUIMAD6_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.URa, 2);
        fill(out.b, 3);
        fill(out.c, 4);
        fill(out.UPp, 5);
        out.wide = static_cast<decltype(out.wide)>(in.value("wide"));
        out.fmt = static_cast<decltype(out.fmt)>(in.value("fmt"));
        out.X = static_cast<decltype(out.X)>(in.value("X"));
        break;
    }
    case 391: {
        auto& out = *static_cast<DecodedUIMAD7*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.UPu, 2);
        fill(out.URa, 3);
        fill(out.b, 4);
        fill(out.URc, 5);
        fill(out.UPp, 6);
        out.wide = static_cast<decltype(out.wide)>(in.value("wide"));
        out.fmt = static_cast<decltype(out.fmt)>(in.value("fmt"));
        out.X = static_cast<decltype(out.X)>(in.value("X"));
        break;
    }
    case 392: {
        auto& out = *static_cast<DecodedUF2FP3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.b, 2);
        out.relu = static_cast<decltype(out.relu)>(in.value("relu"));
        out.dstfmt = static_cast<decltype(out.dstfmt)>(in.value("dstfmt"));
        out.srcfmt = static_cast<decltype(out.srcfmt)>(in.value("srcfmt"));
        out.merge = static_cast<decltype(out.merge)>(in.value("merge"));
        out.rndMode = static_cast<decltype(out.rndMode)>(in.value("rndMode"));
        out.extract = static_cast<decltype(out.extract)>(in.value("extract"));
        out.satfinite = static_cast<decltype(out.satfinite)>(in.value("satfinite"));
        break;
    }
    case 393: {
        auto& out = *static_cast<DecodedUF2FP4_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.URa, 2);
        fill(out.b, 3);
        out.satfinite = static_cast<decltype(out.satfinite)>(in.value("satfinite"));
        out.relu = static_cast<decltype(out.relu)>(in.value("relu"));
        out.dstfmt = static_cast<decltype(out.dstfmt)>(in.value("dstfmt"));
        out.srcfmt = static_cast<decltype(out.srcfmt)>(in.value("srcfmt"));
        out.merge = static_cast<decltype(out.merge)>(in.value("merge"));
        out.rndMode = static_cast<decltype(out.rndMode)>(in.value("rndMode"));
        out.dfmt_sfmt = static_cast<decltype(out.dfmt_sfmt)>(in.value("dfmt.sfmt"));
        break;
    }
    case 394: {
        auto& out = *static_cast<DecodedUF2FP4_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.b, 2);
        fill(out.c, 3);
        out.satfinite = static_cast<decltype(out.satfinite)>(in.value("satfinite"));
        out.relu = static_cast<decltype(out.relu)>(in.value("relu"));
        out.dstfmt = static_cast<decltype(out.dstfmt)>(in.value("dstfmt"));
        out.srcfmt = static_cast<decltype(out.srcfmt)>(in.value("srcfmt"));
        out.merge = static_cast<decltype(out.merge)>(in.value("merge"));
        out.rndMode = static_cast<decltype(out.rndMode)>(in.value("rndMode"));
        out.extract = static_cast<decltype(out.extract)>(in.value("extract"));
        out.dfmt_sfmt = static_cast<decltype(out.dfmt_sfmt)>(in.value("dfmt.sfmt"));
        break;
    }
    case 395: {
        auto& out = *static_cast<DecodedUF2FP5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.URa, 2);
        fill(out.b, 3);
        fill(out.c, 4);
        out.satfinite = static_cast<decltype(out.satfinite)>(in.value("satfinite"));
        out.relu = static_cast<decltype(out.relu)>(in.value("relu"));
        out.dstfmt = static_cast<decltype(out.dstfmt)>(in.value("dstfmt"));
        out.srcfmt = static_cast<decltype(out.srcfmt)>(in.value("srcfmt"));
        out.merge = static_cast<decltype(out.merge)>(in.value("merge"));
        out.rndMode = static_cast<decltype(out.rndMode)>(in.value("rndMode"));
        out.extract = static_cast<decltype(out.extract)>(in.value("extract"));
        break;
    }
    case 396: {
        auto& out = *static_cast<DecodedUFLO4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.UPu, 2);
        fill(out.b, 3);
        out.fmt = static_cast<decltype(out.fmt)>(in.value("fmt"));
        out.sh = static_cast<decltype(out.sh)>(in.value("sh"));
        break;
    }
    case 397: {
        auto& out = *static_cast<DecodedUBREV3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.b, 2);
        break;
    }
    case 398: {
        auto& out = *static_cast<DecodedUPOPC3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.b, 2);
        break;
    }
    case 399: {
        auto& out = *static_cast<DecodedLDCU7*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd2, 1);
        fill(out.URd, 2);
        fill(out.URa, 3);
        fill(out.Sa_offset, 4);
        fill(out.word_mask, 5);
        fill(out.UPp, 6);
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        break;
    }
    case 400: {
        auto& out = *static_cast<DecodedLDCU6_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.Sa, 2);
        fill(out.Sa_bank, 3);
        fill(out.URa, 4);
        fill(out.Sa_offset, 5);
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.texunpack = static_cast<decltype(out.texunpack)>(in.value("texunpack"));
        break;
    }
    case 401: {
        auto& out = *static_cast<DecodedLDCU6_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.Sa, 2);
        fill(out.URa, 3);
        fill(out.URb, 4);
        fill(out.Sa_offset, 5);
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.texunpack = static_cast<decltype(out.texunpack)>(in.value("texunpack"));
        break;
    }
    case 402: {
        auto& out = *static_cast<DecodedLDCU6_2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd2, 1);
        fill(out.URd, 2);
        fill(out.URa, 3);
        fill(out.Sa_offset, 4);
        fill(out.word_mask, 5);
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        break;
    }
    case 403: {
        auto& out = *static_cast<DecodedLDTRAM4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.srcAttr, 1);
        fill(out.URa, 2);
        fill(out.URa_offset, 3);
        out.mode = static_cast<decltype(out.mode)>(in.value("mode"));
        break;
    }
    case 404: {
        auto& out = *static_cast<DecodedSYNCS6*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.URa, 2);
        fill(out.URa_offset, 3);
        fill(out.URb, 4);
        fill(out.URc, 5);
        out.emuop = static_cast<decltype(out.emuop)>(in.value("emuop"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        break;
    }
    case 405: {
        auto& out = *static_cast<DecodedUTMALDG4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URb, 1);
        fill(out.URa, 2);
        fill(out.URc, 3);
        out.dim = static_cast<decltype(out.dim)>(in.value("dim"));
        out.mode = static_cast<decltype(out.mode)>(in.value("mode"));
        out.multicast = static_cast<decltype(out.multicast)>(in.value("multicast"));
        out.cluster_sz = static_cast<decltype(out.cluster_sz)>(in.value("cluster_sz"));
        out.one = static_cast<decltype(out.one)>(in.value("one"));
        out.im2col = static_cast<decltype(out.im2col)>(in.value("im2col"));
        break;
    }
    case 406: {
        auto& out = *static_cast<DecodedUTMALDG6*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URb, 1);
        fill(out.URa, 2);
        fill(out.URc, 3);
        fill(out.desc, 4);
        fill(out.URe, 5);
        out.dim = static_cast<decltype(out.dim)>(in.value("dim"));
        out.mode = static_cast<decltype(out.mode)>(in.value("mode"));
        out.multicast = static_cast<decltype(out.multicast)>(in.value("multicast"));
        out.cluster_sz = static_cast<decltype(out.cluster_sz)>(in.value("cluster_sz"));
        out.one = static_cast<decltype(out.one)>(in.value("one"));
        out.im2col = static_cast<decltype(out.im2col)>(in.value("im2col"));
        break;
    }
    case 407: {
        auto& out = *static_cast<DecodedUTMASTG3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URb, 1);
        fill(out.URa, 2);
        out.dim = static_cast<decltype(out.dim)>(in.value("dim"));
        out.mode = static_cast<decltype(out.mode)>(in.value("mode"));
        out.one = static_cast<decltype(out.one)>(in.value("one"));
        out.im2col = static_cast<decltype(out.im2col)>(in.value("im2col"));
        break;
    }
    case 408: {
        auto& out = *static_cast<DecodedUTMASTG5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URb, 1);
        fill(out.URa, 2);
        fill(out.desc, 3);
        fill(out.URe, 4);
        out.dim = static_cast<decltype(out.dim)>(in.value("dim"));
        out.mode = static_cast<decltype(out.mode)>(in.value("mode"));
        out.one = static_cast<decltype(out.one)>(in.value("one"));
        out.im2col = static_cast<decltype(out.im2col)>(in.value("im2col"));
        break;
    }
    case 409: {
        auto& out = *static_cast<DecodedUTMAREDG3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URb, 1);
        fill(out.URa, 2);
        out.dim = static_cast<decltype(out.dim)>(in.value("dim"));
        out.mode = static_cast<decltype(out.mode)>(in.value("mode"));
        out.op = static_cast<decltype(out.op)>(in.value("op"));
        out.one = static_cast<decltype(out.one)>(in.value("one"));
        out.im2col = static_cast<decltype(out.im2col)>(in.value("im2col"));
        break;
    }
    case 410: {
        auto& out = *static_cast<DecodedUTMAREDG5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URb, 1);
        fill(out.URa, 2);
        fill(out.desc, 3);
        fill(out.URe, 4);
        out.dim = static_cast<decltype(out.dim)>(in.value("dim"));
        out.mode = static_cast<decltype(out.mode)>(in.value("mode"));
        out.op = static_cast<decltype(out.op)>(in.value("op"));
        out.one = static_cast<decltype(out.one)>(in.value("one"));
        out.im2col = static_cast<decltype(out.im2col)>(in.value("im2col"));
        break;
    }
    case 411: {
        auto& out = *static_cast<DecodedUTMAPF4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URb, 1);
        fill(out.URa, 2);
        fill(out.URc, 3);
        out.cache = static_cast<decltype(out.cache)>(in.value("cache"));
        out.dim = static_cast<decltype(out.dim)>(in.value("dim"));
        out.mode = static_cast<decltype(out.mode)>(in.value("mode"));
        out.one = static_cast<decltype(out.one)>(in.value("one"));
        out.im2col = static_cast<decltype(out.im2col)>(in.value("im2col"));
        break;
    }
    case 412: {
        auto& out = *static_cast<DecodedUTMAPF6*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URb, 1);
        fill(out.URa, 2);
        fill(out.URc, 3);
        fill(out.desc, 4);
        fill(out.URe, 5);
        out.cache = static_cast<decltype(out.cache)>(in.value("cache"));
        out.dim = static_cast<decltype(out.dim)>(in.value("dim"));
        out.mode = static_cast<decltype(out.mode)>(in.value("mode"));
        out.one = static_cast<decltype(out.one)>(in.value("one"));
        out.im2col = static_cast<decltype(out.im2col)>(in.value("im2col"));
        break;
    }
    case 413: {
        auto& out = *static_cast<DecodedUBLKCP4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URb, 1);
        fill(out.URa, 2);
        fill(out.URc, 3);
        out.dst = static_cast<decltype(out.dst)>(in.value("dst"));
        out.src = static_cast<decltype(out.src)>(in.value("src"));
        out.multicast = static_cast<decltype(out.multicast)>(in.value("multicast"));
        out.byte_mask = static_cast<decltype(out.byte_mask)>(in.value("byte_mask"));
        out.sp2 = static_cast<decltype(out.sp2)>(in.value("sp2"));
        out.seq = static_cast<decltype(out.seq)>(in.value("seq"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.one = static_cast<decltype(out.one)>(in.value("one"));
        out.counted = static_cast<decltype(out.counted)>(in.value("counted"));
        break;
    }
    case 414: {
        auto& out = *static_cast<DecodedUBLKCP6*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URb, 1);
        fill(out.URa, 2);
        fill(out.URc, 3);
        fill(out.desc, 4);
        fill(out.URe, 5);
        out.dst = static_cast<decltype(out.dst)>(in.value("dst"));
        out.src = static_cast<decltype(out.src)>(in.value("src"));
        out.multicast = static_cast<decltype(out.multicast)>(in.value("multicast"));
        out.byte_mask = static_cast<decltype(out.byte_mask)>(in.value("byte_mask"));
        out.sp2 = static_cast<decltype(out.sp2)>(in.value("sp2"));
        out.seq = static_cast<decltype(out.seq)>(in.value("seq"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.one = static_cast<decltype(out.one)>(in.value("one"));
        out.counted = static_cast<decltype(out.counted)>(in.value("counted"));
        break;
    }
    case 415: {
        auto& out = *static_cast<DecodedUBLKRED4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URb, 1);
        fill(out.URa, 2);
        fill(out.URc, 3);
        out.dst = static_cast<decltype(out.dst)>(in.value("dst"));
        out.src = static_cast<decltype(out.src)>(in.value("src"));
        out.op = static_cast<decltype(out.op)>(in.value("op"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.one = static_cast<decltype(out.one)>(in.value("one"));
        out.counted = static_cast<decltype(out.counted)>(in.value("counted"));
        break;
    }
    case 416: {
        auto& out = *static_cast<DecodedUBLKRED6*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URb, 1);
        fill(out.URa, 2);
        fill(out.URc, 3);
        fill(out.desc, 4);
        fill(out.URe, 5);
        out.dst = static_cast<decltype(out.dst)>(in.value("dst"));
        out.src = static_cast<decltype(out.src)>(in.value("src"));
        out.op = static_cast<decltype(out.op)>(in.value("op"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.one = static_cast<decltype(out.one)>(in.value("one"));
        out.counted = static_cast<decltype(out.counted)>(in.value("counted"));
        break;
    }
    case 417: {
        auto& out = *static_cast<DecodedUBLKPF3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URa, 1);
        fill(out.URc, 2);
        out.cache = static_cast<decltype(out.cache)>(in.value("cache"));
        out.one = static_cast<decltype(out.one)>(in.value("one"));
        break;
    }
    case 418: {
        auto& out = *static_cast<DecodedUBLKPF5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URa, 1);
        fill(out.URc, 2);
        fill(out.desc, 3);
        fill(out.URe, 4);
        out.cache = static_cast<decltype(out.cache)>(in.value("cache"));
        out.one = static_cast<decltype(out.one)>(in.value("one"));
        break;
    }
    case 419: {
        auto& out = *static_cast<DecodedUCGABARSET2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URb, 1);
        break;
    }
    case 420: {
        auto& out = *static_cast<DecodedUCGABAR_SET2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URb, 1);
        break;
    }
    case 421: {
        auto& out = *static_cast<DecodedUSETMAXREG3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.UPu, 1);
        fill(out.b, 2);
        out.mode = static_cast<decltype(out.mode)>(in.value("mode"));
        out.pool = static_cast<decltype(out.pool)>(in.value("pool"));
        break;
    }
    case 422: {
        auto& out = *static_cast<DecodedUSETMAXREG2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.b, 1);
        out.mode = static_cast<decltype(out.mode)>(in.value("mode"));
        out.pool = static_cast<decltype(out.pool)>(in.value("pool"));
        break;
    }
    case 423: {
        auto& out = *static_cast<DecodedUSETSHMSZ2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.b, 1);
        break;
    }
    case 424: {
        auto& out = *static_cast<DecodedUGETNEXTWORKID3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URa, 1);
        fill(out.URb, 2);
        out.cast = static_cast<decltype(out.cast)>(in.value("cast"));
        out.one = static_cast<decltype(out.one)>(in.value("one"));
        break;
    }
    case 425: {
        auto& out = *static_cast<DecodedUMEMSETS5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URa, 1);
        fill(out.URa_offset, 2);
        fill(out.URb, 3);
        fill(out.URc, 4);
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        break;
    }
    case 426: {
        auto& out = *static_cast<DecodedULEPC2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        break;
    }
    case 427: {
        auto& out = *static_cast<DecodedMOV4_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.indexURb, 1);
        fill(out.URb, 2);
        fill(out.PixMaskU04, 3);
        break;
    }
    case 428: {
        auto& out = *static_cast<DecodedMOV4_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.indexURd, 0);
        fill(out.URd, 1);
        fill(out.b, 2);
        fill(out.PixMaskU04, 3);
        break;
    }
    case 429: {
        auto& out = *static_cast<DecodedIPA6*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Pu, 1);
        fill(out.srcAttr, 2);
        fill(out.URa, 3);
        fill(out.URa_offset, 4);
        fill(out.b, 5);
        out.ipaop = static_cast<decltype(out.ipaop)>(in.value("ipaop"));
        out.msi = static_cast<decltype(out.msi)>(in.value("msi"));
        break;
    }
    case 430: {
        auto& out = *static_cast<DecodedBRA3_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pp, 0);
        fill(out.UPq, 1);
        fill(out.sImm, 2);
        out.depth = static_cast<decltype(out.depth)>(in.value("depth"));
        out.cond = static_cast<decltype(out.cond)>(in.value("cond"));
        out.usel = static_cast<decltype(out.usel)>(in.value("usel"));
        out.rel = static_cast<decltype(out.rel)>(in.value("rel"));
        break;
    }
    case 431: {
        auto& out = *static_cast<DecodedBRA3_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pp, 0);
        fill(out.URb, 1);
        fill(out.sImm, 2);
        out.depth = static_cast<decltype(out.depth)>(in.value("depth"));
        out.cond = static_cast<decltype(out.cond)>(in.value("cond"));
        out.rel = static_cast<decltype(out.rel)>(in.value("rel"));
        break;
    }
    case 432: {
        auto& out = *static_cast<DecodedJMP3_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pp, 0);
        fill(out.UPq, 1);
        fill(out.Sa, 2);
        out.depth = static_cast<decltype(out.depth)>(in.value("depth"));
        out.cond = static_cast<decltype(out.cond)>(in.value("cond"));
        out.usel = static_cast<decltype(out.usel)>(in.value("usel"));
        out.rel = static_cast<decltype(out.rel)>(in.value("rel"));
        break;
    }
    case 433: {
        auto& out = *static_cast<DecodedJMP3_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pp, 0);
        fill(out.URb, 1);
        fill(out.Sa, 2);
        out.depth = static_cast<decltype(out.depth)>(in.value("depth"));
        out.cond = static_cast<decltype(out.cond)>(in.value("cond"));
        out.rel = static_cast<decltype(out.rel)>(in.value("rel"));
        break;
    }
    case 434: {
        auto& out = *static_cast<DecodedSYNCS5_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Ra, 1);
        fill(out.Ra_URc, 2);
        fill(out.Ra_offset, 3);
        fill(out.Rb, 4);
        out.op = static_cast<decltype(out.op)>(in.value("op"));
        out.bartype = static_cast<decltype(out.bartype)>(in.value("bartype"));
        out.wait = static_cast<decltype(out.wait)>(in.value("wait"));
        break;
    }
    case 435: {
        auto& out = *static_cast<DecodedSYNCS5_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Ra_URc, 2);
        fill(out.Ra_offset, 3);
        fill(out.Rb, 4);
        out.op = static_cast<decltype(out.op)>(in.value("op"));
        out.bartype = static_cast<decltype(out.bartype)>(in.value("bartype"));
        out.retval = static_cast<decltype(out.retval)>(in.value("retval"));
        out.optout = static_cast<decltype(out.optout)>(in.value("optout"));
        out.paramtype = static_cast<decltype(out.paramtype)>(in.value("paramtype"));
        break;
    }
    case 436: {
        auto& out = *static_cast<DecodedSYNCS5_2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.URa, 2);
        fill(out.URa_offset, 3);
        fill(out.URb, 4);
        out.emuop = static_cast<decltype(out.emuop)>(in.value("emuop"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        break;
    }
    case 437: {
        auto& out = *static_cast<DecodedLDCU8_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd2, 1);
        fill(out.URd, 2);
        fill(out.Sa, 3);
        fill(out.Sa_bank, 4);
        fill(out.URa, 5);
        fill(out.Sa_offset, 6);
        fill(out.word_mask, 7);
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        break;
    }
    case 438: {
        auto& out = *static_cast<DecodedLDCU8_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd2, 1);
        fill(out.URd, 2);
        fill(out.Sa, 3);
        fill(out.URa, 4);
        fill(out.URb, 5);
        fill(out.Sa_offset, 6);
        fill(out.word_mask, 7);
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        break;
    }
    case 439: {
        auto& out = *static_cast<DecodedSYNCS4_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Ra_URc, 2);
        fill(out.Ra_offset, 3);
        out.cctl_mode = static_cast<decltype(out.cctl_mode)>(in.value("cctl_mode"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.watch = static_cast<decltype(out.watch)>(in.value("watch"));
        break;
    }
    case 440: {
        auto& out = *static_cast<DecodedSYNCS4_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.URa, 2);
        fill(out.URa_offset, 3);
        out.emuop = static_cast<decltype(out.emuop)>(in.value("emuop"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        break;
    }
    case 441: {
        auto& out = *static_cast<DecodedSYNCS4_2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Ra, 0);
        fill(out.Ra_URc, 1);
        fill(out.Ra_offset, 2);
        fill(out.Rb, 3);
        out.op = static_cast<decltype(out.op)>(in.value("op"));
        out.bartype = static_cast<decltype(out.bartype)>(in.value("bartype"));
        out.retval = static_cast<decltype(out.retval)>(in.value("retval"));
        break;
    }
    case 442: {
        auto& out = *static_cast<DecodedUTMALDG3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URb, 1);
        fill(out.URa, 2);
        out.dim = static_cast<decltype(out.dim)>(in.value("dim"));
        out.mode = static_cast<decltype(out.mode)>(in.value("mode"));
        out.cluster_sz = static_cast<decltype(out.cluster_sz)>(in.value("cluster_sz"));
        out.one = static_cast<decltype(out.one)>(in.value("one"));
        break;
    }
    case 443: {
        auto& out = *static_cast<DecodedUTMALDG5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URb, 1);
        fill(out.URa, 2);
        fill(out.desc, 3);
        fill(out.URe, 4);
        out.dim = static_cast<decltype(out.dim)>(in.value("dim"));
        out.mode = static_cast<decltype(out.mode)>(in.value("mode"));
        out.cluster_sz = static_cast<decltype(out.cluster_sz)>(in.value("cluster_sz"));
        out.one = static_cast<decltype(out.one)>(in.value("one"));
        break;
    }
    case 444: {
        auto& out = *static_cast<DecodedUTMAPF3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URb, 1);
        fill(out.URa, 2);
        out.cache = static_cast<decltype(out.cache)>(in.value("cache"));
        out.dim = static_cast<decltype(out.dim)>(in.value("dim"));
        out.mode = static_cast<decltype(out.mode)>(in.value("mode"));
        out.one = static_cast<decltype(out.one)>(in.value("one"));
        break;
    }
    case 445: {
        auto& out = *static_cast<DecodedUTMAPF5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URb, 1);
        fill(out.URa, 2);
        fill(out.desc, 3);
        fill(out.URe, 4);
        out.cache = static_cast<decltype(out.cache)>(in.value("cache"));
        out.dim = static_cast<decltype(out.dim)>(in.value("dim"));
        out.mode = static_cast<decltype(out.mode)>(in.value("mode"));
        out.one = static_cast<decltype(out.one)>(in.value("one"));
        break;
    }
    case 446: {
        auto& out = *static_cast<DecodedUCGABARGET2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        break;
    }
    case 447: {
        auto& out = *static_cast<DecodedUCGABAR_GET2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        break;
    }
    case 448: {
        auto& out = *static_cast<DecodedELECT2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.URd, 1);
        out.ignoreKill = static_cast<decltype(out.ignoreKill)>(in.value("ignoreKill"));
        break;
    }
    case 449: {
        auto& out = *static_cast<DecodedLDSM4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Ra_URb, 2);
        fill(out.Ra_offset, 3);
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.mode = static_cast<decltype(out.mode)>(in.value("mode"));
        out.num = static_cast<decltype(out.num)>(in.value("num"));
        out.pseudo_op = static_cast<decltype(out.pseudo_op)>(in.value("pseudo_op"));
        break;
    }
    case 450: {
        auto& out = *static_cast<DecodedSTSM4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Ra, 0);
        fill(out.Ra_URc, 1);
        fill(out.Ra_offset, 2);
        fill(out.Rb, 3);
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.mode = static_cast<decltype(out.mode)>(in.value("mode"));
        out.num = static_cast<decltype(out.num)>(in.value("num"));
        break;
    }
    case 451: {
        auto& out = *static_cast<DecodedUP2UR5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.UPR, 2);
        fill(out.URa, 3);
        fill(out.b, 4);
        out.insert = static_cast<decltype(out.insert)>(in.value("insert"));
        break;
    }
    case 452: {
        auto& out = *static_cast<DecodedUP2UR3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.UPR, 2);
        out.insert = static_cast<decltype(out.insert)>(in.value("insert"));
        break;
    }
    case 453: {
        auto& out = *static_cast<DecodedUR2UP4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.UPR, 1);
        fill(out.URa, 2);
        fill(out.b, 3);
        out.ur2up_selA = static_cast<decltype(out.ur2up_selA)>(in.value("ur2up_selA"));
        break;
    }
    case 454: {
        auto& out = *static_cast<DecodedULOP32I6*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.UPu, 1);
        fill(out.URd, 2);
        fill(out.URa, 3);
        fill(out.Sb, 4);
        fill(out.UPp, 5);
        out.lop = static_cast<decltype(out.lop)>(in.value("lop"));
        out.pop = static_cast<decltype(out.pop)>(in.value("pop"));
        break;
    }
    case 455: {
        auto& out = *static_cast<DecodedULOP32I5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.UPu, 1);
        fill(out.URd, 2);
        fill(out.URa, 3);
        fill(out.Sb, 4);
        out.lop = static_cast<decltype(out.lop)>(in.value("lop"));
        out.pop = static_cast<decltype(out.pop)>(in.value("pop"));
        break;
    }
    case 456: {
        auto& out = *static_cast<DecodedUCLEA6*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.UPu, 2);
        fill(out.URa, 3);
        fill(out.b, 4);
        fill(out.constSizeU05, 5);
        break;
    }
    case 457: {
        auto& out = *static_cast<DecodedUCLEA6_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.UPu, 2);
        fill(out.URa, 3);
        fill(out.b, 4);
        fill(out.constSizeU04, 5);
        break;
    }
    case 458: {
        auto& out = *static_cast<DecodedBRXU3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pp, 0);
        fill(out.URa, 1);
        fill(out.UR_offset, 2);
        out.depth = static_cast<decltype(out.depth)>(in.value("depth"));
        out.cond = static_cast<decltype(out.cond)>(in.value("cond"));
        out.rel = static_cast<decltype(out.rel)>(in.value("rel"));
        break;
    }
    case 459: {
        auto& out = *static_cast<DecodedJMXU3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pp, 0);
        fill(out.URa, 1);
        fill(out.UR_offset, 2);
        out.depth = static_cast<decltype(out.depth)>(in.value("depth"));
        out.cond = static_cast<decltype(out.cond)>(in.value("cond"));
        out.rel = static_cast<decltype(out.rel)>(in.value("rel"));
        break;
    }
    case 460: {
        auto& out = *static_cast<DecodedLDG8*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd2, 0);
        fill(out.Rd, 1);
        fill(out.memoryDescriptor, 2);
        fill(out.Ra_URb, 3);
        fill(out.Ra, 4);
        fill(out.Ra_offset, 5);
        fill(out.word_mask, 6);
        fill(out.Pnz, 7);
        out.e = static_cast<decltype(out.e)>(in.value("e"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.cop2 = static_cast<decltype(out.cop2)>(in.value("cop2"));
        out.sp2 = static_cast<decltype(out.sp2)>(in.value("sp2"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        out.input_reg_sz_64_bit75_dist = static_cast<decltype(out.input_reg_sz_64_bit75_dist)>(in.value("input_reg_sz_64_bit75_dist"));
        break;
    }
    case 461: {
        auto& out = *static_cast<DecodedLDG7_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd, 1);
        fill(out.memoryDescriptor, 2);
        fill(out.Ra_URb, 3);
        fill(out.Ra, 4);
        fill(out.Ra_offset, 5);
        fill(out.Pnz, 6);
        out.e = static_cast<decltype(out.e)>(in.value("e"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sp2 = static_cast<decltype(out.sp2)>(in.value("sp2"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        out.input_reg_sz_64_dist = static_cast<decltype(out.input_reg_sz_64_dist)>(in.value("input_reg_sz_64_dist"));
        break;
    }
    case 462: {
        auto& out = *static_cast<DecodedLDG7_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd2, 0);
        fill(out.Rd, 1);
        fill(out.Ra, 2);
        fill(out.Ra_URb, 3);
        fill(out.Ra_offset, 4);
        fill(out.word_mask, 5);
        fill(out.Pnz, 6);
        out.e = static_cast<decltype(out.e)>(in.value("e"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.cop2 = static_cast<decltype(out.cop2)>(in.value("cop2"));
        out.sp2 = static_cast<decltype(out.sp2)>(in.value("sp2"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        out.input_reg_sz_32_bit75_dist = static_cast<decltype(out.input_reg_sz_32_bit75_dist)>(in.value("input_reg_sz_32_bit75_dist"));
        out.input_reg_sz_64_bit75_dist = static_cast<decltype(out.input_reg_sz_64_bit75_dist)>(in.value("input_reg_sz_64_bit75_dist"));
        break;
    }
    case 463: {
        auto& out = *static_cast<DecodedSTG7*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.memoryDescriptor, 0);
        fill(out.Ra_URc, 1);
        fill(out.Ra, 2);
        fill(out.Ra_offset, 3);
        fill(out.Rb, 4);
        fill(out.Rb2, 5);
        fill(out.word_mask, 6);
        out.e = static_cast<decltype(out.e)>(in.value("e"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.cop2 = static_cast<decltype(out.cop2)>(in.value("cop2"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        out.order = static_cast<decltype(out.order)>(in.value("order"));
        out.input_reg_sz_64_bit75_dist = static_cast<decltype(out.input_reg_sz_64_bit75_dist)>(in.value("input_reg_sz_64_bit75_dist"));
        break;
    }
    case 464: {
        auto& out = *static_cast<DecodedSTG6*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Ra, 0);
        fill(out.Ra_URc, 1);
        fill(out.Ra_offset, 2);
        fill(out.Rb, 3);
        fill(out.Rb2, 4);
        fill(out.word_mask, 5);
        out.e = static_cast<decltype(out.e)>(in.value("e"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.cop2 = static_cast<decltype(out.cop2)>(in.value("cop2"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        out.order = static_cast<decltype(out.order)>(in.value("order"));
        out.input_reg_sz_32_bit75_dist = static_cast<decltype(out.input_reg_sz_32_bit75_dist)>(in.value("input_reg_sz_32_bit75_dist"));
        out.input_reg_sz_64_bit75_dist = static_cast<decltype(out.input_reg_sz_64_bit75_dist)>(in.value("input_reg_sz_64_bit75_dist"));
        break;
    }
    case 465: {
        auto& out = *static_cast<DecodedLD6*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.memoryDescriptor, 1);
        fill(out.Ra_URb, 2);
        fill(out.Ra, 3);
        fill(out.Ra_offset, 4);
        fill(out.Pnz, 5);
        out.e = static_cast<decltype(out.e)>(in.value("e"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sp2 = static_cast<decltype(out.sp2)>(in.value("sp2"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        out.input_reg_sz_64_dist = static_cast<decltype(out.input_reg_sz_64_dist)>(in.value("input_reg_sz_64_dist"));
        break;
    }
    case 466: {
        auto& out = *static_cast<DecodedLD5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Ra_URb, 2);
        fill(out.Ra_offset, 3);
        fill(out.Pnz, 4);
        out.e = static_cast<decltype(out.e)>(in.value("e"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sp2 = static_cast<decltype(out.sp2)>(in.value("sp2"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        out.input_reg_sz_32_dist = static_cast<decltype(out.input_reg_sz_32_dist)>(in.value("input_reg_sz_32_dist"));
        out.input_reg_sz_64_dist = static_cast<decltype(out.input_reg_sz_64_dist)>(in.value("input_reg_sz_64_dist"));
        break;
    }
    case 467: {
        auto& out = *static_cast<DecodedLDG6*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd, 1);
        fill(out.Ra, 2);
        fill(out.Ra_URb, 3);
        fill(out.Ra_offset, 4);
        fill(out.Pnz, 5);
        out.e = static_cast<decltype(out.e)>(in.value("e"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sp2 = static_cast<decltype(out.sp2)>(in.value("sp2"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        out.input_reg_sz_32_dist = static_cast<decltype(out.input_reg_sz_32_dist)>(in.value("input_reg_sz_32_dist"));
        out.input_reg_sz_64_dist = static_cast<decltype(out.input_reg_sz_64_dist)>(in.value("input_reg_sz_64_dist"));
        break;
    }
    case 468: {
        auto& out = *static_cast<DecodedLDL5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.memoryDescriptor, 1);
        fill(out.Ra_URb, 2);
        fill(out.Ra, 3);
        fill(out.Ra_offset, 4);
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        break;
    }
    case 469: {
        auto& out = *static_cast<DecodedLDL4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Ra_URb, 2);
        fill(out.Ra_offset, 3);
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        break;
    }
    case 470: {
        auto& out = *static_cast<DecodedLDS4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Ra_URb, 2);
        fill(out.Ra_offset, 3);
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.stride = static_cast<decltype(out.stride)>(in.value("stride"));
        break;
    }
    case 471: {
        auto& out = *static_cast<DecodedST5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.memoryDescriptor, 0);
        fill(out.Ra_URc, 1);
        fill(out.Ra, 2);
        fill(out.Ra_offset, 3);
        fill(out.Rb, 4);
        out.e = static_cast<decltype(out.e)>(in.value("e"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        out.input_reg_sz_64_dist = static_cast<decltype(out.input_reg_sz_64_dist)>(in.value("input_reg_sz_64_dist"));
        break;
    }
    case 472: {
        auto& out = *static_cast<DecodedST4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Ra, 0);
        fill(out.Ra_URc, 1);
        fill(out.Ra_offset, 2);
        fill(out.Rb, 3);
        out.e = static_cast<decltype(out.e)>(in.value("e"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        out.input_reg_sz_32_dist = static_cast<decltype(out.input_reg_sz_32_dist)>(in.value("input_reg_sz_32_dist"));
        out.input_reg_sz_64_dist = static_cast<decltype(out.input_reg_sz_64_dist)>(in.value("input_reg_sz_64_dist"));
        break;
    }
    case 473: {
        auto& out = *static_cast<DecodedSTG5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.memoryDescriptor, 0);
        fill(out.Ra_URc, 1);
        fill(out.Ra, 2);
        fill(out.Ra_offset, 3);
        fill(out.Rb, 4);
        out.e = static_cast<decltype(out.e)>(in.value("e"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        out.order = static_cast<decltype(out.order)>(in.value("order"));
        out.input_reg_sz_64_dist = static_cast<decltype(out.input_reg_sz_64_dist)>(in.value("input_reg_sz_64_dist"));
        break;
    }
    case 474: {
        auto& out = *static_cast<DecodedSTG4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Ra, 0);
        fill(out.Ra_URc, 1);
        fill(out.Ra_offset, 2);
        fill(out.Rb, 3);
        out.e = static_cast<decltype(out.e)>(in.value("e"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        out.order = static_cast<decltype(out.order)>(in.value("order"));
        out.input_reg_sz_32_dist = static_cast<decltype(out.input_reg_sz_32_dist)>(in.value("input_reg_sz_32_dist"));
        out.input_reg_sz_64_dist = static_cast<decltype(out.input_reg_sz_64_dist)>(in.value("input_reg_sz_64_dist"));
        break;
    }
    case 475: {
        auto& out = *static_cast<DecodedSTL5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.memoryDescriptor, 0);
        fill(out.Ra_URc, 1);
        fill(out.Ra, 2);
        fill(out.Ra_offset, 3);
        fill(out.Rb, 4);
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        break;
    }
    case 476: {
        auto& out = *static_cast<DecodedSTL4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Ra, 0);
        fill(out.Ra_URc, 1);
        fill(out.Ra_offset, 2);
        fill(out.Rb, 3);
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        break;
    }
    case 477: {
        auto& out = *static_cast<DecodedSTS4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Ra, 0);
        fill(out.Ra_URc, 1);
        fill(out.Ra_offset, 2);
        fill(out.Rb, 3);
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.stride = static_cast<decltype(out.stride)>(in.value("stride"));
        break;
    }
    case 478: {
        auto& out = *static_cast<DecodedATOM8*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd, 1);
        fill(out.memoryDescriptor, 2);
        fill(out.Ra_URc, 3);
        fill(out.Ra, 4);
        fill(out.Ra_offset, 5);
        fill(out.Rb, 6);
        fill(out.wr_early, 7);
        out.e = static_cast<decltype(out.e)>(in.value("e"));
        out.op = static_cast<decltype(out.op)>(in.value("op"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        out.input_reg_sz_64_100_dist = static_cast<decltype(out.input_reg_sz_64_100_dist)>(in.value("input_reg_sz_64_100_dist"));
        out.input_reg_sz_64_dist = static_cast<decltype(out.input_reg_sz_64_dist)>(in.value("input_reg_sz_64_dist"));
        break;
    }
    case 479: {
        auto& out = *static_cast<DecodedREDS4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Ra, 0);
        fill(out.Ra_URc, 1);
        fill(out.Ra_offset, 2);
        fill(out.Rb, 3);
        out.op = static_cast<decltype(out.op)>(in.value("op"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.stride = static_cast<decltype(out.stride)>(in.value("stride"));
        break;
    }
    case 480: {
        auto& out = *static_cast<DecodedREDG4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Ra, 0);
        fill(out.Ra_URc, 1);
        fill(out.Ra_offset, 2);
        fill(out.Rb, 3);
        out.e = static_cast<decltype(out.e)>(in.value("e"));
        out.op = static_cast<decltype(out.op)>(in.value("op"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        out.input_reg_sz_32_dist = static_cast<decltype(out.input_reg_sz_32_dist)>(in.value("input_reg_sz_32_dist"));
        out.input_reg_sz_64_dist = static_cast<decltype(out.input_reg_sz_64_dist)>(in.value("input_reg_sz_64_dist"));
        break;
    }
    case 481: {
        auto& out = *static_cast<DecodedREDG5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.memoryDescriptor, 0);
        fill(out.Ra_URc, 1);
        fill(out.Ra, 2);
        fill(out.Ra_offset, 3);
        fill(out.Rb, 4);
        out.e = static_cast<decltype(out.e)>(in.value("e"));
        out.op = static_cast<decltype(out.op)>(in.value("op"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        out.input_reg_sz_64_dist = static_cast<decltype(out.input_reg_sz_64_dist)>(in.value("input_reg_sz_64_dist"));
        break;
    }
    case 482: {
        auto& out = *static_cast<DecodedATOMG7*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd, 1);
        fill(out.memoryDescriptor, 2);
        fill(out.Ra_URc, 3);
        fill(out.Ra, 4);
        fill(out.Ra_offset, 5);
        fill(out.Rb, 6);
        out.e = static_cast<decltype(out.e)>(in.value("e"));
        out.op = static_cast<decltype(out.op)>(in.value("op"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        out.input_reg_sz_64_100_dist = static_cast<decltype(out.input_reg_sz_64_100_dist)>(in.value("input_reg_sz_64_100_dist"));
        out.input_reg_sz_64_dist = static_cast<decltype(out.input_reg_sz_64_dist)>(in.value("input_reg_sz_64_dist"));
        break;
    }
    case 483: {
        auto& out = *static_cast<DecodedLDGMC4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Ra_URc, 2);
        fill(out.Ra_offset, 3);
        out.e = static_cast<decltype(out.e)>(in.value("e"));
        out.intOp = static_cast<decltype(out.intOp)>(in.value("intOp"));
        out.intSz = static_cast<decltype(out.intSz)>(in.value("intSz"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.input_reg_sz_32_dist = static_cast<decltype(out.input_reg_sz_32_dist)>(in.value("input_reg_sz_32_dist"));
        out.input_reg_sz_64_dist = static_cast<decltype(out.input_reg_sz_64_dist)>(in.value("input_reg_sz_64_dist"));
        out.fpOp = static_cast<decltype(out.fpOp)>(in.value("fpOp"));
        out.fpSz = static_cast<decltype(out.fpSz)>(in.value("fpSz"));
        break;
    }
    case 484: {
        auto& out = *static_cast<DecodedLDGMC5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.memoryDescriptor, 1);
        fill(out.Ra_URc, 2);
        fill(out.Ra, 3);
        fill(out.Ra_offset, 4);
        out.e = static_cast<decltype(out.e)>(in.value("e"));
        out.intOp = static_cast<decltype(out.intOp)>(in.value("intOp"));
        out.intSz = static_cast<decltype(out.intSz)>(in.value("intSz"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.input_reg_sz_64_dist = static_cast<decltype(out.input_reg_sz_64_dist)>(in.value("input_reg_sz_64_dist"));
        out.fpOp = static_cast<decltype(out.fpOp)>(in.value("fpOp"));
        out.fpSz = static_cast<decltype(out.fpSz)>(in.value("fpSz"));
        break;
    }
    case 485: {
        auto& out = *static_cast<DecodedQSPC5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd, 1);
        fill(out.Ra, 2);
        fill(out.Ra_URb, 3);
        fill(out.Ra_offset, 4);
        out.e = static_cast<decltype(out.e)>(in.value("e"));
        out.space = static_cast<decltype(out.space)>(in.value("space"));
        out.input_reg_sz_32_dist = static_cast<decltype(out.input_reg_sz_32_dist)>(in.value("input_reg_sz_32_dist"));
        out.input_reg_sz_64_dist = static_cast<decltype(out.input_reg_sz_64_dist)>(in.value("input_reg_sz_64_dist"));
        break;
    }
    case 486: {
        auto& out = *static_cast<DecodedLDCU5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.URa, 2);
        fill(out.Sa_offset, 3);
        fill(out.UPp, 4);
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.texunpack = static_cast<decltype(out.texunpack)>(in.value("texunpack"));
        break;
    }
    case 487: {
        auto& out = *static_cast<DecodedLDCU4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.URa, 2);
        fill(out.Sa_offset, 3);
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.texunpack = static_cast<decltype(out.texunpack)>(in.value("texunpack"));
        break;
    }
    case 488: {
        auto& out = *static_cast<DecodedARRIVES3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Ra, 0);
        fill(out.Ra_URc, 1);
        fill(out.Ra_offset, 2);
        out.arrive = static_cast<decltype(out.arrive)>(in.value("arrive"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.barop = static_cast<decltype(out.barop)>(in.value("barop"));
        break;
    }
    case 489: {
        auto& out = *static_cast<DecodedSYNCS3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Ra, 0);
        fill(out.Ra_URc, 1);
        fill(out.Ra_offset, 2);
        out.cctl_mode = static_cast<decltype(out.cctl_mode)>(in.value("cctl_mode"));
        out.cctlop = static_cast<decltype(out.cctlop)>(in.value("cctlop"));
        break;
    }
    case 490: {
        auto& out = *static_cast<DecodedUTMACCTL2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URa, 1);
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.one = static_cast<decltype(out.one)>(in.value("one"));
        break;
    }
    case 491: {
        auto& out = *static_cast<DecodedUCGABARARV1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        out.syncall = static_cast<decltype(out.syncall)>(in.value("syncall"));
        break;
    }
    case 492: {
        auto& out = *static_cast<DecodedUCGABAR_ARV1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        out.syncall = static_cast<decltype(out.syncall)>(in.value("syncall"));
        break;
    }
    case 493: {
        auto& out = *static_cast<DecodedUSETSHMSZ1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        out.flush = static_cast<decltype(out.flush)>(in.value("flush"));
        break;
    }
    case 494: {
        auto& out = *static_cast<DecodedULEPC3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.sImm58, 2);
        out.rel = static_cast<decltype(out.rel)>(in.value("rel"));
        break;
    }
    case 495: {
        auto& out = *static_cast<DecodedTEX8*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd2, 1);
        fill(out.Rd, 2);
        fill(out.Ra, 3);
        fill(out.Rb, 4);
        fill(out.URe, 5);
        fill(out.paramA, 6);
        fill(out.wmsk, 7);
        out.b = static_cast<decltype(out.b)>(in.value("b"));
        out.rm16 = static_cast<decltype(out.rm16)>(in.value("rm16"));
        out.lodlc = static_cast<decltype(out.lodlc)>(in.value("lodlc"));
        out.aoffi = static_cast<decltype(out.aoffi)>(in.value("aoffi"));
        out.uai = static_cast<decltype(out.uai)>(in.value("uai"));
        out.dc = static_cast<decltype(out.dc)>(in.value("dc"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.div = static_cast<decltype(out.div)>(in.value("div"));
        out.nodep = static_cast<decltype(out.nodep)>(in.value("nodep"));
        out.scr = static_cast<decltype(out.scr)>(in.value("scr"));
        break;
    }
    case 496: {
        auto& out = *static_cast<DecodedTEX8_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd2, 1);
        fill(out.Rd, 2);
        fill(out.Ra, 3);
        fill(out.Rb, 4);
        fill(out.URc, 5);
        fill(out.paramA, 6);
        fill(out.wmsk, 7);
        out.scr = static_cast<decltype(out.scr)>(in.value("scr"));
        out.rm16 = static_cast<decltype(out.rm16)>(in.value("rm16"));
        out.lodlc = static_cast<decltype(out.lodlc)>(in.value("lodlc"));
        out.aoffi = static_cast<decltype(out.aoffi)>(in.value("aoffi"));
        out.dc = static_cast<decltype(out.dc)>(in.value("dc"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.div = static_cast<decltype(out.div)>(in.value("div"));
        out.nodep = static_cast<decltype(out.nodep)>(in.value("nodep"));
        break;
    }
    case 497: {
        auto& out = *static_cast<DecodedTLD48*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd2, 1);
        fill(out.Rd, 2);
        fill(out.Ra, 3);
        fill(out.Rb, 4);
        fill(out.URe, 5);
        fill(out.paramA, 6);
        fill(out.wmsk, 7);
        out.comp = static_cast<decltype(out.comp)>(in.value("comp"));
        out.b = static_cast<decltype(out.b)>(in.value("b"));
        out.rm16 = static_cast<decltype(out.rm16)>(in.value("rm16"));
        out.toff = static_cast<decltype(out.toff)>(in.value("toff"));
        out.uai = static_cast<decltype(out.uai)>(in.value("uai"));
        out.dc = static_cast<decltype(out.dc)>(in.value("dc"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.nodep = static_cast<decltype(out.nodep)>(in.value("nodep"));
        out.scr = static_cast<decltype(out.scr)>(in.value("scr"));
        break;
    }
    case 498: {
        auto& out = *static_cast<DecodedTLD48_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd2, 1);
        fill(out.Rd, 2);
        fill(out.Ra, 3);
        fill(out.Rb, 4);
        fill(out.URc, 5);
        fill(out.paramA, 6);
        fill(out.wmsk, 7);
        out.scr = static_cast<decltype(out.scr)>(in.value("scr"));
        out.comp = static_cast<decltype(out.comp)>(in.value("comp"));
        out.rm16 = static_cast<decltype(out.rm16)>(in.value("rm16"));
        out.toff = static_cast<decltype(out.toff)>(in.value("toff"));
        out.dc = static_cast<decltype(out.dc)>(in.value("dc"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.nodep = static_cast<decltype(out.nodep)>(in.value("nodep"));
        break;
    }
    case 499: {
        auto& out = *static_cast<DecodedTLD8*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd2, 1);
        fill(out.Rd, 2);
        fill(out.Ra, 3);
        fill(out.Rb, 4);
        fill(out.URe, 5);
        fill(out.paramA, 6);
        fill(out.wmsk, 7);
        out.b = static_cast<decltype(out.b)>(in.value("b"));
        out.rm16 = static_cast<decltype(out.rm16)>(in.value("rm16"));
        out.lodlc = static_cast<decltype(out.lodlc)>(in.value("lodlc"));
        out.aoffi = static_cast<decltype(out.aoffi)>(in.value("aoffi"));
        out.uai = static_cast<decltype(out.uai)>(in.value("uai"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.ms = static_cast<decltype(out.ms)>(in.value("ms"));
        out.cl = static_cast<decltype(out.cl)>(in.value("cl"));
        out.nodep = static_cast<decltype(out.nodep)>(in.value("nodep"));
        out.scr = static_cast<decltype(out.scr)>(in.value("scr"));
        break;
    }
    case 500: {
        auto& out = *static_cast<DecodedTLD8_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd2, 1);
        fill(out.Rd, 2);
        fill(out.Ra, 3);
        fill(out.Rb, 4);
        fill(out.URc, 5);
        fill(out.paramA, 6);
        fill(out.wmsk, 7);
        out.scr = static_cast<decltype(out.scr)>(in.value("scr"));
        out.rm16 = static_cast<decltype(out.rm16)>(in.value("rm16"));
        out.lodlc = static_cast<decltype(out.lodlc)>(in.value("lodlc"));
        out.aoffi = static_cast<decltype(out.aoffi)>(in.value("aoffi"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.ms = static_cast<decltype(out.ms)>(in.value("ms"));
        out.cl = static_cast<decltype(out.cl)>(in.value("cl"));
        out.nodep = static_cast<decltype(out.nodep)>(in.value("nodep"));
        break;
    }
    case 501: {
        auto& out = *static_cast<DecodedTXD8*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd2, 1);
        fill(out.Rd, 2);
        fill(out.Ra, 3);
        fill(out.Rb, 4);
        fill(out.URe, 5);
        fill(out.paramA, 6);
        fill(out.wmsk, 7);
        out.b = static_cast<decltype(out.b)>(in.value("b"));
        out.rm16 = static_cast<decltype(out.rm16)>(in.value("rm16"));
        out.lc = static_cast<decltype(out.lc)>(in.value("lc"));
        out.aoffi = static_cast<decltype(out.aoffi)>(in.value("aoffi"));
        out.uai = static_cast<decltype(out.uai)>(in.value("uai"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.nodep = static_cast<decltype(out.nodep)>(in.value("nodep"));
        break;
    }
    case 502: {
        auto& out = *static_cast<DecodedTXD8_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd2, 1);
        fill(out.Rd, 2);
        fill(out.Ra, 3);
        fill(out.Rb, 4);
        fill(out.URc, 5);
        fill(out.paramA, 6);
        fill(out.wmsk, 7);
        out.rm16 = static_cast<decltype(out.rm16)>(in.value("rm16"));
        out.lc = static_cast<decltype(out.lc)>(in.value("lc"));
        out.aoffi = static_cast<decltype(out.aoffi)>(in.value("aoffi"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.nodep = static_cast<decltype(out.nodep)>(in.value("nodep"));
        break;
    }
    case 503: {
        auto& out = *static_cast<DecodedFOOTPRINT6*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd2, 1);
        fill(out.Rd, 2);
        fill(out.Ra, 3);
        fill(out.Rb, 4);
        fill(out.paramA, 5);
        out.b = static_cast<decltype(out.b)>(in.value("b"));
        out.mode = static_cast<decltype(out.mode)>(in.value("mode"));
        out.lodctrl = static_cast<decltype(out.lodctrl)>(in.value("lodctrl"));
        out.lodlc = static_cast<decltype(out.lodlc)>(in.value("lodlc"));
        out.div = static_cast<decltype(out.div)>(in.value("div"));
        out.nodep = static_cast<decltype(out.nodep)>(in.value("nodep"));
        out.scr = static_cast<decltype(out.scr)>(in.value("scr"));
        out.ndv = static_cast<decltype(out.ndv)>(in.value("ndv"));
        break;
    }
    case 504: {
        auto& out = *static_cast<DecodedLDGSTS6_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rb, 0);
        fill(out.Rb_URc, 1);
        fill(out.Rb_offset, 2);
        fill(out.Ra, 3);
        fill(out.Ra_offset, 4);
        fill(out.Pnz, 5);
        out.e = static_cast<decltype(out.e)>(in.value("e"));
        out.loc = static_cast<decltype(out.loc)>(in.value("loc"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sp2 = static_cast<decltype(out.sp2)>(in.value("sp2"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.fc = static_cast<decltype(out.fc)>(in.value("fc"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        out.input_reg_sz_64_dist = static_cast<decltype(out.input_reg_sz_64_dist)>(in.value("input_reg_sz_64_dist"));
        break;
    }
    case 505: {
        auto& out = *static_cast<DecodedLDGSTS6_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rb, 0);
        fill(out.Rb_offset, 1);
        fill(out.Ra, 2);
        fill(out.Ra_URc, 3);
        fill(out.Ra_offset, 4);
        fill(out.Pnz, 5);
        out.e = static_cast<decltype(out.e)>(in.value("e"));
        out.loc = static_cast<decltype(out.loc)>(in.value("loc"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sp2 = static_cast<decltype(out.sp2)>(in.value("sp2"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.fc = static_cast<decltype(out.fc)>(in.value("fc"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        out.input_reg_sz_32_dist = static_cast<decltype(out.input_reg_sz_32_dist)>(in.value("input_reg_sz_32_dist"));
        out.input_reg_sz_64_dist = static_cast<decltype(out.input_reg_sz_64_dist)>(in.value("input_reg_sz_64_dist"));
        break;
    }
    case 506: {
        auto& out = *static_cast<DecodedLDGSTS8*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rb, 0);
        fill(out.Rb_URc, 1);
        fill(out.Rb_offset, 2);
        fill(out.memoryDescriptor, 3);
        fill(out.Ra_URd, 4);
        fill(out.Ra, 5);
        fill(out.Ra_offset, 6);
        fill(out.Pnz, 7);
        out.e = static_cast<decltype(out.e)>(in.value("e"));
        out.loc = static_cast<decltype(out.loc)>(in.value("loc"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sp2 = static_cast<decltype(out.sp2)>(in.value("sp2"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.fc = static_cast<decltype(out.fc)>(in.value("fc"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        out.input_reg_sz_64_dist = static_cast<decltype(out.input_reg_sz_64_dist)>(in.value("input_reg_sz_64_dist"));
        break;
    }
    case 507: {
        auto& out = *static_cast<DecodedSUQUERY7*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd, 1);
        fill(out.Ra, 2);
        fill(out.queryType, 3);
        fill(out.Rc, 4);
        fill(out.URc, 5);
        fill(out.URe, 6);
        out.ba = static_cast<decltype(out.ba)>(in.value("ba"));
        out.dim = static_cast<decltype(out.dim)>(in.value("dim"));
        out.uai = static_cast<decltype(out.uai)>(in.value("uai"));
        break;
    }
    case 508: {
        auto& out = *static_cast<DecodedSUQUERY7_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd, 1);
        fill(out.Ra, 2);
        fill(out.queryType, 3);
        fill(out.bank5, 4);
        fill(out.hdrtblbase6, 5);
        fill(out.tid8, 6);
        out.ba = static_cast<decltype(out.ba)>(in.value("ba"));
        out.dim = static_cast<decltype(out.dim)>(in.value("dim"));
        break;
    }
    case 509: {
        auto& out = *static_cast<DecodedSTAS4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Ra, 0);
        fill(out.Ra_URc, 1);
        fill(out.Ra_offset, 2);
        fill(out.Rb, 3);
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.input_reg_sz_64_dist = static_cast<decltype(out.input_reg_sz_64_dist)>(in.value("input_reg_sz_64_dist"));
        out.input_reg_sz_32_dist = static_cast<decltype(out.input_reg_sz_32_dist)>(in.value("input_reg_sz_32_dist"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        break;
    }
    case 510: {
        auto& out = *static_cast<DecodedREDAS4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Ra, 0);
        fill(out.Ra_URc, 1);
        fill(out.Ra_offset, 2);
        fill(out.Rb, 3);
        out.op = static_cast<decltype(out.op)>(in.value("op"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.input_reg_sz_64_dist = static_cast<decltype(out.input_reg_sz_64_dist)>(in.value("input_reg_sz_64_dist"));
        out.input_reg_sz_32_dist = static_cast<decltype(out.input_reg_sz_32_dist)>(in.value("input_reg_sz_32_dist"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        break;
    }
    case 511: {
        auto& out = *static_cast<DecodedUCGABARWAIT1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        break;
    }
    case 512: {
        auto& out = *static_cast<DecodedUCGABAR_WAIT1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        break;
    }
    case 513: {
        auto& out = *static_cast<DecodedHMMA9*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.indexURd, 0);
        fill(out.URd, 1);
        fill(out.Ra, 2);
        fill(out.Rb, 3);
        fill(out.indexURc, 4);
        fill(out.URc, 5);
        fill(out.UPp, 6);
        fill(out.Re, 7);
        fill(out.id, 8);
        out.sp = static_cast<decltype(out.sp)>(in.value("sp"));
        out.spformat = static_cast<decltype(out.spformat)>(in.value("spformat"));
        out.size = static_cast<decltype(out.size)>(in.value("size"));
        out.dstfmt = static_cast<decltype(out.dstfmt)>(in.value("dstfmt"));
        out.srcfmt = static_cast<decltype(out.srcfmt)>(in.value("srcfmt"));
        out.reuse_src_e = static_cast<decltype(out.reuse_src_e)>(in.value("reuse_src_e"));
        break;
    }
    case 514: {
        auto& out = *static_cast<DecodedTLD49*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd2, 1);
        fill(out.Rd, 2);
        fill(out.Ra, 3);
        fill(out.Rb, 4);
        fill(out.URc, 5);
        fill(out.URe, 6);
        fill(out.paramA, 7);
        fill(out.wmsk, 8);
        out.scr = static_cast<decltype(out.scr)>(in.value("scr"));
        out.comp = static_cast<decltype(out.comp)>(in.value("comp"));
        out.rm16 = static_cast<decltype(out.rm16)>(in.value("rm16"));
        out.toff = static_cast<decltype(out.toff)>(in.value("toff"));
        out.uai = static_cast<decltype(out.uai)>(in.value("uai"));
        out.dc = static_cast<decltype(out.dc)>(in.value("dc"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.nodep = static_cast<decltype(out.nodep)>(in.value("nodep"));
        out.b = static_cast<decltype(out.b)>(in.value("b"));
        break;
    }
    case 515: {
        auto& out = *static_cast<DecodedTLD49_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd2, 1);
        fill(out.Rd, 2);
        fill(out.Ra, 3);
        fill(out.Rb, 4);
        fill(out.bank5, 5);
        fill(out.tsPtrIdx, 6);
        fill(out.paramA, 7);
        fill(out.wmsk, 8);
        out.comp = static_cast<decltype(out.comp)>(in.value("comp"));
        out.f16rm = static_cast<decltype(out.f16rm)>(in.value("f16rm"));
        out.toff = static_cast<decltype(out.toff)>(in.value("toff"));
        out.dc = static_cast<decltype(out.dc)>(in.value("dc"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.nodep = static_cast<decltype(out.nodep)>(in.value("nodep"));
        out.b = static_cast<decltype(out.b)>(in.value("b"));
        out.scr = static_cast<decltype(out.scr)>(in.value("scr"));
        break;
    }
    case 516: {
        auto& out = *static_cast<DecodedTLD49_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd2, 1);
        fill(out.Rd, 2);
        fill(out.Ra, 3);
        fill(out.Rb, 4);
        fill(out.URc, 5);
        fill(out.tid8, 6);
        fill(out.paramA, 7);
        fill(out.wmsk, 8);
        out.scr = static_cast<decltype(out.scr)>(in.value("scr"));
        out.comp = static_cast<decltype(out.comp)>(in.value("comp"));
        out.f16rm = static_cast<decltype(out.f16rm)>(in.value("f16rm"));
        out.toff = static_cast<decltype(out.toff)>(in.value("toff"));
        out.dc = static_cast<decltype(out.dc)>(in.value("dc"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.nodep = static_cast<decltype(out.nodep)>(in.value("nodep"));
        break;
    }
    case 517: {
        auto& out = *static_cast<DecodedTLD9*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd2, 1);
        fill(out.Rd, 2);
        fill(out.Ra, 3);
        fill(out.Rb, 4);
        fill(out.URc, 5);
        fill(out.URe, 6);
        fill(out.paramA, 7);
        fill(out.wmsk, 8);
        out.scr = static_cast<decltype(out.scr)>(in.value("scr"));
        out.rm16 = static_cast<decltype(out.rm16)>(in.value("rm16"));
        out.lodlc = static_cast<decltype(out.lodlc)>(in.value("lodlc"));
        out.aoffi = static_cast<decltype(out.aoffi)>(in.value("aoffi"));
        out.uai = static_cast<decltype(out.uai)>(in.value("uai"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.ms = static_cast<decltype(out.ms)>(in.value("ms"));
        out.cl = static_cast<decltype(out.cl)>(in.value("cl"));
        out.nodep = static_cast<decltype(out.nodep)>(in.value("nodep"));
        out.b = static_cast<decltype(out.b)>(in.value("b"));
        break;
    }
    case 518: {
        auto& out = *static_cast<DecodedTLD9_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd2, 1);
        fill(out.Rd, 2);
        fill(out.Ra, 3);
        fill(out.Rb, 4);
        fill(out.bank5, 5);
        fill(out.tsPtrIdx, 6);
        fill(out.paramA, 7);
        fill(out.wmsk, 8);
        out.f16rm = static_cast<decltype(out.f16rm)>(in.value("f16rm"));
        out.lodlc = static_cast<decltype(out.lodlc)>(in.value("lodlc"));
        out.aoffi = static_cast<decltype(out.aoffi)>(in.value("aoffi"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.ms = static_cast<decltype(out.ms)>(in.value("ms"));
        out.cl = static_cast<decltype(out.cl)>(in.value("cl"));
        out.nodep = static_cast<decltype(out.nodep)>(in.value("nodep"));
        out.b = static_cast<decltype(out.b)>(in.value("b"));
        out.scr = static_cast<decltype(out.scr)>(in.value("scr"));
        break;
    }
    case 519: {
        auto& out = *static_cast<DecodedTLD9_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd2, 1);
        fill(out.Rd, 2);
        fill(out.Ra, 3);
        fill(out.Rb, 4);
        fill(out.URc, 5);
        fill(out.tid8, 6);
        fill(out.paramA, 7);
        fill(out.wmsk, 8);
        out.scr = static_cast<decltype(out.scr)>(in.value("scr"));
        out.f16rm = static_cast<decltype(out.f16rm)>(in.value("f16rm"));
        out.lodlc = static_cast<decltype(out.lodlc)>(in.value("lodlc"));
        out.aoffi = static_cast<decltype(out.aoffi)>(in.value("aoffi"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.ms = static_cast<decltype(out.ms)>(in.value("ms"));
        out.cl = static_cast<decltype(out.cl)>(in.value("cl"));
        out.nodep = static_cast<decltype(out.nodep)>(in.value("nodep"));
        break;
    }
    case 520: {
        auto& out = *static_cast<DecodedTMML7*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd2, 0);
        fill(out.Rd, 1);
        fill(out.Ra, 2);
        fill(out.Rb, 3);
        fill(out.URc, 4);
        fill(out.paramA, 5);
        fill(out.wmsk, 6);
        out.lod = static_cast<decltype(out.lod)>(in.value("lod"));
        out.div = static_cast<decltype(out.div)>(in.value("div"));
        out.nodep = static_cast<decltype(out.nodep)>(in.value("nodep"));
        out.b = static_cast<decltype(out.b)>(in.value("b"));
        break;
    }
    case 521: {
        auto& out = *static_cast<DecodedTXD9*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd2, 1);
        fill(out.Rd, 2);
        fill(out.Ra, 3);
        fill(out.Rb, 4);
        fill(out.URc, 5);
        fill(out.URe, 6);
        fill(out.paramA, 7);
        fill(out.wmsk, 8);
        out.rm16 = static_cast<decltype(out.rm16)>(in.value("rm16"));
        out.lc = static_cast<decltype(out.lc)>(in.value("lc"));
        out.aoffi = static_cast<decltype(out.aoffi)>(in.value("aoffi"));
        out.uai = static_cast<decltype(out.uai)>(in.value("uai"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.nodep = static_cast<decltype(out.nodep)>(in.value("nodep"));
        out.b = static_cast<decltype(out.b)>(in.value("b"));
        break;
    }
    case 522: {
        auto& out = *static_cast<DecodedTXD9_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd2, 1);
        fill(out.Rd, 2);
        fill(out.Ra, 3);
        fill(out.Rb, 4);
        fill(out.bank5, 5);
        fill(out.tsPtrIdx, 6);
        fill(out.paramA, 7);
        fill(out.wmsk, 8);
        out.f16rm = static_cast<decltype(out.f16rm)>(in.value("f16rm"));
        out.lc = static_cast<decltype(out.lc)>(in.value("lc"));
        out.aoffi = static_cast<decltype(out.aoffi)>(in.value("aoffi"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.nodep = static_cast<decltype(out.nodep)>(in.value("nodep"));
        out.b = static_cast<decltype(out.b)>(in.value("b"));
        break;
    }
    case 523: {
        auto& out = *static_cast<DecodedTXD9_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd2, 1);
        fill(out.Rd, 2);
        fill(out.Ra, 3);
        fill(out.Rb, 4);
        fill(out.URc, 5);
        fill(out.tid8, 6);
        fill(out.paramA, 7);
        fill(out.wmsk, 8);
        out.f16rm = static_cast<decltype(out.f16rm)>(in.value("f16rm"));
        out.lc = static_cast<decltype(out.lc)>(in.value("lc"));
        out.aoffi = static_cast<decltype(out.aoffi)>(in.value("aoffi"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.nodep = static_cast<decltype(out.nodep)>(in.value("nodep"));
        break;
    }
    case 524: {
        auto& out = *static_cast<DecodedTXQ6*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd2, 0);
        fill(out.Rd, 1);
        fill(out.Ra, 2);
        fill(out.query, 3);
        fill(out.URc, 4);
        fill(out.wmsk, 5);
        out.nodep = static_cast<decltype(out.nodep)>(in.value("nodep"));
        out.b = static_cast<decltype(out.b)>(in.value("b"));
        break;
    }
    case 525: {
        auto& out = *static_cast<DecodedFOOTPRINT7*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd2, 1);
        fill(out.Rd, 2);
        fill(out.Ra, 3);
        fill(out.Rb, 4);
        fill(out.URc, 5);
        fill(out.paramA, 6);
        out.b = static_cast<decltype(out.b)>(in.value("b"));
        out.mode = static_cast<decltype(out.mode)>(in.value("mode"));
        out.lodctrl = static_cast<decltype(out.lodctrl)>(in.value("lodctrl"));
        out.lodlc = static_cast<decltype(out.lodlc)>(in.value("lodlc"));
        out.div = static_cast<decltype(out.div)>(in.value("div"));
        out.nodep = static_cast<decltype(out.nodep)>(in.value("nodep"));
        out.scr = static_cast<decltype(out.scr)>(in.value("scr"));
        break;
    }
    case 526: {
        auto& out = *static_cast<DecodedSUATOM7*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd, 1);
        fill(out.Ra, 2);
        fill(out.Rb, 3);
        fill(out.Rc, 4);
        fill(out.URc, 5);
        fill(out.URe, 6);
        out.d = static_cast<decltype(out.d)>(in.value("d"));
        out.ba = static_cast<decltype(out.ba)>(in.value("ba"));
        out.dim = static_cast<decltype(out.dim)>(in.value("dim"));
        out.uai = static_cast<decltype(out.uai)>(in.value("uai"));
        out.op = static_cast<decltype(out.op)>(in.value("op"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        out.clamp = static_cast<decltype(out.clamp)>(in.value("clamp"));
        break;
    }
    case 527: {
        auto& out = *static_cast<DecodedSUATOM7_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd, 1);
        fill(out.Ra, 2);
        fill(out.Rb, 3);
        fill(out.bank5, 4);
        fill(out.hdrtblbase6, 5);
        fill(out.tid8, 6);
        out.d = static_cast<decltype(out.d)>(in.value("d"));
        out.ba = static_cast<decltype(out.ba)>(in.value("ba"));
        out.dim = static_cast<decltype(out.dim)>(in.value("dim"));
        out.op = static_cast<decltype(out.op)>(in.value("op"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        out.clamp = static_cast<decltype(out.clamp)>(in.value("clamp"));
        break;
    }
    case 528: {
        auto& out = *static_cast<DecodedSULD6*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd, 1);
        fill(out.Ra, 2);
        fill(out.Rc, 3);
        fill(out.URc, 4);
        fill(out.URe, 5);
        out.p = static_cast<decltype(out.p)>(in.value("p"));
        out.dim = static_cast<decltype(out.dim)>(in.value("dim"));
        out.uai = static_cast<decltype(out.uai)>(in.value("uai"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        out.rgba = static_cast<decltype(out.rgba)>(in.value("rgba"));
        out.clamp = static_cast<decltype(out.clamp)>(in.value("clamp"));
        out.d = static_cast<decltype(out.d)>(in.value("d"));
        out.ba = static_cast<decltype(out.ba)>(in.value("ba"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        break;
    }
    case 529: {
        auto& out = *static_cast<DecodedSULD6_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd, 1);
        fill(out.Ra, 2);
        fill(out.bank5, 3);
        fill(out.hdrtblbase6, 4);
        fill(out.tid8, 5);
        out.p = static_cast<decltype(out.p)>(in.value("p"));
        out.dim = static_cast<decltype(out.dim)>(in.value("dim"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        out.rgba = static_cast<decltype(out.rgba)>(in.value("rgba"));
        out.clamp = static_cast<decltype(out.clamp)>(in.value("clamp"));
        out.d = static_cast<decltype(out.d)>(in.value("d"));
        out.ba = static_cast<decltype(out.ba)>(in.value("ba"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        break;
    }
    case 530: {
        auto& out = *static_cast<DecodedSUST5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Ra, 0);
        fill(out.Rb, 1);
        fill(out.Rc, 2);
        fill(out.URc, 3);
        fill(out.URe, 4);
        out.p = static_cast<decltype(out.p)>(in.value("p"));
        out.dim = static_cast<decltype(out.dim)>(in.value("dim"));
        out.uai = static_cast<decltype(out.uai)>(in.value("uai"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        out.rgba = static_cast<decltype(out.rgba)>(in.value("rgba"));
        out.clamp = static_cast<decltype(out.clamp)>(in.value("clamp"));
        out.d = static_cast<decltype(out.d)>(in.value("d"));
        out.ba = static_cast<decltype(out.ba)>(in.value("ba"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        break;
    }
    case 531: {
        auto& out = *static_cast<DecodedSUST5_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Ra, 0);
        fill(out.Rb, 1);
        fill(out.bank5, 2);
        fill(out.hdrtblbase6, 3);
        fill(out.tid8, 4);
        out.p = static_cast<decltype(out.p)>(in.value("p"));
        out.dim = static_cast<decltype(out.dim)>(in.value("dim"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        out.rgba = static_cast<decltype(out.rgba)>(in.value("rgba"));
        out.clamp = static_cast<decltype(out.clamp)>(in.value("clamp"));
        out.d = static_cast<decltype(out.d)>(in.value("d"));
        out.ba = static_cast<decltype(out.ba)>(in.value("ba"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        break;
    }
    case 532: {
        auto& out = *static_cast<DecodedSURED5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Ra, 0);
        fill(out.Rb, 1);
        fill(out.Rc, 2);
        fill(out.URc, 3);
        fill(out.URe, 4);
        out.d = static_cast<decltype(out.d)>(in.value("d"));
        out.ba = static_cast<decltype(out.ba)>(in.value("ba"));
        out.dim = static_cast<decltype(out.dim)>(in.value("dim"));
        out.uai = static_cast<decltype(out.uai)>(in.value("uai"));
        out.op = static_cast<decltype(out.op)>(in.value("op"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        out.clamp = static_cast<decltype(out.clamp)>(in.value("clamp"));
        break;
    }
    case 533: {
        auto& out = *static_cast<DecodedSURED5_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Ra, 0);
        fill(out.Rb, 1);
        fill(out.bank5, 2);
        fill(out.hdrtblbase6, 3);
        fill(out.tid8, 4);
        out.d = static_cast<decltype(out.d)>(in.value("d"));
        out.ba = static_cast<decltype(out.ba)>(in.value("ba"));
        out.dim = static_cast<decltype(out.dim)>(in.value("dim"));
        out.op = static_cast<decltype(out.op)>(in.value("op"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        out.clamp = static_cast<decltype(out.clamp)>(in.value("clamp"));
        break;
    }
    case 534: {
        auto& out = *static_cast<DecodedLDGSTS7*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rb, 0);
        fill(out.Rb_offset, 1);
        fill(out.memoryDescriptor, 2);
        fill(out.Ra_URc, 3);
        fill(out.Ra, 4);
        fill(out.Ra_offset, 5);
        fill(out.Pnz, 6);
        out.e = static_cast<decltype(out.e)>(in.value("e"));
        out.loc = static_cast<decltype(out.loc)>(in.value("loc"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sp2 = static_cast<decltype(out.sp2)>(in.value("sp2"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.fc = static_cast<decltype(out.fc)>(in.value("fc"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        out.input_reg_sz_64_dist = static_cast<decltype(out.input_reg_sz_64_dist)>(in.value("input_reg_sz_64_dist"));
        break;
    }
    case 535: {
        auto& out = *static_cast<DecodedVIMNMX35*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.b, 2);
        fill(out.Rc, 3);
        fill(out.Pp, 4);
        out.fmt = static_cast<decltype(out.fmt)>(in.value("fmt"));
        out.relu = static_cast<decltype(out.relu)>(in.value("relu"));
        break;
    }
    case 536: {
        auto& out = *static_cast<DecodedIADD6*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Pu, 1);
        fill(out.Ra, 2);
        fill(out.b, 3);
        fill(out.Rc, 4);
        fill(out.Pp, 5);
        out.X = static_cast<decltype(out.X)>(in.value("X"));
        out.xor_ = static_cast<decltype(out.xor_)>(in.value("xor"));
        break;
    }
    case 537: {
        auto& out = *static_cast<DecodedVABSDIFF5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Pu, 1);
        fill(out.Ra, 2);
        fill(out.b, 3);
        fill(out.c, 4);
        out.fmt = static_cast<decltype(out.fmt)>(in.value("fmt"));
        break;
    }
    case 538: {
        auto& out = *static_cast<DecodedVABSDIFF45*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Pu, 1);
        fill(out.Ra, 2);
        fill(out.b, 3);
        fill(out.c, 4);
        out.fmt = static_cast<decltype(out.fmt)>(in.value("fmt"));
        out.red = static_cast<decltype(out.red)>(in.value("red"));
        break;
    }
    case 539: {
        auto& out = *static_cast<DecodedIMNMX4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.b, 2);
        fill(out.Pp, 3);
        out.fmt = static_cast<decltype(out.fmt)>(in.value("fmt"));
        break;
    }
    case 540: {
        auto& out = *static_cast<DecodedSCATTER6*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Rb, 2);
        fill(out.Rc, 3);
        fill(out.vecidx, 4);
        fill(out.mask, 5);
        out.mode = static_cast<decltype(out.mode)>(in.value("mode"));
        out.elsize = static_cast<decltype(out.elsize)>(in.value("elsize"));
        out.idxtype = static_cast<decltype(out.idxtype)>(in.value("idxtype"));
        out.extract = static_cast<decltype(out.extract)>(in.value("extract"));
        out.idxtype_extract = static_cast<decltype(out.idxtype_extract)>(in.value("idxtype_extract"));
        out.idxsize = static_cast<decltype(out.idxsize)>(in.value("idxsize"));
        out.sparse = static_cast<decltype(out.sparse)>(in.value("sparse"));
        break;
    }
    case 541: {
        auto& out = *static_cast<DecodedBITEXTRACT4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Rb, 2);
        fill(out.Rc, 3);
        out.datasize = static_cast<decltype(out.datasize)>(in.value("datasize"));
        out.bitsel = static_cast<decltype(out.bitsel)>(in.value("bitsel"));
        break;
    }
    case 542: {
        auto& out = *static_cast<DecodedGATHER7*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Rb, 2);
        fill(out.Rc, 3);
        fill(out.mdidx, 4);
        fill(out.dstbyte, 5);
        fill(out.srchalf, 6);
        out.datasize = static_cast<decltype(out.datasize)>(in.value("datasize"));
        out.idxsize = static_cast<decltype(out.idxsize)>(in.value("idxsize"));
        out.num = static_cast<decltype(out.num)>(in.value("num"));
        break;
    }
    case 543: {
        auto& out = *static_cast<DecodedGENMETADATA6_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Rb, 2);
        fill(out.Rc, 3);
        fill(out.vecidx2, 4);
        fill(out.mdidx, 5);
        out.func = static_cast<decltype(out.func)>(in.value("func"));
        out.fmt = static_cast<decltype(out.fmt)>(in.value("fmt"));
        out.idxsize = static_cast<decltype(out.idxsize)>(in.value("idxsize"));
        out.num = static_cast<decltype(out.num)>(in.value("num"));
        break;
    }
    case 544: {
        auto& out = *static_cast<DecodedGENMETADATA6_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Rb, 2);
        fill(out.Rc, 3);
        fill(out.vecidx6, 4);
        fill(out.mdidx, 5);
        out.func = static_cast<decltype(out.func)>(in.value("func"));
        out.fmt = static_cast<decltype(out.fmt)>(in.value("fmt"));
        out.idxsize = static_cast<decltype(out.idxsize)>(in.value("idxsize"));
        out.num = static_cast<decltype(out.num)>(in.value("num"));
        out.seq = static_cast<decltype(out.seq)>(in.value("seq"));
        out.sortidx = static_cast<decltype(out.sortidx)>(in.value("sortidx"));
        break;
    }
    case 545: {
        auto& out = *static_cast<DecodedVIADDMNMX5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.b, 2);
        fill(out.c, 3);
        fill(out.Pp, 4);
        out.fmt = static_cast<decltype(out.fmt)>(in.value("fmt"));
        out.relu = static_cast<decltype(out.relu)>(in.value("relu"));
        break;
    }
    case 546: {
        auto& out = *static_cast<DecodedVHMNMX5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.b, 2);
        fill(out.Rc, 3);
        fill(out.Pp, 4);
        out.ofmt = static_cast<decltype(out.ofmt)>(in.value("ofmt"));
        out.ftz = static_cast<decltype(out.ftz)>(in.value("ftz"));
        out.nan = static_cast<decltype(out.nan)>(in.value("nan"));
        out.xorsign = static_cast<decltype(out.xorsign)>(in.value("xorsign"));
        out.iswzA = static_cast<decltype(out.iswzA)>(in.value("iswzA"));
        out.iswzB = static_cast<decltype(out.iswzB)>(in.value("iswzB"));
        out.iswzC = static_cast<decltype(out.iswzC)>(in.value("iswzC"));
        break;
    }
    case 547: {
        auto& out = *static_cast<DecodedVIMNMX6*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Pu, 1);
        fill(out.Pv, 2);
        fill(out.Ra, 3);
        fill(out.b, 4);
        fill(out.Pp, 5);
        out.fmt = static_cast<decltype(out.fmt)>(in.value("fmt"));
        out.relu = static_cast<decltype(out.relu)>(in.value("relu"));
        break;
    }
    case 548: {
        auto& out = *static_cast<DecodedFFMA24*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.b, 2);
        fill(out.c, 3);
        out.fmz = static_cast<decltype(out.fmz)>(in.value("fmz"));
        out.rnd = static_cast<decltype(out.rnd)>(in.value("rnd"));
        out.iswzA = static_cast<decltype(out.iswzA)>(in.value("iswzA"));
        out.negA = static_cast<decltype(out.negA)>(in.value("negA"));
        out.iswzB = static_cast<decltype(out.iswzB)>(in.value("iswzB"));
        out.iswzC = static_cast<decltype(out.iswzC)>(in.value("iswzC"));
        out.negC = static_cast<decltype(out.negC)>(in.value("negC"));
        break;
    }
    case 549: {
        auto& out = *static_cast<DecodedFMUL23*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.b, 2);
        out.fmz = static_cast<decltype(out.fmz)>(in.value("fmz"));
        out.rnd = static_cast<decltype(out.rnd)>(in.value("rnd"));
        out.iswzA = static_cast<decltype(out.iswzA)>(in.value("iswzA"));
        out.negA = static_cast<decltype(out.negA)>(in.value("negA"));
        out.iswzB = static_cast<decltype(out.iswzB)>(in.value("iswzB"));
        break;
    }
    case 550: {
        auto& out = *static_cast<DecodedFADD23*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.c, 2);
        out.ftz = static_cast<decltype(out.ftz)>(in.value("ftz"));
        out.rnd = static_cast<decltype(out.rnd)>(in.value("rnd"));
        out.iswzA = static_cast<decltype(out.iswzA)>(in.value("iswzA"));
        out.negA = static_cast<decltype(out.negA)>(in.value("negA"));
        out.iswzC = static_cast<decltype(out.iswzC)>(in.value("iswzC"));
        out.negC = static_cast<decltype(out.negC)>(in.value("negC"));
        break;
    }
    case 551: {
        auto& out = *static_cast<DecodedFMNMX35*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.b, 2);
        fill(out.Rc, 3);
        fill(out.Pp, 4);
        out.ftz = static_cast<decltype(out.ftz)>(in.value("ftz"));
        out.nan = static_cast<decltype(out.nan)>(in.value("nan"));
        break;
    }
    case 552: {
        auto& out = *static_cast<DecodedQFMA44*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.b, 2);
        fill(out.c, 3);
        out.CDfmt = static_cast<decltype(out.CDfmt)>(in.value("CDfmt"));
        out.Afmt = static_cast<decltype(out.Afmt)>(in.value("Afmt"));
        out.Bfmt = static_cast<decltype(out.Bfmt)>(in.value("Bfmt"));
        out.SATFINITE_ = static_cast<decltype(out.SATFINITE_)>(in.value("SATFINITE"));
        out.iswzA = static_cast<decltype(out.iswzA)>(in.value("iswzA"));
        out.iswzB = static_cast<decltype(out.iswzB)>(in.value("iswzB"));
        out.iswzC = static_cast<decltype(out.iswzC)>(in.value("iswzC"));
        out.iswzC_as_B = static_cast<decltype(out.iswzC_as_B)>(in.value("iswzC_as_B"));
        break;
    }
    case 553: {
        auto& out = *static_cast<DecodedQMUL43*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.b, 2);
        out.Dfmt = static_cast<decltype(out.Dfmt)>(in.value("Dfmt"));
        out.Afmt = static_cast<decltype(out.Afmt)>(in.value("Afmt"));
        out.Bfmt = static_cast<decltype(out.Bfmt)>(in.value("Bfmt"));
        out.SATFINITE_ = static_cast<decltype(out.SATFINITE_)>(in.value("SATFINITE"));
        out.iswzA = static_cast<decltype(out.iswzA)>(in.value("iswzA"));
        out.iswzB = static_cast<decltype(out.iswzB)>(in.value("iswzB"));
        break;
    }
    case 554: {
        auto& out = *static_cast<DecodedQADD43*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.c, 2);
        out.CDfmt = static_cast<decltype(out.CDfmt)>(in.value("CDfmt"));
        out.Afmt = static_cast<decltype(out.Afmt)>(in.value("Afmt"));
        out.SATFINITE_ = static_cast<decltype(out.SATFINITE_)>(in.value("SATFINITE"));
        out.iswzA = static_cast<decltype(out.iswzA)>(in.value("iswzA"));
        out.iswzC = static_cast<decltype(out.iswzC)>(in.value("iswzC"));
        break;
    }
    case 555: {
        auto& out = *static_cast<DecodedCREDUX2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.URd, 0);
        fill(out.Ra, 1);
        out.op = static_cast<decltype(out.op)>(in.value("op"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.NaN = static_cast<decltype(out.NaN)>(in.value("NaN"));
        break;
    }
    case 556: {
        auto& out = *static_cast<DecodedSUATOM5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd, 1);
        fill(out.Ra, 2);
        fill(out.Rb, 3);
        fill(out.c, 4);
        out.d = static_cast<decltype(out.d)>(in.value("d"));
        out.ba = static_cast<decltype(out.ba)>(in.value("ba"));
        out.dim = static_cast<decltype(out.dim)>(in.value("dim"));
        out.op = static_cast<decltype(out.op)>(in.value("op"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        out.clamp = static_cast<decltype(out.clamp)>(in.value("clamp"));
        break;
    }
    case 557: {
        auto& out = *static_cast<DecodedSURED3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Ra, 0);
        fill(out.Rb, 1);
        fill(out.c, 2);
        out.d = static_cast<decltype(out.d)>(in.value("d"));
        out.ba = static_cast<decltype(out.ba)>(in.value("ba"));
        out.dim = static_cast<decltype(out.dim)>(in.value("dim"));
        out.op = static_cast<decltype(out.op)>(in.value("op"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        out.clamp = static_cast<decltype(out.clamp)>(in.value("clamp"));
        break;
    }
    case 558: {
        auto& out = *static_cast<DecodedVHMNMX6*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Sb, 2);
        fill(out.Sb1, 3);
        fill(out.Rc, 4);
        fill(out.Pp, 5);
        out.ofmt = static_cast<decltype(out.ofmt)>(in.value("ofmt"));
        out.ftz = static_cast<decltype(out.ftz)>(in.value("ftz"));
        out.nan = static_cast<decltype(out.nan)>(in.value("nan"));
        out.xorsign = static_cast<decltype(out.xorsign)>(in.value("xorsign"));
        out.iswzA = static_cast<decltype(out.iswzA)>(in.value("iswzA"));
        out.iswzC = static_cast<decltype(out.iswzC)>(in.value("iswzC"));
        break;
    }
    case 559: {
        auto& out = *static_cast<DecodedSULD4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd, 1);
        fill(out.Ra, 2);
        fill(out.c, 3);
        out.p = static_cast<decltype(out.p)>(in.value("p"));
        out.dim = static_cast<decltype(out.dim)>(in.value("dim"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        out.rgba = static_cast<decltype(out.rgba)>(in.value("rgba"));
        out.clamp = static_cast<decltype(out.clamp)>(in.value("clamp"));
        out.d = static_cast<decltype(out.d)>(in.value("d"));
        out.ba = static_cast<decltype(out.ba)>(in.value("ba"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        break;
    }
    case 560: {
        auto& out = *static_cast<DecodedSUST3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Ra, 0);
        fill(out.Rb, 1);
        fill(out.c, 2);
        out.p = static_cast<decltype(out.p)>(in.value("p"));
        out.dim = static_cast<decltype(out.dim)>(in.value("dim"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        out.rgba = static_cast<decltype(out.rgba)>(in.value("rgba"));
        out.clamp = static_cast<decltype(out.clamp)>(in.value("clamp"));
        out.d = static_cast<decltype(out.d)>(in.value("d"));
        out.ba = static_cast<decltype(out.ba)>(in.value("ba"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        break;
    }
    case 561: {
        auto& out = *static_cast<DecodedSUQUERY5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd, 1);
        fill(out.Ra, 2);
        fill(out.queryType, 3);
        fill(out.c, 4);
        out.ba = static_cast<decltype(out.ba)>(in.value("ba"));
        out.dim = static_cast<decltype(out.dim)>(in.value("dim"));
        break;
    }
    case 562: {
        auto& out = *static_cast<DecodedUTCBAR1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        out.cluster_sz = static_cast<decltype(out.cluster_sz)>(in.value("cluster_sz"));
        out.flush = static_cast<decltype(out.flush)>(in.value("flush"));
        out.one = static_cast<decltype(out.one)>(in.value("one"));
        break;
    }
    case 563: {
        auto& out = *static_cast<DecodedUMOV_643*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.b, 2);
        break;
    }
    case 564: {
        auto& out = *static_cast<DecodedUSTGR4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URa, 1);
        fill(out.URa_offset, 2);
        fill(out.URb, 3);
        out.e = static_cast<decltype(out.e)>(in.value("e"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.cop2 = static_cast<decltype(out.cop2)>(in.value("cop2"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.one = static_cast<decltype(out.one)>(in.value("one"));
        break;
    }
    case 565: {
        auto& out = *static_cast<DecodedUREDGR4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URa, 1);
        fill(out.URa_offset, 2);
        fill(out.URb, 3);
        out.e = static_cast<decltype(out.e)>(in.value("e"));
        out.op = static_cast<decltype(out.op)>(in.value("op"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.cop2 = static_cast<decltype(out.cop2)>(in.value("cop2"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.one = static_cast<decltype(out.one)>(in.value("one"));
        break;
    }
    case 566: {
        auto& out = *static_cast<DecodedUTCATOMSWS5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.UPu, 1);
        fill(out.URd, 2);
        fill(out.URb, 3);
        fill(out.URc, 4);
        out.cluster_sz = static_cast<decltype(out.cluster_sz)>(in.value("cluster_sz"));
        out.op = static_cast<decltype(out.op)>(in.value("op"));
        out.one = static_cast<decltype(out.one)>(in.value("one"));
        break;
    }
    case 567: {
        auto& out = *static_cast<DecodedUTCBAR4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URa, 1);
        fill(out.URb, 2);
        fill(out.URc, 3);
        out.cluster_sz = static_cast<decltype(out.cluster_sz)>(in.value("cluster_sz"));
        out.paramtype = static_cast<decltype(out.paramtype)>(in.value("paramtype"));
        out.wakeup = static_cast<decltype(out.wakeup)>(in.value("wakeup"));
        out.multicast = static_cast<decltype(out.multicast)>(in.value("multicast"));
        out.one = static_cast<decltype(out.one)>(in.value("one"));
        break;
    }
    case 568: {
        auto& out = *static_cast<DecodedUTCATOMSWS4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.UPu, 1);
        fill(out.URd, 2);
        fill(out.URb, 3);
        out.cluster_sz = static_cast<decltype(out.cluster_sz)>(in.value("cluster_sz"));
        out.op = static_cast<decltype(out.op)>(in.value("op"));
        out.align = static_cast<decltype(out.align)>(in.value("align"));
        out.one = static_cast<decltype(out.one)>(in.value("one"));
        break;
    }
    case 569: {
        auto& out = *static_cast<DecodedUTCHMMA14_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.gdescA, 1);
        fill(out.URa, 2);
        fill(out.gdescB, 3);
        fill(out.URb, 4);
        fill(out.tmemC, 5);
        fill(out.URc, 6);
        fill(out.tmemE, 7);
        fill(out.URe, 8);
        fill(out.idesc, 9);
        fill(out.URh, 10);
        fill(out.URi, 11);
        fill(out.UPp, 12);
        fill(out.scaleU4, 13);
        out.cluster_sz = static_cast<decltype(out.cluster_sz)>(in.value("cluster_sz"));
        out.ws = static_cast<decltype(out.ws)>(in.value("ws"));
        out.reuse_a = static_cast<decltype(out.reuse_a)>(in.value("reuse_a"));
        out.keep_a = static_cast<decltype(out.keep_a)>(in.value("keep_a"));
        out.reuse_b = static_cast<decltype(out.reuse_b)>(in.value("reuse_b"));
        out.keep_b = static_cast<decltype(out.keep_b)>(in.value("keep_b"));
        out.buffer = static_cast<decltype(out.buffer)>(in.value("buffer"));
        out.one = static_cast<decltype(out.one)>(in.value("one"));
        break;
    }
    case 570: {
        auto& out = *static_cast<DecodedUTCHMMA14_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.tmemA, 1);
        fill(out.URa, 2);
        fill(out.gdescB, 3);
        fill(out.URb, 4);
        fill(out.tmemC, 5);
        fill(out.URc, 6);
        fill(out.tmemE, 7);
        fill(out.URe, 8);
        fill(out.idesc, 9);
        fill(out.URh, 10);
        fill(out.URi, 11);
        fill(out.UPp, 12);
        fill(out.scaleU4, 13);
        out.cluster_sz = static_cast<decltype(out.cluster_sz)>(in.value("cluster_sz"));
        out.ws = static_cast<decltype(out.ws)>(in.value("ws"));
        out.ashift = static_cast<decltype(out.ashift)>(in.value("ashift"));
        out.reuse_a = static_cast<decltype(out.reuse_a)>(in.value("reuse_a"));
        out.keep_a = static_cast<decltype(out.keep_a)>(in.value("keep_a"));
        out.reuse_b = static_cast<decltype(out.reuse_b)>(in.value("reuse_b"));
        out.keep_b = static_cast<decltype(out.keep_b)>(in.value("keep_b"));
        out.buffer = static_cast<decltype(out.buffer)>(in.value("buffer"));
        out.one = static_cast<decltype(out.one)>(in.value("one"));
        break;
    }
    case 571: {
        auto& out = *static_cast<DecodedUTCIMMA13_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.gdescA, 1);
        fill(out.URa, 2);
        fill(out.gdescB, 3);
        fill(out.URb, 4);
        fill(out.tmemC, 5);
        fill(out.URc, 6);
        fill(out.tmemE, 7);
        fill(out.URe, 8);
        fill(out.idesc, 9);
        fill(out.URh, 10);
        fill(out.URi, 11);
        fill(out.UPp, 12);
        out.cluster_sz = static_cast<decltype(out.cluster_sz)>(in.value("cluster_sz"));
        out.ws = static_cast<decltype(out.ws)>(in.value("ws"));
        out.reuse_a = static_cast<decltype(out.reuse_a)>(in.value("reuse_a"));
        out.keep_a = static_cast<decltype(out.keep_a)>(in.value("keep_a"));
        out.reuse_b = static_cast<decltype(out.reuse_b)>(in.value("reuse_b"));
        out.keep_b = static_cast<decltype(out.keep_b)>(in.value("keep_b"));
        out.buffer = static_cast<decltype(out.buffer)>(in.value("buffer"));
        out.one = static_cast<decltype(out.one)>(in.value("one"));
        break;
    }
    case 572: {
        auto& out = *static_cast<DecodedUTCIMMA13_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.tmemA, 1);
        fill(out.URa, 2);
        fill(out.gdescB, 3);
        fill(out.URb, 4);
        fill(out.tmemC, 5);
        fill(out.URc, 6);
        fill(out.tmemE, 7);
        fill(out.URe, 8);
        fill(out.idesc, 9);
        fill(out.URh, 10);
        fill(out.URi, 11);
        fill(out.UPp, 12);
        out.cluster_sz = static_cast<decltype(out.cluster_sz)>(in.value("cluster_sz"));
        out.ws = static_cast<decltype(out.ws)>(in.value("ws"));
        out.ashift = static_cast<decltype(out.ashift)>(in.value("ashift"));
        out.reuse_a = static_cast<decltype(out.reuse_a)>(in.value("reuse_a"));
        out.keep_a = static_cast<decltype(out.keep_a)>(in.value("keep_a"));
        out.reuse_b = static_cast<decltype(out.reuse_b)>(in.value("reuse_b"));
        out.keep_b = static_cast<decltype(out.keep_b)>(in.value("keep_b"));
        out.buffer = static_cast<decltype(out.buffer)>(in.value("buffer"));
        out.one = static_cast<decltype(out.one)>(in.value("one"));
        break;
    }
    case 573: {
        auto& out = *static_cast<DecodedUTCOMMA14_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.gdescA, 1);
        fill(out.URa, 2);
        fill(out.gdescB, 3);
        fill(out.URb, 4);
        fill(out.tmemC, 5);
        fill(out.URc, 6);
        fill(out.tmemE, 7);
        fill(out.URe, 8);
        fill(out.idesc, 9);
        fill(out.URh, 10);
        fill(out.tmemI, 11);
        fill(out.URi, 12);
        fill(out.UPp, 13);
        out.cluster_sz = static_cast<decltype(out.cluster_sz)>(in.value("cluster_sz"));
        out.scale_vector_sz = static_cast<decltype(out.scale_vector_sz)>(in.value("scale_vector_sz"));
        out.reuse_a = static_cast<decltype(out.reuse_a)>(in.value("reuse_a"));
        out.keep_a = static_cast<decltype(out.keep_a)>(in.value("keep_a"));
        out.one = static_cast<decltype(out.one)>(in.value("one"));
        break;
    }
    case 574: {
        auto& out = *static_cast<DecodedUTCOMMA14_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.tmemA, 1);
        fill(out.URa, 2);
        fill(out.gdescB, 3);
        fill(out.URb, 4);
        fill(out.tmemC, 5);
        fill(out.URc, 6);
        fill(out.tmemE, 7);
        fill(out.URe, 8);
        fill(out.idesc, 9);
        fill(out.URh, 10);
        fill(out.tmemI, 11);
        fill(out.URi, 12);
        fill(out.UPp, 13);
        out.cluster_sz = static_cast<decltype(out.cluster_sz)>(in.value("cluster_sz"));
        out.scale_vector_sz = static_cast<decltype(out.scale_vector_sz)>(in.value("scale_vector_sz"));
        out.reuse_a = static_cast<decltype(out.reuse_a)>(in.value("reuse_a"));
        out.keep_a = static_cast<decltype(out.keep_a)>(in.value("keep_a"));
        out.one = static_cast<decltype(out.one)>(in.value("one"));
        break;
    }
    case 575: {
        auto& out = *static_cast<DecodedUTCQMMA13_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.gdescA, 1);
        fill(out.URa, 2);
        fill(out.gdescB, 3);
        fill(out.URb, 4);
        fill(out.tmemC, 5);
        fill(out.URc, 6);
        fill(out.tmemE, 7);
        fill(out.URe, 8);
        fill(out.idesc, 9);
        fill(out.URh, 10);
        fill(out.URi, 11);
        fill(out.UPp, 12);
        out.cluster_sz = static_cast<decltype(out.cluster_sz)>(in.value("cluster_sz"));
        out.ws = static_cast<decltype(out.ws)>(in.value("ws"));
        out.reuse_a = static_cast<decltype(out.reuse_a)>(in.value("reuse_a"));
        out.keep_a = static_cast<decltype(out.keep_a)>(in.value("keep_a"));
        out.reuse_b = static_cast<decltype(out.reuse_b)>(in.value("reuse_b"));
        out.keep_b = static_cast<decltype(out.keep_b)>(in.value("keep_b"));
        out.buffer = static_cast<decltype(out.buffer)>(in.value("buffer"));
        out.one = static_cast<decltype(out.one)>(in.value("one"));
        break;
    }
    case 576: {
        auto& out = *static_cast<DecodedUTCQMMA13_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.tmemA, 1);
        fill(out.URa, 2);
        fill(out.gdescB, 3);
        fill(out.URb, 4);
        fill(out.tmemC, 5);
        fill(out.URc, 6);
        fill(out.tmemE, 7);
        fill(out.URe, 8);
        fill(out.idesc, 9);
        fill(out.URh, 10);
        fill(out.URi, 11);
        fill(out.UPp, 12);
        out.cluster_sz = static_cast<decltype(out.cluster_sz)>(in.value("cluster_sz"));
        out.ws = static_cast<decltype(out.ws)>(in.value("ws"));
        out.ashift = static_cast<decltype(out.ashift)>(in.value("ashift"));
        out.reuse_a = static_cast<decltype(out.reuse_a)>(in.value("reuse_a"));
        out.keep_a = static_cast<decltype(out.keep_a)>(in.value("keep_a"));
        out.reuse_b = static_cast<decltype(out.reuse_b)>(in.value("reuse_b"));
        out.keep_b = static_cast<decltype(out.keep_b)>(in.value("keep_b"));
        out.buffer = static_cast<decltype(out.buffer)>(in.value("buffer"));
        out.one = static_cast<decltype(out.one)>(in.value("one"));
        break;
    }
    case 577: {
        auto& out = *static_cast<DecodedUTCATOMSWS3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.URb, 2);
        out.cluster_sz = static_cast<decltype(out.cluster_sz)>(in.value("cluster_sz"));
        out.op = static_cast<decltype(out.op)>(in.value("op"));
        out.one = static_cast<decltype(out.one)>(in.value("one"));
        break;
    }
    case 578: {
        auto& out = *static_cast<DecodedUTCSTSWS2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URb, 1);
        out.cluster_sz = static_cast<decltype(out.cluster_sz)>(in.value("cluster_sz"));
        out.one = static_cast<decltype(out.one)>(in.value("one"));
        break;
    }
    case 579: {
        auto& out = *static_cast<DecodedUTCLDSWS2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        out.cluster_sz = static_cast<decltype(out.cluster_sz)>(in.value("cluster_sz"));
        out.one = static_cast<decltype(out.one)>(in.value("one"));
        break;
    }
    case 580: {
        auto& out = *static_cast<DecodedUTCSHIFT4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.tmemB, 1);
        fill(out.URa, 2);
        fill(out.Sa_offset, 3);
        out.cluster_sz = static_cast<decltype(out.cluster_sz)>(in.value("cluster_sz"));
        out.mode = static_cast<decltype(out.mode)>(in.value("mode"));
        out.one = static_cast<decltype(out.one)>(in.value("one"));
        break;
    }
    case 581: {
        auto& out = *static_cast<DecodedUTCCP6*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.tmemB, 1);
        fill(out.URa, 2);
        fill(out.Sa_offset, 3);
        fill(out.gdescB, 4);
        fill(out.URb, 5);
        out.dst = static_cast<decltype(out.dst)>(in.value("dst"));
        out.src = static_cast<decltype(out.src)>(in.value("src"));
        out.cluster_sz = static_cast<decltype(out.cluster_sz)>(in.value("cluster_sz"));
        out.mode = static_cast<decltype(out.mode)>(in.value("mode"));
        out.src_fmt = static_cast<decltype(out.src_fmt)>(in.value("src_fmt"));
        out.one = static_cast<decltype(out.one)>(in.value("one"));
        break;
    }
    case 582: {
        auto& out = *static_cast<DecodedSTT5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.tmemC, 1);
        fill(out.URc, 2);
        fill(out.Sc_offset, 3);
        fill(out.Rb, 4);
        out.size = static_cast<decltype(out.size)>(in.value("size"));
        break;
    }
    case 583: {
        auto& out = *static_cast<DecodedSTTM5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.tmemC, 1);
        fill(out.URc, 2);
        fill(out.Sc_offset, 3);
        fill(out.Rb, 4);
        out.layout = static_cast<decltype(out.layout)>(in.value("layout"));
        out.num = static_cast<decltype(out.num)>(in.value("num"));
        out.expand = static_cast<decltype(out.expand)>(in.value("expand"));
        break;
    }
    case 584: {
        auto& out = *static_cast<DecodedLDT5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.Rd, 1);
        fill(out.tmemB, 2);
        fill(out.URb, 3);
        fill(out.Sb_offset, 4);
        out.size = static_cast<decltype(out.size)>(in.value("size"));
        break;
    }
    case 585: {
        auto& out = *static_cast<DecodedLDTM5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.Rd, 1);
        fill(out.tmemB, 2);
        fill(out.URb, 3);
        fill(out.Sb_offset, 4);
        out.layout = static_cast<decltype(out.layout)>(in.value("layout"));
        out.num = static_cast<decltype(out.num)>(in.value("num"));
        out.pack = static_cast<decltype(out.pack)>(in.value("pack"));
        break;
    }
    case 586: {
        auto& out = *static_cast<DecodedTEX7*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd2, 1);
        fill(out.Rd, 2);
        fill(out.Ra, 3);
        fill(out.Rb, 4);
        fill(out.paramA, 5);
        fill(out.wmsk, 6);
        out.b = static_cast<decltype(out.b)>(in.value("b"));
        out.rm16 = static_cast<decltype(out.rm16)>(in.value("rm16"));
        out.lodlc = static_cast<decltype(out.lodlc)>(in.value("lodlc"));
        out.aoffi = static_cast<decltype(out.aoffi)>(in.value("aoffi"));
        out.dc = static_cast<decltype(out.dc)>(in.value("dc"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.div = static_cast<decltype(out.div)>(in.value("div"));
        out.nodep = static_cast<decltype(out.nodep)>(in.value("nodep"));
        out.scr = static_cast<decltype(out.scr)>(in.value("scr"));
        out.f16rm = static_cast<decltype(out.f16rm)>(in.value("f16rm"));
        out.ndv = static_cast<decltype(out.ndv)>(in.value("ndv"));
        break;
    }
    case 587: {
        auto& out = *static_cast<DecodedTLD47*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd2, 1);
        fill(out.Rd, 2);
        fill(out.Ra, 3);
        fill(out.Rb, 4);
        fill(out.paramA, 5);
        fill(out.wmsk, 6);
        out.comp = static_cast<decltype(out.comp)>(in.value("comp"));
        out.b = static_cast<decltype(out.b)>(in.value("b"));
        out.rm16 = static_cast<decltype(out.rm16)>(in.value("rm16"));
        out.toff = static_cast<decltype(out.toff)>(in.value("toff"));
        out.dc = static_cast<decltype(out.dc)>(in.value("dc"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.nodep = static_cast<decltype(out.nodep)>(in.value("nodep"));
        out.scr = static_cast<decltype(out.scr)>(in.value("scr"));
        out.f16rm = static_cast<decltype(out.f16rm)>(in.value("f16rm"));
        break;
    }
    case 588: {
        auto& out = *static_cast<DecodedTLD7*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd2, 1);
        fill(out.Rd, 2);
        fill(out.Ra, 3);
        fill(out.Rb, 4);
        fill(out.paramA, 5);
        fill(out.wmsk, 6);
        out.b = static_cast<decltype(out.b)>(in.value("b"));
        out.rm16 = static_cast<decltype(out.rm16)>(in.value("rm16"));
        out.lodlc = static_cast<decltype(out.lodlc)>(in.value("lodlc"));
        out.aoffi = static_cast<decltype(out.aoffi)>(in.value("aoffi"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.ms = static_cast<decltype(out.ms)>(in.value("ms"));
        out.cl = static_cast<decltype(out.cl)>(in.value("cl"));
        out.nodep = static_cast<decltype(out.nodep)>(in.value("nodep"));
        out.scr = static_cast<decltype(out.scr)>(in.value("scr"));
        out.f16rm = static_cast<decltype(out.f16rm)>(in.value("f16rm"));
        break;
    }
    case 589: {
        auto& out = *static_cast<DecodedTXD7*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd2, 1);
        fill(out.Rd, 2);
        fill(out.Ra, 3);
        fill(out.Rb, 4);
        fill(out.paramA, 5);
        fill(out.wmsk, 6);
        out.b = static_cast<decltype(out.b)>(in.value("b"));
        out.rm16 = static_cast<decltype(out.rm16)>(in.value("rm16"));
        out.lc = static_cast<decltype(out.lc)>(in.value("lc"));
        out.aoffi = static_cast<decltype(out.aoffi)>(in.value("aoffi"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.nodep = static_cast<decltype(out.nodep)>(in.value("nodep"));
        out.f16rm = static_cast<decltype(out.f16rm)>(in.value("f16rm"));
        break;
    }
    case 590: {
        auto& out = *static_cast<DecodedUTCMXQMMA14_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.gdescA, 1);
        fill(out.URa, 2);
        fill(out.gdescB, 3);
        fill(out.URb, 4);
        fill(out.tmemC, 5);
        fill(out.URc, 6);
        fill(out.tmemE, 7);
        fill(out.URe, 8);
        fill(out.idesc, 9);
        fill(out.URh, 10);
        fill(out.tmemI, 11);
        fill(out.URi, 12);
        fill(out.UPp, 13);
        out.cluster_sz = static_cast<decltype(out.cluster_sz)>(in.value("cluster_sz"));
        out.reuse_a = static_cast<decltype(out.reuse_a)>(in.value("reuse_a"));
        out.keep_a = static_cast<decltype(out.keep_a)>(in.value("keep_a"));
        out.one = static_cast<decltype(out.one)>(in.value("one"));
        break;
    }
    case 591: {
        auto& out = *static_cast<DecodedUTCMXQMMA14_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.tmemA, 1);
        fill(out.URa, 2);
        fill(out.gdescB, 3);
        fill(out.URb, 4);
        fill(out.tmemC, 5);
        fill(out.URc, 6);
        fill(out.tmemE, 7);
        fill(out.URe, 8);
        fill(out.idesc, 9);
        fill(out.URh, 10);
        fill(out.tmemI, 11);
        fill(out.URi, 12);
        fill(out.UPp, 13);
        out.cluster_sz = static_cast<decltype(out.cluster_sz)>(in.value("cluster_sz"));
        out.reuse_a = static_cast<decltype(out.reuse_a)>(in.value("reuse_a"));
        out.keep_a = static_cast<decltype(out.keep_a)>(in.value("keep_a"));
        out.one = static_cast<decltype(out.one)>(in.value("one"));
        break;
    }
    case 592: {
        auto& out = *static_cast<DecodedUTCQMMA14_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.gdescA, 1);
        fill(out.URa, 2);
        fill(out.gdescB, 3);
        fill(out.URb, 4);
        fill(out.tmemC, 5);
        fill(out.URc, 6);
        fill(out.tmemE, 7);
        fill(out.URe, 8);
        fill(out.idesc, 9);
        fill(out.URh, 10);
        fill(out.tmemI, 11);
        fill(out.URi, 12);
        fill(out.UPp, 13);
        out.cluster_sz = static_cast<decltype(out.cluster_sz)>(in.value("cluster_sz"));
        out.reuse_a = static_cast<decltype(out.reuse_a)>(in.value("reuse_a"));
        out.keep_a = static_cast<decltype(out.keep_a)>(in.value("keep_a"));
        out.one = static_cast<decltype(out.one)>(in.value("one"));
        break;
    }
    case 593: {
        auto& out = *static_cast<DecodedUTCQMMA14_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.tmemA, 1);
        fill(out.URa, 2);
        fill(out.gdescB, 3);
        fill(out.URb, 4);
        fill(out.tmemC, 5);
        fill(out.URc, 6);
        fill(out.tmemE, 7);
        fill(out.URe, 8);
        fill(out.idesc, 9);
        fill(out.URh, 10);
        fill(out.tmemI, 11);
        fill(out.URi, 12);
        fill(out.UPp, 13);
        out.cluster_sz = static_cast<decltype(out.cluster_sz)>(in.value("cluster_sz"));
        out.reuse_a = static_cast<decltype(out.reuse_a)>(in.value("reuse_a"));
        out.keep_a = static_cast<decltype(out.keep_a)>(in.value("keep_a"));
        out.one = static_cast<decltype(out.one)>(in.value("one"));
        break;
    }
    case 594: {
        auto& out = *static_cast<DecodedSPMETADATA6*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Rb, 1);
        fill(out.Rc, 2);
        fill(out.vecidx, 3);
        fill(out.mask, 4);
        fill(out.destidx, 5);
        out.mode = static_cast<decltype(out.mode)>(in.value("mode"));
        out.elsize = static_cast<decltype(out.elsize)>(in.value("elsize"));
        out.idxsize = static_cast<decltype(out.idxsize)>(in.value("idxsize"));
        break;
    }
    case 595: {
        auto& out = *static_cast<DecodedHFMA2_MMA4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.b, 2);
        fill(out.c, 3);
        out.ofmt = static_cast<decltype(out.ofmt)>(in.value("ofmt"));
        out.fmz = static_cast<decltype(out.fmz)>(in.value("fmz"));
        out.satrelu = static_cast<decltype(out.satrelu)>(in.value("satrelu"));
        break;
    }
    case 596: {
        auto& out = *static_cast<DecodedHFMA2_MMA5_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Sb, 2);
        fill(out.Sb1, 3);
        fill(out.Rc, 4);
        out.ofmt = static_cast<decltype(out.ofmt)>(in.value("ofmt"));
        out.fmz = static_cast<decltype(out.fmz)>(in.value("fmz"));
        out.satrelu = static_cast<decltype(out.satrelu)>(in.value("satrelu"));
        break;
    }
    case 597: {
        auto& out = *static_cast<DecodedHFMA2_MMA5_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.b, 2);
        fill(out.c, 3);
        fill(out.Pp, 4);
        out.ofmt = static_cast<decltype(out.ofmt)>(in.value("ofmt"));
        out.fmz = static_cast<decltype(out.fmz)>(in.value("fmz"));
        out.satrelu = static_cast<decltype(out.satrelu)>(in.value("satrelu"));
        break;
    }
    case 598: {
        auto& out = *static_cast<DecodedHFMA2_MMA5_2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Rb, 2);
        fill(out.Sc, 3);
        fill(out.Sc1, 4);
        out.ofmt = static_cast<decltype(out.ofmt)>(in.value("ofmt"));
        out.fmz = static_cast<decltype(out.fmz)>(in.value("fmz"));
        out.satrelu = static_cast<decltype(out.satrelu)>(in.value("satrelu"));
        break;
    }
    case 599: {
        auto& out = *static_cast<DecodedBMMA5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Rb, 2);
        fill(out.Rc, 3);
        fill(out.UPp, 4);
        out.size = static_cast<decltype(out.size)>(in.value("size"));
        out.op = static_cast<decltype(out.op)>(in.value("op"));
        out.accum = static_cast<decltype(out.accum)>(in.value("accum"));
        out.row_A = static_cast<decltype(out.row_A)>(in.value("row_A"));
        out.col_B = static_cast<decltype(out.col_B)>(in.value("col_B"));
        break;
    }
    case 600: {
        auto& out = *static_cast<DecodedHFMA2_MMA6_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Sb, 2);
        fill(out.Sb1, 3);
        fill(out.Rc, 4);
        fill(out.Pp, 5);
        out.ofmt = static_cast<decltype(out.ofmt)>(in.value("ofmt"));
        out.fmz = static_cast<decltype(out.fmz)>(in.value("fmz"));
        out.satrelu = static_cast<decltype(out.satrelu)>(in.value("satrelu"));
        break;
    }
    case 601: {
        auto& out = *static_cast<DecodedHFMA2_MMA6_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.Rb, 2);
        fill(out.Sc, 3);
        fill(out.Sc1, 4);
        fill(out.Pp, 5);
        out.ofmt = static_cast<decltype(out.ofmt)>(in.value("ofmt"));
        out.fmz = static_cast<decltype(out.fmz)>(in.value("fmz"));
        out.satrelu = static_cast<decltype(out.satrelu)>(in.value("satrelu"));
        break;
    }
    case 602: {
        auto& out = *static_cast<DecodedRED3*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Ra, 0);
        fill(out.Ra_offset, 1);
        fill(out.Rb, 2);
        out.e = static_cast<decltype(out.e)>(in.value("e"));
        out.op = static_cast<decltype(out.op)>(in.value("op"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        break;
    }
    case 603: {
        auto& out = *static_cast<DecodedWARPGROUP0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        out.mode = static_cast<decltype(out.mode)>(in.value("mode"));
        break;
    }
    case 604: {
        auto& out = *static_cast<DecodedWARPGROUP2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.gsb, 0);
        fill(out.gsbcnt, 1);
        out.mode = static_cast<decltype(out.mode)>(in.value("mode"));
        out.le = static_cast<decltype(out.le)>(in.value("le"));
        break;
    }
    case 605: {
        auto& out = *static_cast<DecodedULDC5_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.Sa, 2);
        fill(out.Sa_bank, 3);
        fill(out.Sa_addr, 4);
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        break;
    }
    case 606: {
        auto& out = *static_cast<DecodedULDC5_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.Sa, 2);
        fill(out.URa, 3);
        fill(out.Sa_offset, 4);
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        break;
    }
    case 607: {
        auto& out = *static_cast<DecodedULDC5_2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.URa, 2);
        fill(out.Sa_offset, 3);
        fill(out.UPx, 4);
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        break;
    }
    case 608: {
        auto& out = *static_cast<DecodedTEX10*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd2, 1);
        fill(out.Rd, 2);
        fill(out.Ra, 3);
        fill(out.Rb, 4);
        fill(out.bank5, 5);
        fill(out.hdrtblbase6, 6);
        fill(out.tid8, 7);
        fill(out.paramA, 8);
        fill(out.wmsk, 9);
        out.b = static_cast<decltype(out.b)>(in.value("b"));
        out.f16rm = static_cast<decltype(out.f16rm)>(in.value("f16rm"));
        out.lodlc = static_cast<decltype(out.lodlc)>(in.value("lodlc"));
        out.aoffi = static_cast<decltype(out.aoffi)>(in.value("aoffi"));
        out.dc = static_cast<decltype(out.dc)>(in.value("dc"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.ndv = static_cast<decltype(out.ndv)>(in.value("ndv"));
        out.nodep = static_cast<decltype(out.nodep)>(in.value("nodep"));
        out.scr = static_cast<decltype(out.scr)>(in.value("scr"));
        break;
    }
    case 609: {
        auto& out = *static_cast<DecodedTLD410*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd2, 1);
        fill(out.Rd, 2);
        fill(out.Ra, 3);
        fill(out.Rb, 4);
        fill(out.bank5, 5);
        fill(out.hdrtblbase6, 6);
        fill(out.tid8, 7);
        fill(out.paramA, 8);
        fill(out.wmsk, 9);
        out.comp = static_cast<decltype(out.comp)>(in.value("comp"));
        out.b = static_cast<decltype(out.b)>(in.value("b"));
        out.f16rm = static_cast<decltype(out.f16rm)>(in.value("f16rm"));
        out.toff = static_cast<decltype(out.toff)>(in.value("toff"));
        out.dc = static_cast<decltype(out.dc)>(in.value("dc"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.nodep = static_cast<decltype(out.nodep)>(in.value("nodep"));
        out.scr = static_cast<decltype(out.scr)>(in.value("scr"));
        break;
    }
    case 610: {
        auto& out = *static_cast<DecodedTLD10*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd2, 1);
        fill(out.Rd, 2);
        fill(out.Ra, 3);
        fill(out.Rb, 4);
        fill(out.bank5, 5);
        fill(out.hdrtblbase6, 6);
        fill(out.tid8, 7);
        fill(out.paramA, 8);
        fill(out.wmsk, 9);
        out.b = static_cast<decltype(out.b)>(in.value("b"));
        out.f16rm = static_cast<decltype(out.f16rm)>(in.value("f16rm"));
        out.lodlc = static_cast<decltype(out.lodlc)>(in.value("lodlc"));
        out.aoffi = static_cast<decltype(out.aoffi)>(in.value("aoffi"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.ms = static_cast<decltype(out.ms)>(in.value("ms"));
        out.cl = static_cast<decltype(out.cl)>(in.value("cl"));
        out.nodep = static_cast<decltype(out.nodep)>(in.value("nodep"));
        out.scr = static_cast<decltype(out.scr)>(in.value("scr"));
        break;
    }
    case 611: {
        auto& out = *static_cast<DecodedTMML8_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd2, 0);
        fill(out.Rd, 1);
        fill(out.Ra, 2);
        fill(out.Rb, 3);
        fill(out.bank5, 4);
        fill(out.tsPtrIdx, 5);
        fill(out.paramA, 6);
        fill(out.wmsk, 7);
        out.lod = static_cast<decltype(out.lod)>(in.value("lod"));
        out.ndv = static_cast<decltype(out.ndv)>(in.value("ndv"));
        out.nodep = static_cast<decltype(out.nodep)>(in.value("nodep"));
        out.b = static_cast<decltype(out.b)>(in.value("b"));
        break;
    }
    case 612: {
        auto& out = *static_cast<DecodedTMML8_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd2, 0);
        fill(out.Rd, 1);
        fill(out.Ra, 2);
        fill(out.Rb, 3);
        fill(out.URc, 4);
        fill(out.tid8, 5);
        fill(out.paramA, 6);
        fill(out.wmsk, 7);
        out.lod = static_cast<decltype(out.lod)>(in.value("lod"));
        out.ndv = static_cast<decltype(out.ndv)>(in.value("ndv"));
        out.nodep = static_cast<decltype(out.nodep)>(in.value("nodep"));
        break;
    }
    case 613: {
        auto& out = *static_cast<DecodedTMML9*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd2, 0);
        fill(out.Rd, 1);
        fill(out.Ra, 2);
        fill(out.Rb, 3);
        fill(out.bank5, 4);
        fill(out.hdrtblbase6, 5);
        fill(out.tid8, 6);
        fill(out.paramA, 7);
        fill(out.wmsk, 8);
        out.b = static_cast<decltype(out.b)>(in.value("b"));
        out.lod = static_cast<decltype(out.lod)>(in.value("lod"));
        out.ndv = static_cast<decltype(out.ndv)>(in.value("ndv"));
        out.nodep = static_cast<decltype(out.nodep)>(in.value("nodep"));
        break;
    }
    case 614: {
        auto& out = *static_cast<DecodedTXD10*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd2, 1);
        fill(out.Rd, 2);
        fill(out.Ra, 3);
        fill(out.Rb, 4);
        fill(out.bank5, 5);
        fill(out.hdrtblbase6, 6);
        fill(out.tid8, 7);
        fill(out.paramA, 8);
        fill(out.wmsk, 9);
        out.b = static_cast<decltype(out.b)>(in.value("b"));
        out.f16rm = static_cast<decltype(out.f16rm)>(in.value("f16rm"));
        out.lc = static_cast<decltype(out.lc)>(in.value("lc"));
        out.aoffi = static_cast<decltype(out.aoffi)>(in.value("aoffi"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.nodep = static_cast<decltype(out.nodep)>(in.value("nodep"));
        break;
    }
    case 615: {
        auto& out = *static_cast<DecodedTXQ7_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd2, 0);
        fill(out.Rd, 1);
        fill(out.Ra, 2);
        fill(out.query, 3);
        fill(out.bank5, 4);
        fill(out.tsPtrIdx, 5);
        fill(out.wmsk, 6);
        out.nodep = static_cast<decltype(out.nodep)>(in.value("nodep"));
        out.b = static_cast<decltype(out.b)>(in.value("b"));
        break;
    }
    case 616: {
        auto& out = *static_cast<DecodedTXQ7_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd2, 0);
        fill(out.Rd, 1);
        fill(out.Ra, 2);
        fill(out.query, 3);
        fill(out.URc, 4);
        fill(out.tid8, 5);
        fill(out.wmsk, 6);
        out.nodep = static_cast<decltype(out.nodep)>(in.value("nodep"));
        break;
    }
    case 617: {
        auto& out = *static_cast<DecodedTXQ8*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd2, 0);
        fill(out.Rd, 1);
        fill(out.Ra, 2);
        fill(out.query, 3);
        fill(out.bank5, 4);
        fill(out.hdrtblbase6, 5);
        fill(out.tid8, 6);
        fill(out.wmsk, 7);
        out.b = static_cast<decltype(out.b)>(in.value("b"));
        out.nodep = static_cast<decltype(out.nodep)>(in.value("nodep"));
        break;
    }
    case 618: {
        auto& out = *static_cast<DecodedFOOTPRINT8_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd2, 1);
        fill(out.Rd, 2);
        fill(out.Ra, 3);
        fill(out.Rb, 4);
        fill(out.bank5, 5);
        fill(out.tsPtrIdx, 6);
        fill(out.paramA, 7);
        out.mode = static_cast<decltype(out.mode)>(in.value("mode"));
        out.lodctrl = static_cast<decltype(out.lodctrl)>(in.value("lodctrl"));
        out.lodlc = static_cast<decltype(out.lodlc)>(in.value("lodlc"));
        out.ndv = static_cast<decltype(out.ndv)>(in.value("ndv"));
        out.nodep = static_cast<decltype(out.nodep)>(in.value("nodep"));
        out.b = static_cast<decltype(out.b)>(in.value("b"));
        out.scr = static_cast<decltype(out.scr)>(in.value("scr"));
        break;
    }
    case 619: {
        auto& out = *static_cast<DecodedFOOTPRINT8_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd2, 1);
        fill(out.Rd, 2);
        fill(out.Ra, 3);
        fill(out.Rb, 4);
        fill(out.URc, 5);
        fill(out.tid8, 6);
        fill(out.paramA, 7);
        out.scr = static_cast<decltype(out.scr)>(in.value("scr"));
        out.mode = static_cast<decltype(out.mode)>(in.value("mode"));
        out.lodctrl = static_cast<decltype(out.lodctrl)>(in.value("lodctrl"));
        out.lodlc = static_cast<decltype(out.lodlc)>(in.value("lodlc"));
        out.ndv = static_cast<decltype(out.ndv)>(in.value("ndv"));
        out.nodep = static_cast<decltype(out.nodep)>(in.value("nodep"));
        break;
    }
    case 620: {
        auto& out = *static_cast<DecodedFOOTPRINT9*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Pu, 0);
        fill(out.Rd2, 1);
        fill(out.Rd, 2);
        fill(out.Ra, 3);
        fill(out.Rb, 4);
        fill(out.bank5, 5);
        fill(out.hdrtblbase6, 6);
        fill(out.tid8, 7);
        fill(out.paramA, 8);
        out.b = static_cast<decltype(out.b)>(in.value("b"));
        out.mode = static_cast<decltype(out.mode)>(in.value("mode"));
        out.lodctrl = static_cast<decltype(out.lodctrl)>(in.value("lodctrl"));
        out.lodlc = static_cast<decltype(out.lodlc)>(in.value("lodlc"));
        out.ndv = static_cast<decltype(out.ndv)>(in.value("ndv"));
        out.nodep = static_cast<decltype(out.nodep)>(in.value("nodep"));
        out.scr = static_cast<decltype(out.scr)>(in.value("scr"));
        break;
    }
    case 621: {
        auto& out = *static_cast<DecodedCCTLT2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Sb_bank, 0);
        fill(out.Sb_offset, 1);
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        break;
    }
    case 622: {
        auto& out = *static_cast<DecodedHGMMA7_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.gdesc, 2);
        fill(out.URb, 3);
        fill(out.Rc, 4);
        fill(out.UPp, 5);
        fill(out.gsb, 6);
        out.size = static_cast<decltype(out.size)>(in.value("size"));
        out.dstfmt = static_cast<decltype(out.dstfmt)>(in.value("dstfmt"));
        out.srcfmt = static_cast<decltype(out.srcfmt)>(in.value("srcfmt"));
        out.negB = static_cast<decltype(out.negB)>(in.value("negB"));
        out.tnspB = static_cast<decltype(out.tnspB)>(in.value("tnspB"));
        break;
    }
    case 623: {
        auto& out = *static_cast<DecodedHGMMA7_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.gdesc, 1);
        fill(out.URa, 2);
        fill(out.Rb, 3);
        fill(out.Rc, 4);
        fill(out.UPp, 5);
        fill(out.gsb, 6);
        out.size = static_cast<decltype(out.size)>(in.value("size"));
        out.dstfmt = static_cast<decltype(out.dstfmt)>(in.value("dstfmt"));
        out.srcfmt = static_cast<decltype(out.srcfmt)>(in.value("srcfmt"));
        out.negA = static_cast<decltype(out.negA)>(in.value("negA"));
        out.tnspA = static_cast<decltype(out.tnspA)>(in.value("tnspA"));
        break;
    }
    case 624: {
        auto& out = *static_cast<DecodedHGMMA9_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.gdesc, 2);
        fill(out.URb, 3);
        fill(out.Rc, 4);
        fill(out.UPp, 5);
        fill(out.Re, 6);
        fill(out.id, 7);
        fill(out.gsb, 8);
        out.sp = static_cast<decltype(out.sp)>(in.value("sp"));
        out.spformat = static_cast<decltype(out.spformat)>(in.value("spformat"));
        out.size = static_cast<decltype(out.size)>(in.value("size"));
        out.dstfmt = static_cast<decltype(out.dstfmt)>(in.value("dstfmt"));
        out.srcfmt = static_cast<decltype(out.srcfmt)>(in.value("srcfmt"));
        out.negB = static_cast<decltype(out.negB)>(in.value("negB"));
        out.tnspB = static_cast<decltype(out.tnspB)>(in.value("tnspB"));
        break;
    }
    case 625: {
        auto& out = *static_cast<DecodedHGMMA9_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.gdesc, 1);
        fill(out.URa, 2);
        fill(out.Rb, 3);
        fill(out.Rc, 4);
        fill(out.UPp, 5);
        fill(out.Re, 6);
        fill(out.id, 7);
        fill(out.gsb, 8);
        out.sp = static_cast<decltype(out.sp)>(in.value("sp"));
        out.spformat = static_cast<decltype(out.spformat)>(in.value("spformat"));
        out.size = static_cast<decltype(out.size)>(in.value("size"));
        out.dstfmt = static_cast<decltype(out.dstfmt)>(in.value("dstfmt"));
        out.srcfmt = static_cast<decltype(out.srcfmt)>(in.value("srcfmt"));
        out.negA = static_cast<decltype(out.negA)>(in.value("negA"));
        out.tnspA = static_cast<decltype(out.tnspA)>(in.value("tnspA"));
        break;
    }
    case 626: {
        auto& out = *static_cast<DecodedIGMMA7_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.gdesc, 2);
        fill(out.URb, 3);
        fill(out.Rc, 4);
        fill(out.UPp, 5);
        fill(out.gsb, 6);
        out.size = static_cast<decltype(out.size)>(in.value("size"));
        out.srcfmtA = static_cast<decltype(out.srcfmtA)>(in.value("srcfmtA"));
        out.srcfmtB = static_cast<decltype(out.srcfmtB)>(in.value("srcfmtB"));
        out.sat = static_cast<decltype(out.sat)>(in.value("sat"));
        break;
    }
    case 627: {
        auto& out = *static_cast<DecodedIGMMA7_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.gdesc, 1);
        fill(out.URa, 2);
        fill(out.Rb, 3);
        fill(out.Rc, 4);
        fill(out.UPp, 5);
        fill(out.gsb, 6);
        out.size = static_cast<decltype(out.size)>(in.value("size"));
        out.srcfmtA = static_cast<decltype(out.srcfmtA)>(in.value("srcfmtA"));
        out.srcfmtB = static_cast<decltype(out.srcfmtB)>(in.value("srcfmtB"));
        out.sat = static_cast<decltype(out.sat)>(in.value("sat"));
        break;
    }
    case 628: {
        auto& out = *static_cast<DecodedIGMMA9_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.gdesc, 2);
        fill(out.URb, 3);
        fill(out.Rc, 4);
        fill(out.UPp, 5);
        fill(out.Re, 6);
        fill(out.id, 7);
        fill(out.gsb, 8);
        out.sp = static_cast<decltype(out.sp)>(in.value("sp"));
        out.spformat = static_cast<decltype(out.spformat)>(in.value("spformat"));
        out.size = static_cast<decltype(out.size)>(in.value("size"));
        out.srcfmtA = static_cast<decltype(out.srcfmtA)>(in.value("srcfmtA"));
        out.srcfmtB = static_cast<decltype(out.srcfmtB)>(in.value("srcfmtB"));
        out.sat = static_cast<decltype(out.sat)>(in.value("sat"));
        break;
    }
    case 629: {
        auto& out = *static_cast<DecodedIGMMA9_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.gdesc, 1);
        fill(out.URa, 2);
        fill(out.Rb, 3);
        fill(out.Rc, 4);
        fill(out.UPp, 5);
        fill(out.Re, 6);
        fill(out.id, 7);
        fill(out.gsb, 8);
        out.sp = static_cast<decltype(out.sp)>(in.value("sp"));
        out.spformat = static_cast<decltype(out.spformat)>(in.value("spformat"));
        out.size = static_cast<decltype(out.size)>(in.value("size"));
        out.srcfmtA = static_cast<decltype(out.srcfmtA)>(in.value("srcfmtA"));
        out.srcfmtB = static_cast<decltype(out.srcfmtB)>(in.value("srcfmtB"));
        out.sat = static_cast<decltype(out.sat)>(in.value("sat"));
        break;
    }
    case 630: {
        auto& out = *static_cast<DecodedBGMMA7_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.gdesc, 2);
        fill(out.URb, 3);
        fill(out.Rc, 4);
        fill(out.UPp, 5);
        fill(out.gsb, 6);
        out.size = static_cast<decltype(out.size)>(in.value("size"));
        out.op = static_cast<decltype(out.op)>(in.value("op"));
        out.accum = static_cast<decltype(out.accum)>(in.value("accum"));
        break;
    }
    case 631: {
        auto& out = *static_cast<DecodedBGMMA7_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.gdesc, 1);
        fill(out.URa, 2);
        fill(out.Rb, 3);
        fill(out.Rc, 4);
        fill(out.UPp, 5);
        fill(out.gsb, 6);
        out.size = static_cast<decltype(out.size)>(in.value("size"));
        out.op = static_cast<decltype(out.op)>(in.value("op"));
        out.accum = static_cast<decltype(out.accum)>(in.value("accum"));
        break;
    }
    case 632: {
        auto& out = *static_cast<DecodedQGMMA7_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.gdesc, 2);
        fill(out.URb, 3);
        fill(out.Rc, 4);
        fill(out.UPp, 5);
        fill(out.gsb, 6);
        out.size = static_cast<decltype(out.size)>(in.value("size"));
        out.dstfmt = static_cast<decltype(out.dstfmt)>(in.value("dstfmt"));
        out.srcfmtA = static_cast<decltype(out.srcfmtA)>(in.value("srcfmtA"));
        out.srcfmtB = static_cast<decltype(out.srcfmtB)>(in.value("srcfmtB"));
        out.negB = static_cast<decltype(out.negB)>(in.value("negB"));
        break;
    }
    case 633: {
        auto& out = *static_cast<DecodedQGMMA7_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.gdesc, 1);
        fill(out.URa, 2);
        fill(out.Rb, 3);
        fill(out.Rc, 4);
        fill(out.UPp, 5);
        fill(out.gsb, 6);
        out.size = static_cast<decltype(out.size)>(in.value("size"));
        out.dstfmt = static_cast<decltype(out.dstfmt)>(in.value("dstfmt"));
        out.srcfmtA = static_cast<decltype(out.srcfmtA)>(in.value("srcfmtA"));
        out.srcfmtB = static_cast<decltype(out.srcfmtB)>(in.value("srcfmtB"));
        out.negA = static_cast<decltype(out.negA)>(in.value("negA"));
        break;
    }
    case 634: {
        auto& out = *static_cast<DecodedQGMMA9_0*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.Ra, 1);
        fill(out.gdesc, 2);
        fill(out.URb, 3);
        fill(out.Rc, 4);
        fill(out.UPp, 5);
        fill(out.Re, 6);
        fill(out.id, 7);
        fill(out.gsb, 8);
        out.sp = static_cast<decltype(out.sp)>(in.value("sp"));
        out.spformat = static_cast<decltype(out.spformat)>(in.value("spformat"));
        out.size = static_cast<decltype(out.size)>(in.value("size"));
        out.dstfmt = static_cast<decltype(out.dstfmt)>(in.value("dstfmt"));
        out.srcfmtA = static_cast<decltype(out.srcfmtA)>(in.value("srcfmtA"));
        out.srcfmtB = static_cast<decltype(out.srcfmtB)>(in.value("srcfmtB"));
        out.negB = static_cast<decltype(out.negB)>(in.value("negB"));
        break;
    }
    case 635: {
        auto& out = *static_cast<DecodedQGMMA9_1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.gdesc, 1);
        fill(out.URa, 2);
        fill(out.Rb, 3);
        fill(out.Rc, 4);
        fill(out.UPp, 5);
        fill(out.Re, 6);
        fill(out.id, 7);
        fill(out.gsb, 8);
        out.sp = static_cast<decltype(out.sp)>(in.value("sp"));
        out.spformat = static_cast<decltype(out.spformat)>(in.value("spformat"));
        out.size = static_cast<decltype(out.size)>(in.value("size"));
        out.dstfmt = static_cast<decltype(out.dstfmt)>(in.value("dstfmt"));
        out.srcfmtA = static_cast<decltype(out.srcfmtA)>(in.value("srcfmtA"));
        out.srcfmtB = static_cast<decltype(out.srcfmtB)>(in.value("srcfmtB"));
        out.negA = static_cast<decltype(out.negA)>(in.value("negA"));
        break;
    }
    case 636: {
        auto& out = *static_cast<DecodedULDC4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.URa, 2);
        fill(out.Sa_offset, 3);
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        break;
    }
    case 637: {
        auto& out = *static_cast<DecodedRED4*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Ra, 0);
        fill(out.Ra_URc, 1);
        fill(out.Ra_offset, 2);
        fill(out.Rb, 3);
        out.e = static_cast<decltype(out.e)>(in.value("e"));
        out.op = static_cast<decltype(out.op)>(in.value("op"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        out.input_reg_sz_32_dist = static_cast<decltype(out.input_reg_sz_32_dist)>(in.value("input_reg_sz_32_dist"));
        out.input_reg_sz_64_dist = static_cast<decltype(out.input_reg_sz_64_dist)>(in.value("input_reg_sz_64_dist"));
        break;
    }
    case 638: {
        auto& out = *static_cast<DecodedRED5*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.memoryDescriptor, 0);
        fill(out.Ra_URc, 1);
        fill(out.Ra, 2);
        fill(out.Ra_offset, 3);
        fill(out.Rb, 4);
        out.e = static_cast<decltype(out.e)>(in.value("e"));
        out.op = static_cast<decltype(out.op)>(in.value("op"));
        out.cop = static_cast<decltype(out.cop)>(in.value("cop"));
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        out.sem = static_cast<decltype(out.sem)>(in.value("sem"));
        out.sco = static_cast<decltype(out.sco)>(in.value("sco"));
        out.private_ = static_cast<decltype(out.private_)>(in.value("private"));
        out.input_reg_sz_64_dist = static_cast<decltype(out.input_reg_sz_64_dist)>(in.value("input_reg_sz_64_dist"));
        break;
    }
    case 639: {
        auto& out = *static_cast<DecodedHGMMA6*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.gdesc, 1);
        fill(out.URa, 2);
        fill(out.Rc, 3);
        fill(out.UPp, 4);
        fill(out.gsb, 5);
        out.size = static_cast<decltype(out.size)>(in.value("size"));
        out.dstfmt = static_cast<decltype(out.dstfmt)>(in.value("dstfmt"));
        out.srcfmt = static_cast<decltype(out.srcfmt)>(in.value("srcfmt"));
        out.negA = static_cast<decltype(out.negA)>(in.value("negA"));
        out.negB = static_cast<decltype(out.negB)>(in.value("negB"));
        out.tnspA = static_cast<decltype(out.tnspA)>(in.value("tnspA"));
        out.tnspB = static_cast<decltype(out.tnspB)>(in.value("tnspB"));
        break;
    }
    case 640: {
        auto& out = *static_cast<DecodedHGMMA8*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.gdesc, 1);
        fill(out.URa, 2);
        fill(out.Rc, 3);
        fill(out.UPp, 4);
        fill(out.Re, 5);
        fill(out.id, 6);
        fill(out.gsb, 7);
        out.sp = static_cast<decltype(out.sp)>(in.value("sp"));
        out.spformat = static_cast<decltype(out.spformat)>(in.value("spformat"));
        out.size = static_cast<decltype(out.size)>(in.value("size"));
        out.dstfmt = static_cast<decltype(out.dstfmt)>(in.value("dstfmt"));
        out.srcfmt = static_cast<decltype(out.srcfmt)>(in.value("srcfmt"));
        out.negA = static_cast<decltype(out.negA)>(in.value("negA"));
        out.negB = static_cast<decltype(out.negB)>(in.value("negB"));
        out.tnspA = static_cast<decltype(out.tnspA)>(in.value("tnspA"));
        out.tnspB = static_cast<decltype(out.tnspB)>(in.value("tnspB"));
        break;
    }
    case 641: {
        auto& out = *static_cast<DecodedIGMMA6*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.gdesc, 1);
        fill(out.URa, 2);
        fill(out.Rc, 3);
        fill(out.UPp, 4);
        fill(out.gsb, 5);
        out.size = static_cast<decltype(out.size)>(in.value("size"));
        out.srcfmtA = static_cast<decltype(out.srcfmtA)>(in.value("srcfmtA"));
        out.srcfmtB = static_cast<decltype(out.srcfmtB)>(in.value("srcfmtB"));
        out.sat = static_cast<decltype(out.sat)>(in.value("sat"));
        break;
    }
    case 642: {
        auto& out = *static_cast<DecodedIGMMA8*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.gdesc, 1);
        fill(out.URa, 2);
        fill(out.Rc, 3);
        fill(out.UPp, 4);
        fill(out.Re, 5);
        fill(out.id, 6);
        fill(out.gsb, 7);
        out.sp = static_cast<decltype(out.sp)>(in.value("sp"));
        out.spformat = static_cast<decltype(out.spformat)>(in.value("spformat"));
        out.size = static_cast<decltype(out.size)>(in.value("size"));
        out.srcfmtA = static_cast<decltype(out.srcfmtA)>(in.value("srcfmtA"));
        out.srcfmtB = static_cast<decltype(out.srcfmtB)>(in.value("srcfmtB"));
        out.sat = static_cast<decltype(out.sat)>(in.value("sat"));
        break;
    }
    case 643: {
        auto& out = *static_cast<DecodedBGMMA6*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.gdesc, 1);
        fill(out.URa, 2);
        fill(out.Rc, 3);
        fill(out.UPp, 4);
        fill(out.gsb, 5);
        out.size = static_cast<decltype(out.size)>(in.value("size"));
        out.op = static_cast<decltype(out.op)>(in.value("op"));
        out.accum = static_cast<decltype(out.accum)>(in.value("accum"));
        break;
    }
    case 644: {
        auto& out = *static_cast<DecodedQGMMA6*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.gdesc, 1);
        fill(out.URa, 2);
        fill(out.Rc, 3);
        fill(out.UPp, 4);
        fill(out.gsb, 5);
        out.size = static_cast<decltype(out.size)>(in.value("size"));
        out.dstfmt = static_cast<decltype(out.dstfmt)>(in.value("dstfmt"));
        out.srcfmtA = static_cast<decltype(out.srcfmtA)>(in.value("srcfmtA"));
        out.srcfmtB = static_cast<decltype(out.srcfmtB)>(in.value("srcfmtB"));
        out.negA = static_cast<decltype(out.negA)>(in.value("negA"));
        out.negB = static_cast<decltype(out.negB)>(in.value("negB"));
        break;
    }
    case 645: {
        auto& out = *static_cast<DecodedQGMMA8*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.Rd, 0);
        fill(out.gdesc, 1);
        fill(out.URa, 2);
        fill(out.Rc, 3);
        fill(out.UPp, 4);
        fill(out.Re, 5);
        fill(out.id, 6);
        fill(out.gsb, 7);
        out.sp = static_cast<decltype(out.sp)>(in.value("sp"));
        out.spformat = static_cast<decltype(out.spformat)>(in.value("spformat"));
        out.size = static_cast<decltype(out.size)>(in.value("size"));
        out.dstfmt = static_cast<decltype(out.dstfmt)>(in.value("dstfmt"));
        out.srcfmtA = static_cast<decltype(out.srcfmtA)>(in.value("srcfmtA"));
        out.srcfmtB = static_cast<decltype(out.srcfmtB)>(in.value("srcfmtB"));
        out.negA = static_cast<decltype(out.negA)>(in.value("negA"));
        out.negB = static_cast<decltype(out.negB)>(in.value("negB"));
        break;
    }
    case 646: {
        auto& out = *static_cast<DecodedULDC6*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.UPg, 0);
        fill(out.URd, 1);
        fill(out.Sa, 2);
        fill(out.Sa_bank, 3);
        fill(out.URa, 4);
        fill(out.Sa_offset, 5);
        out.sz = static_cast<decltype(out.sz)>(in.value("sz"));
        break;
    }
    case 647: {
        auto& out = *static_cast<DecodedWARPGROUPSET1*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.URb, 0);
        out.mode = static_cast<decltype(out.mode)>(in.value("mode"));
        break;
    }
    case 648: {
        auto& out = *static_cast<DecodedWARPGROUPSET2*>(storage);
        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);
        out.subclass = mf.subclass;
        fill(out.URb, 0);
        fill(out.gsb, 1);
        out.mode = static_cast<decltype(out.mode)>(in.value("mode"));
        break;
    }
    }
}

inline void fill_operand_fields(std::uint32_t vi,
                                const DecodedInstruction* inst,
                                const OperandValue* out[16]) {
    if (!inst || vi >= isa::kNumVariants) return;
    switch (kShapeManifests[vi].group) {
    case 0: {
        const auto& o = *static_cast<const DecodedMOV2*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.b;
        break;
    }
    case 1: {
        const auto& o = *static_cast<const DecodedMOV3*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.b;
        out[2] = &o.PixMaskU04;
        break;
    }
    case 2: {
        const auto& o = *static_cast<const DecodedP2R4*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Pr;
        out[2] = &o.Ra;
        out[3] = &o.b;
        break;
    }
    case 3: {
        const auto& o = *static_cast<const DecodedR2P3*>(inst);
        out[0] = &o.PR;
        out[1] = &o.Ra;
        out[2] = &o.b;
        break;
    }
    case 4: {
        const auto& o = *static_cast<const DecodedSEL4*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.b;
        out[3] = &o.Pp;
        break;
    }
    case 5: {
        const auto& o = *static_cast<const DecodedFSEL4*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.b;
        out[3] = &o.Pp;
        break;
    }
    case 6: {
        const auto& o = *static_cast<const DecodedFMNMX4*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.b;
        out[3] = &o.Pp;
        break;
    }
    case 7: {
        const auto& o = *static_cast<const DecodedFMNMX5*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Pu;
        out[2] = &o.Ra;
        out[3] = &o.b;
        out[4] = &o.Pp;
        break;
    }
    case 8: {
        const auto& o = *static_cast<const DecodedFSET4*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.b;
        out[3] = &o.Pp;
        break;
    }
    case 9: {
        const auto& o = *static_cast<const DecodedFSET3*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.b;
        break;
    }
    case 10: {
        const auto& o = *static_cast<const DecodedFSETP5*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Pv;
        out[2] = &o.Ra;
        out[3] = &o.b;
        out[4] = &o.Pp;
        break;
    }
    case 11: {
        const auto& o = *static_cast<const DecodedFSETP3*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Ra;
        out[2] = &o.b;
        break;
    }
    case 12: {
        const auto& o = *static_cast<const DecodedISETP6*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Pv;
        out[2] = &o.Ra;
        out[3] = &o.b;
        out[4] = &o.Pp;
        out[5] = &o.Pr;
        break;
    }
    case 13: {
        const auto& o = *static_cast<const DecodedISETP5*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Pv;
        out[2] = &o.Ra;
        out[3] = &o.b;
        out[4] = &o.Pp;
        break;
    }
    case 14: {
        const auto& o = *static_cast<const DecodedISETP4*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Ra;
        out[2] = &o.b;
        out[3] = &o.Pr;
        break;
    }
    case 15: {
        const auto& o = *static_cast<const DecodedISETP3*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Ra;
        out[2] = &o.b;
        break;
    }
    case 16: {
        const auto& o = *static_cast<const DecodedIADD36*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Pu;
        out[2] = &o.Pv;
        out[3] = &o.Ra;
        out[4] = &o.b;
        out[5] = &o.Rc;
        break;
    }
    case 17: {
        const auto& o = *static_cast<const DecodedIADD38*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Pu;
        out[2] = &o.Pv;
        out[3] = &o.Ra;
        out[4] = &o.b;
        out[5] = &o.Rc;
        out[6] = &o.Pp;
        out[7] = &o.Pq;
        break;
    }
    case 18: {
        const auto& o = *static_cast<const DecodedISCADD5*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Pu;
        out[2] = &o.Ra;
        out[3] = &o.b;
        out[4] = &o.scaleU5;
        break;
    }
    case 19: {
        const auto& o = *static_cast<const DecodedLEA6_0*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Pu;
        out[2] = &o.Ra;
        out[3] = &o.b;
        out[4] = &o.c;
        out[5] = &o.scaleU5;
        break;
    }
    case 20: {
        const auto& o = *static_cast<const DecodedLEA6_1*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Pu;
        out[2] = &o.Ra;
        out[3] = &o.b;
        out[4] = &o.scaleU5;
        out[5] = &o.Pp;
        break;
    }
    case 21: {
        const auto& o = *static_cast<const DecodedLEA5*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Pu;
        out[2] = &o.Ra;
        out[3] = &o.b;
        out[4] = &o.scaleU5;
        break;
    }
    case 22: {
        const auto& o = *static_cast<const DecodedLEA7*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Pu;
        out[2] = &o.Ra;
        out[3] = &o.b;
        out[4] = &o.c;
        out[5] = &o.scaleU5;
        out[6] = &o.Pp;
        break;
    }
    case 23: {
        const auto& o = *static_cast<const DecodedLOP5*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd;
        out[2] = &o.Ra;
        out[3] = &o.b;
        out[4] = &o.Pp;
        break;
    }
    case 24: {
        const auto& o = *static_cast<const DecodedLOP4*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd;
        out[2] = &o.Ra;
        out[3] = &o.b;
        break;
    }
    case 25: {
        const auto& o = *static_cast<const DecodedLOP37*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd;
        out[2] = &o.Ra;
        out[3] = &o.b;
        out[4] = &o.Rc;
        out[5] = &o.imm8;
        out[6] = &o.Pp;
        break;
    }
    case 26: {
        const auto& o = *static_cast<const DecodedLOP36_0*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd;
        out[2] = &o.Ra;
        out[3] = &o.b;
        out[4] = &o.Rc;
        out[5] = &o.Pp;
        break;
    }
    case 27: {
        const auto& o = *static_cast<const DecodedLOP36_1*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd;
        out[2] = &o.Ra;
        out[3] = &o.b;
        out[4] = &o.Rc;
        out[5] = &o.imm8;
        break;
    }
    case 28: {
        const auto& o = *static_cast<const DecodedLOP35*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd;
        out[2] = &o.Ra;
        out[3] = &o.b;
        out[4] = &o.Rc;
        break;
    }
    case 29: {
        const auto& o = *static_cast<const DecodedIABS2*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.b;
        break;
    }
    case 30: {
        const auto& o = *static_cast<const DecodedPRMT4*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.b;
        out[3] = &o.c;
        break;
    }
    case 31: {
        const auto& o = *static_cast<const DecodedIMNMX7*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Pv;
        out[2] = &o.Rd;
        out[3] = &o.Ra;
        out[4] = &o.b;
        out[5] = &o.Pp;
        out[6] = &o.Pq;
        break;
    }
    case 32: {
        const auto& o = *static_cast<const DecodedIMNMX6*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Pv;
        out[2] = &o.Rd;
        out[3] = &o.Ra;
        out[4] = &o.b;
        out[5] = &o.Pp;
        break;
    }
    case 33: {
        const auto& o = *static_cast<const DecodedSHF4*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.b;
        out[3] = &o.c;
        break;
    }
    case 34: {
        const auto& o = *static_cast<const DecodedSHL3_0*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Sa;
        out[2] = &o.Rb;
        break;
    }
    case 35: {
        const auto& o = *static_cast<const DecodedSHL3_1*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.b;
        break;
    }
    case 36: {
        const auto& o = *static_cast<const DecodedSHR3*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.b;
        break;
    }
    case 37: {
        const auto& o = *static_cast<const DecodedSGXT3*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.b;
        break;
    }
    case 38: {
        const auto& o = *static_cast<const DecodedBMSK3*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.b;
        break;
    }
    case 39: {
        const auto& o = *static_cast<const DecodedPLOP35_0*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Pp;
        out[2] = &o.Pq;
        out[3] = &o.Pr;
        out[4] = &o.uimm8;
        break;
    }
    case 40: {
        const auto& o = *static_cast<const DecodedPLOP35_1*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Pp;
        out[2] = &o.Pq;
        out[3] = &o.UPr;
        out[4] = &o.uimm8;
        break;
    }
    case 41: {
        const auto& o = *static_cast<const DecodedPLOP35_2*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Pp;
        out[2] = &o.b;
        out[3] = &o.Pr;
        out[4] = &o.uimm8;
        break;
    }
    case 42: {
        const auto& o = *static_cast<const DecodedPLOP35_3*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Pp;
        out[2] = &o.b;
        out[3] = &o.Rc;
        out[4] = &o.uimm8;
        break;
    }
    case 43: {
        const auto& o = *static_cast<const DecodedPLOP35_4*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Ra;
        out[2] = &o.b;
        out[3] = &o.Rc;
        out[4] = &o.uimm8;
        break;
    }
    case 44: {
        const auto& o = *static_cast<const DecodedPLOP37_0*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Pv;
        out[2] = &o.Pp;
        out[3] = &o.Pq;
        out[4] = &o.Pr;
        out[5] = &o.uimm8;
        out[6] = &o.vimm8;
        break;
    }
    case 45: {
        const auto& o = *static_cast<const DecodedPLOP37_1*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Pv;
        out[2] = &o.Pp;
        out[3] = &o.Pq;
        out[4] = &o.UPr;
        out[5] = &o.uimm8;
        out[6] = &o.vimm8;
        break;
    }
    case 46: {
        const auto& o = *static_cast<const DecodedPLOP37_2*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Pv;
        out[2] = &o.Pp;
        out[3] = &o.b;
        out[4] = &o.Pr;
        out[5] = &o.uimm8;
        out[6] = &o.vimm8;
        break;
    }
    case 47: {
        const auto& o = *static_cast<const DecodedPLOP37_3*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Pv;
        out[2] = &o.Pp;
        out[3] = &o.b;
        out[4] = &o.Rc;
        out[5] = &o.uimm8;
        out[6] = &o.vimm8;
        break;
    }
    case 48: {
        const auto& o = *static_cast<const DecodedPLOP37_4*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Pv;
        out[2] = &o.Ra;
        out[3] = &o.b;
        out[4] = &o.Rc;
        out[5] = &o.uimm8;
        out[6] = &o.vimm8;
        break;
    }
    case 49: {
        const auto& o = *static_cast<const DecodedFMUL3*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.b;
        break;
    }
    case 50: {
        const auto& o = *static_cast<const DecodedFADD3*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.c;
        break;
    }
    case 51: {
        const auto& o = *static_cast<const DecodedFHADD3*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.c;
        break;
    }
    case 52: {
        const auto& o = *static_cast<const DecodedFFMA4*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.b;
        out[3] = &o.c;
        break;
    }
    case 53: {
        const auto& o = *static_cast<const DecodedFHFMA4*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.b;
        out[3] = &o.c;
        break;
    }
    case 54: {
        const auto& o = *static_cast<const DecodedIMAD4*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.b;
        out[3] = &o.c;
        break;
    }
    case 55: {
        const auto& o = *static_cast<const DecodedIMAD5_0*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Pu;
        out[2] = &o.Ra;
        out[3] = &o.b;
        out[4] = &o.c;
        break;
    }
    case 56: {
        const auto& o = *static_cast<const DecodedIMAD5_1*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Sb;
        out[3] = &o.Rc;
        out[4] = &o.GetPseudoOpRIR;
        break;
    }
    case 57: {
        const auto& o = *static_cast<const DecodedIMAD5_2*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Rb;
        out[3] = &o.Sc;
        out[4] = &o.GetPseudoOpRRI;
        break;
    }
    case 58: {
        const auto& o = *static_cast<const DecodedIMAD5_3*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Rb;
        out[3] = &o.Rc;
        out[4] = &o.GetPseudoOpRRR;
        break;
    }
    case 59: {
        const auto& o = *static_cast<const DecodedIMAD5_4*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.b;
        out[3] = &o.c;
        out[4] = &o.Pp;
        break;
    }
    case 60: {
        const auto& o = *static_cast<const DecodedIMAD5_5*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Sb;
        out[3] = &o.Rc;
        out[4] = &o.GetPseudoOpRCR;
        break;
    }
    case 61: {
        const auto& o = *static_cast<const DecodedIMAD5_6*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Rb;
        out[3] = &o.Sc;
        out[4] = &o.GetPseudoOpRRC;
        break;
    }
    case 62: {
        const auto& o = *static_cast<const DecodedIMUL3*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.b;
        break;
    }
    case 63: {
        const auto& o = *static_cast<const DecodedIMAD6*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Pu;
        out[2] = &o.Ra;
        out[3] = &o.b;
        out[4] = &o.c;
        out[5] = &o.Pp;
        break;
    }
    case 64: {
        const auto& o = *static_cast<const DecodedIMUL4*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Pu;
        out[2] = &o.Ra;
        out[3] = &o.b;
        break;
    }
    case 65: {
        const auto& o = *static_cast<const DecodedIMUL4_0*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.b;
        out[3] = &o.c;
        break;
    }
    case 66: {
        const auto& o = *static_cast<const DecodedIDP4*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.b;
        out[3] = &o.Rc;
        break;
    }
    case 67: {
        const auto& o = *static_cast<const DecodedIDP4A4*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.b;
        out[3] = &o.Rc;
        break;
    }
    case 68: {
        const auto& o = *static_cast<const DecodedDMUL3*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.b;
        break;
    }
    case 69: {
        const auto& o = *static_cast<const DecodedDADD3*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.c;
        break;
    }
    case 70: {
        const auto& o = *static_cast<const DecodedDSETP5*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Pv;
        out[2] = &o.Ra;
        out[3] = &o.c;
        out[4] = &o.Pp;
        break;
    }
    case 71: {
        const auto& o = *static_cast<const DecodedDSETP3*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Ra;
        out[2] = &o.c;
        break;
    }
    case 72: {
        const auto& o = *static_cast<const DecodedDFMA4*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.b;
        out[3] = &o.c;
        break;
    }
    case 73: {
        const auto& o = *static_cast<const DecodedCLMAD4*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.b;
        out[3] = &o.c;
        break;
    }
    case 74: {
        const auto& o = *static_cast<const DecodedHADD23*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.c;
        break;
    }
    case 75: {
        const auto& o = *static_cast<const DecodedHFMA24*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.b;
        out[3] = &o.c;
        break;
    }
    case 76: {
        const auto& o = *static_cast<const DecodedHFMA25_0*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Sb;
        out[3] = &o.Sb1;
        out[4] = &o.Rc;
        break;
    }
    case 77: {
        const auto& o = *static_cast<const DecodedHFMA25_1*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.b;
        out[3] = &o.c;
        out[4] = &o.Pp;
        break;
    }
    case 78: {
        const auto& o = *static_cast<const DecodedHFMA25_2*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Rb;
        out[3] = &o.Sc;
        out[4] = &o.Sc1;
        break;
    }
    case 79: {
        const auto& o = *static_cast<const DecodedHMUL23*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.b;
        break;
    }
    case 80: {
        const auto& o = *static_cast<const DecodedHSET24_0*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.c;
        out[3] = &o.Pp;
        break;
    }
    case 81: {
        const auto& o = *static_cast<const DecodedHSET24_1*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Sc;
        out[3] = &o.Sc1;
        break;
    }
    case 82: {
        const auto& o = *static_cast<const DecodedHSET23*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.c;
        break;
    }
    case 83: {
        const auto& o = *static_cast<const DecodedHSETP25_0*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Pv;
        out[2] = &o.Ra;
        out[3] = &o.c;
        out[4] = &o.Pp;
        break;
    }
    case 84: {
        const auto& o = *static_cast<const DecodedHSETP25_1*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Pv;
        out[2] = &o.Ra;
        out[3] = &o.Sc;
        out[4] = &o.Sc1;
        break;
    }
    case 85: {
        const auto& o = *static_cast<const DecodedHSETP24*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Pv;
        out[2] = &o.Ra;
        out[3] = &o.c;
        break;
    }
    case 86: {
        const auto& o = *static_cast<const DecodedIADD4*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Pu;
        out[2] = &o.Ra;
        out[3] = &o.b;
        break;
    }
    case 87: {
        const auto& o = *static_cast<const DecodedIADD5*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Pu;
        out[2] = &o.Ra;
        out[3] = &o.b;
        out[4] = &o.Pp;
        break;
    }
    case 88: {
        const auto& o = *static_cast<const DecodedIADD5_0*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Pu;
        out[2] = &o.Ra;
        out[3] = &o.b;
        out[4] = &o.Rc;
        break;
    }
    case 89: {
        const auto& o = *static_cast<const DecodedVIADD3*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.b;
        break;
    }
    case 90: {
        const auto& o = *static_cast<const DecodedIMMA5*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Rb;
        out[3] = &o.Rc;
        out[4] = &o.UPp;
        break;
    }
    case 91: {
        const auto& o = *static_cast<const DecodedIMMA7*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Rb;
        out[3] = &o.Rc;
        out[4] = &o.UPp;
        out[5] = &o.Re;
        out[6] = &o.id;
        break;
    }
    case 92: {
        const auto& o = *static_cast<const DecodedI2I2*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.b;
        break;
    }
    case 93: {
        const auto& o = *static_cast<const DecodedI2IP4*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.b;
        out[3] = &o.Rc;
        break;
    }
    case 94: {
        const auto& o = *static_cast<const DecodedMOVM2*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        break;
    }
    case 95: {
        const auto& o = *static_cast<const DecodedHMMA7_0*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Rb;
        out[3] = &o.Rc;
        out[4] = &o.UPp;
        out[5] = &o.Re;
        out[6] = &o.id;
        break;
    }
    case 96: {
        const auto& o = *static_cast<const DecodedHMMA7_1*>(inst);
        out[0] = &o.indexURd;
        out[1] = &o.URd;
        out[2] = &o.Ra;
        out[3] = &o.Rb;
        out[4] = &o.indexURc;
        out[5] = &o.URc;
        out[6] = &o.UPp;
        break;
    }
    case 97: {
        const auto& o = *static_cast<const DecodedHMMA5*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Rb;
        out[3] = &o.Rc;
        out[4] = &o.UPp;
        break;
    }
    case 98: {
        const auto& o = *static_cast<const DecodedF2FP2*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.b;
        break;
    }
    case 99: {
        const auto& o = *static_cast<const DecodedF2FP3_0*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.b;
        break;
    }
    case 100: {
        const auto& o = *static_cast<const DecodedF2FP3_1*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.b;
        out[2] = &o.c;
        break;
    }
    case 101: {
        const auto& o = *static_cast<const DecodedF2FP4*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.b;
        out[3] = &o.c;
        break;
    }
    case 102: {
        const auto& o = *static_cast<const DecodedDMMA5*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Rb;
        out[3] = &o.Rc;
        out[4] = &o.UPp;
        break;
    }
    case 103: {
        const auto& o = *static_cast<const DecodedHMNMX24*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.b;
        out[3] = &o.Pp;
        break;
    }
    case 104: {
        const auto& o = *static_cast<const DecodedHMNMX26*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Pu;
        out[2] = &o.Pv;
        out[3] = &o.Ra;
        out[4] = &o.b;
        out[5] = &o.Pp;
        break;
    }
    case 105: {
        const auto& o = *static_cast<const DecodedF2IP4*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.b;
        out[3] = &o.c;
        break;
    }
    case 106: {
        const auto& o = *static_cast<const DecodedI2FP2*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.b;
        break;
    }
    case 107: {
        const auto& o = *static_cast<const DecodedVIMNMX4*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.b;
        out[3] = &o.Pp;
        break;
    }
    case 108: {
        const auto& o = *static_cast<const DecodedQMMA5*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Rb;
        out[3] = &o.Rc;
        out[4] = &o.UPp;
        break;
    }
    case 109: {
        const auto& o = *static_cast<const DecodedQMMA7*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Rb;
        out[3] = &o.Rc;
        out[4] = &o.UPp;
        out[5] = &o.Re;
        out[6] = &o.sparseId;
        break;
    }
    case 110: {
        const auto& o = *static_cast<const DecodedR2UR3*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.URd;
        out[2] = &o.Ra;
        break;
    }
    case 111: {
        const auto& o = *static_cast<const DecodedFLO3*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Pu;
        out[2] = &o.b;
        break;
    }
    case 112: {
        const auto& o = *static_cast<const DecodedBREV2*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.b;
        break;
    }
    case 113: {
        const auto& o = *static_cast<const DecodedFCHK3*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Ra;
        out[2] = &o.b;
        break;
    }
    case 114: {
        const auto& o = *static_cast<const DecodedF2F2*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.b;
        break;
    }
    case 115: {
        const auto& o = *static_cast<const DecodedF2I2*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.b;
        break;
    }
    case 116: {
        const auto& o = *static_cast<const DecodedI2F2*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.b;
        break;
    }
    case 117: {
        const auto& o = *static_cast<const DecodedFRND2*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.b;
        break;
    }
    case 118: {
        const auto& o = *static_cast<const DecodedMUFU2*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.b;
        break;
    }
    case 119: {
        const auto& o = *static_cast<const DecodedPOPC2*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.b;
        break;
    }
    case 120: {
        const auto& o = *static_cast<const DecodedB2R2_0*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Pu;
        break;
    }
    case 121: {
        const auto& o = *static_cast<const DecodedB2R2_1*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.barname;
        break;
    }
    case 122: {
        const auto& o = *static_cast<const DecodedB2R1*>(inst);
        out[0] = &o.Rd;
        break;
    }
    case 123: {
        const auto& o = *static_cast<const DecodedBAR2*>(inst);
        out[0] = &o.b;
        out[1] = &o.c;
        break;
    }
    case 124: {
        const auto& o = *static_cast<const DecodedBAR3*>(inst);
        out[0] = &o.b;
        out[1] = &o.c;
        out[2] = &o.Pp;
        break;
    }
    case 125: {
        const auto& o = *static_cast<const DecodedR2B2*>(inst);
        out[0] = &o.barname;
        out[1] = &o.Rb;
        break;
    }
    case 126: {
        const auto& o = *static_cast<const DecodedSETCTAID1*>(inst);
        out[0] = &o.Ra;
        break;
    }
    case 127: {
        const auto& o = *static_cast<const DecodedALD4*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.srcAttr;
        out[2] = &o.Ra;
        out[3] = &o.Rb;
        break;
    }
    case 128: {
        const auto& o = *static_cast<const DecodedALD5*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.srcAttr;
        out[2] = &o.a;
        out[3] = &o.off;
        out[4] = &o.Rb;
        break;
    }
    case 129: {
        const auto& o = *static_cast<const DecodedAST4*>(inst);
        out[0] = &o.srcAttr;
        out[1] = &o.Ra;
        out[2] = &o.Rb;
        out[3] = &o.Rc;
        break;
    }
    case 130: {
        const auto& o = *static_cast<const DecodedAST5*>(inst);
        out[0] = &o.srcAttr;
        out[1] = &o.a;
        out[2] = &o.off;
        out[3] = &o.Rb;
        out[4] = &o.Rc;
        break;
    }
    case 131: {
        const auto& o = *static_cast<const DecodedOUT3*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.b;
        break;
    }
    case 132: {
        const auto& o = *static_cast<const DecodedOUT1*>(inst);
        out[0] = &o.Ra;
        break;
    }
    case 133: {
        const auto& o = *static_cast<const DecodedIPA4*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Pu;
        out[2] = &o.srcAttr;
        out[3] = &o.attr;
        break;
    }
    case 134: {
        const auto& o = *static_cast<const DecodedIPA5_0*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Pu;
        out[2] = &o.srcAttr;
        out[3] = &o.URa;
        out[4] = &o.URa_offset;
        break;
    }
    case 135: {
        const auto& o = *static_cast<const DecodedIPA5_1*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Pu;
        out[2] = &o.srcAttr;
        out[3] = &o.attr;
        out[4] = &o.b;
        break;
    }
    case 137: {
        const auto& o = *static_cast<const DecodedCALL3*>(inst);
        out[0] = &o.Pp;
        out[1] = &o.a;
        out[2] = &o.off;
        break;
    }
    case 138: {
        const auto& o = *static_cast<const DecodedCALL2_0*>(inst);
        out[0] = &o.Pp;
        out[1] = &o.Sa;
        break;
    }
    case 139: {
        const auto& o = *static_cast<const DecodedCALL2_1*>(inst);
        out[0] = &o.Pp;
        out[1] = &o.a;
        break;
    }
    case 140: {
        const auto& o = *static_cast<const DecodedWARPSYNC2_0*>(inst);
        out[0] = &o.Pp;
        out[1] = &o.Ra;
        break;
    }
    case 141: {
        const auto& o = *static_cast<const DecodedWARPSYNC2_1*>(inst);
        out[0] = &o.Pp;
        out[1] = &o.sImm;
        break;
    }
    case 142: {
        const auto& o = *static_cast<const DecodedWARPSYNC3*>(inst);
        out[0] = &o.Pp;
        out[1] = &o.Ra;
        out[2] = &o.sImm;
        break;
    }
    case 143: {
        const auto& o = *static_cast<const DecodedLEPC1*>(inst);
        out[0] = &o.Rd;
        break;
    }
    case 144: {
        const auto& o = *static_cast<const DecodedRPCMOV2_0*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.RpcN;
        break;
    }
    case 145: {
        const auto& o = *static_cast<const DecodedRPCMOV2_1*>(inst);
        out[0] = &o.Rpc;
        out[1] = &o.b;
        break;
    }
    case 146: {
        const auto& o = *static_cast<const DecodedRPCMOV2_2*>(inst);
        out[0] = &o.RpcN;
        out[1] = &o.b;
        break;
    }
    case 147: {
        const auto& o = *static_cast<const DecodedBMOV2_0*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.cbu_state;
        break;
    }
    case 148: {
        const auto& o = *static_cast<const DecodedBMOV2_1*>(inst);
        out[0] = &o.atexit_pc;
        out[1] = &o.b;
        break;
    }
    case 149: {
        const auto& o = *static_cast<const DecodedBMOV2_2*>(inst);
        out[0] = &o.barReg;
        out[1] = &o.Ba;
        break;
    }
    case 150: {
        const auto& o = *static_cast<const DecodedBMOV2_3*>(inst);
        out[0] = &o.barReg;
        out[1] = &o.cbu_state;
        break;
    }
    case 151: {
        const auto& o = *static_cast<const DecodedBMOV2_4*>(inst);
        out[0] = &o.cbu_state;
        out[1] = &o.b;
        break;
    }
    case 152: {
        const auto& o = *static_cast<const DecodedBMOV2_5*>(inst);
        out[0] = &o.cbu_state;
        out[1] = &o.barReg;
        break;
    }
    case 153: {
        const auto& o = *static_cast<const DecodedNANOTRAP2*>(inst);
        out[0] = &o.Pp;
        out[1] = &o.b;
        break;
    }
    case 154: {
        const auto& o = *static_cast<const DecodedNANOSLEEP2*>(inst);
        out[0] = &o.Pp;
        out[1] = &o.b;
        break;
    }
    case 155: {
        const auto& o = *static_cast<const DecodedTEX9*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd2;
        out[2] = &o.Rd;
        out[3] = &o.Ra;
        out[4] = &o.Rb;
        out[5] = &o.URc;
        out[6] = &o.URe;
        out[7] = &o.paramA;
        out[8] = &o.wmsk;
        break;
    }
    case 156: {
        const auto& o = *static_cast<const DecodedTEX9_0*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd2;
        out[2] = &o.Rd;
        out[3] = &o.Ra;
        out[4] = &o.Rb;
        out[5] = &o.bank5;
        out[6] = &o.tsPtrIdx;
        out[7] = &o.paramA;
        out[8] = &o.wmsk;
        break;
    }
    case 157: {
        const auto& o = *static_cast<const DecodedTEX9_1*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd2;
        out[2] = &o.Rd;
        out[3] = &o.Ra;
        out[4] = &o.Rb;
        out[5] = &o.URc;
        out[6] = &o.tid8;
        out[7] = &o.paramA;
        out[8] = &o.wmsk;
        break;
    }
    case 158: {
        const auto& o = *static_cast<const DecodedTMML6*>(inst);
        out[0] = &o.Rd2;
        out[1] = &o.Rd;
        out[2] = &o.Ra;
        out[3] = &o.Rb;
        out[4] = &o.paramA;
        out[5] = &o.wmsk;
        break;
    }
    case 159: {
        const auto& o = *static_cast<const DecodedTXQ5*>(inst);
        out[0] = &o.Rd2;
        out[1] = &o.Rd;
        out[2] = &o.Ra;
        out[3] = &o.query;
        out[4] = &o.wmsk;
        break;
    }
    case 160: {
        const auto& o = *static_cast<const DecodedLDG5*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd;
        out[2] = &o.Ra;
        out[3] = &o.Ra_offset;
        out[4] = &o.Pnz;
        break;
    }
    case 161: {
        const auto& o = *static_cast<const DecodedST3*>(inst);
        out[0] = &o.Ra;
        out[1] = &o.Ra_offset;
        out[2] = &o.Rb;
        break;
    }
    case 162: {
        const auto& o = *static_cast<const DecodedSTG3*>(inst);
        out[0] = &o.Ra;
        out[1] = &o.Ra_offset;
        out[2] = &o.Rb;
        break;
    }
    case 163: {
        const auto& o = *static_cast<const DecodedSTL3*>(inst);
        out[0] = &o.Ra;
        out[1] = &o.Ra_offset;
        out[2] = &o.Rb;
        break;
    }
    case 164: {
        const auto& o = *static_cast<const DecodedSTS3*>(inst);
        out[0] = &o.Ra;
        out[1] = &o.Ra_offset;
        out[2] = &o.Rb;
        break;
    }
    case 165: {
        const auto& o = *static_cast<const DecodedSHFL5*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd;
        out[2] = &o.Ra;
        out[3] = &o.b;
        out[4] = &o.c;
        break;
    }
    case 166: {
        const auto& o = *static_cast<const DecodedATOM6_0*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd;
        out[2] = &o.Ra;
        out[3] = &o.Ra_URc;
        out[4] = &o.Ra_offset;
        out[5] = &o.wr_early;
        break;
    }
    case 167: {
        const auto& o = *static_cast<const DecodedATOM6_1*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd;
        out[2] = &o.Ra;
        out[3] = &o.Ra_offset;
        out[4] = &o.Rb;
        out[5] = &o.wr_early;
        break;
    }
    case 168: {
        const auto& o = *static_cast<const DecodedATOM7_0*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd;
        out[2] = &o.Ra;
        out[3] = &o.Ra_URc;
        out[4] = &o.Ra_offset;
        out[5] = &o.Rb;
        out[6] = &o.wr_early;
        break;
    }
    case 169: {
        const auto& o = *static_cast<const DecodedATOM7_1*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd;
        out[2] = &o.Ra;
        out[3] = &o.Ra_offset;
        out[4] = &o.Rb;
        out[5] = &o.Rc;
        out[6] = &o.wr_early;
        break;
    }
    case 170: {
        const auto& o = *static_cast<const DecodedATOMS4_0*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Ra_URc;
        out[3] = &o.Ra_offset;
        break;
    }
    case 171: {
        const auto& o = *static_cast<const DecodedATOMS4_1*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Ra_offset;
        out[3] = &o.Rb;
        break;
    }
    case 172: {
        const auto& o = *static_cast<const DecodedREDS3*>(inst);
        out[0] = &o.Ra;
        out[1] = &o.Ra_offset;
        out[2] = &o.Rb;
        break;
    }
    case 173: {
        const auto& o = *static_cast<const DecodedATOMS5_0*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Ra;
        out[2] = &o.Ra_offset;
        out[3] = &o.Rb;
        out[4] = &o.Rc;
        break;
    }
    case 174: {
        const auto& o = *static_cast<const DecodedATOMS5_1*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Ra_URc;
        out[3] = &o.Ra_offset;
        out[4] = &o.Rb;
        break;
    }
    case 175: {
        const auto& o = *static_cast<const DecodedATOMS5_2*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Ra_offset;
        out[3] = &o.Rb;
        out[4] = &o.Rc;
        break;
    }
    case 177: {
        const auto& o = *static_cast<const DecodedCCTLT1*>(inst);
        out[0] = &o.b;
        break;
    }
    case 178: {
        const auto& o = *static_cast<const DecodedSUATOM6*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd;
        out[2] = &o.Ra;
        out[3] = &o.Rb;
        out[4] = &o.c;
        out[5] = &o.URe;
        break;
    }
    case 179: {
        const auto& o = *static_cast<const DecodedSUATOM6_0*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd;
        out[2] = &o.Ra;
        out[3] = &o.Rb;
        out[4] = &o.bank5;
        out[5] = &o.tsPtrIdx;
        break;
    }
    case 180: {
        const auto& o = *static_cast<const DecodedSUATOM6_1*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd;
        out[2] = &o.Ra;
        out[3] = &o.Rb;
        out[4] = &o.URc;
        out[5] = &o.tid8;
        break;
    }
    case 181: {
        const auto& o = *static_cast<const DecodedSURED4*>(inst);
        out[0] = &o.Ra;
        out[1] = &o.Rb;
        out[2] = &o.c;
        out[3] = &o.URe;
        break;
    }
    case 182: {
        const auto& o = *static_cast<const DecodedSURED4_0*>(inst);
        out[0] = &o.Ra;
        out[1] = &o.Rb;
        out[2] = &o.bank5;
        out[3] = &o.tsPtrIdx;
        break;
    }
    case 183: {
        const auto& o = *static_cast<const DecodedSURED4_1*>(inst);
        out[0] = &o.Ra;
        out[1] = &o.Rb;
        out[2] = &o.URc;
        out[3] = &o.tid8;
        break;
    }
    case 184: {
        const auto& o = *static_cast<const DecodedMATCH3*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd;
        out[2] = &o.Ra;
        break;
    }
    case 185: {
        const auto& o = *static_cast<const DecodedMATCH2*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        break;
    }
    case 186: {
        const auto& o = *static_cast<const DecodedATOMG5*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd;
        out[2] = &o.Ra;
        out[3] = &o.Ra_offset;
        out[4] = &o.Rb;
        break;
    }
    case 188: {
        const auto& o = *static_cast<const DecodedATOMG6_0*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd;
        out[2] = &o.Ra;
        out[3] = &o.Ra_URc;
        out[4] = &o.Ra_offset;
        out[5] = &o.Rb;
        break;
    }
    case 189: {
        const auto& o = *static_cast<const DecodedATOMG6_1*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd;
        out[2] = &o.Ra;
        out[3] = &o.Ra_offset;
        out[4] = &o.Rb;
        out[5] = &o.Rc;
        break;
    }
    case 190: {
        const auto& o = *static_cast<const DecodedQSPC3_0*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Ra;
        out[2] = &o.Ra_offset;
        break;
    }
    case 191: {
        const auto& o = *static_cast<const DecodedQSPC3_1*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Ra_offset;
        break;
    }
    case 192: {
        const auto& o = *static_cast<const DecodedQSPC4_0*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd;
        out[2] = &o.Ra;
        out[3] = &o.Ra_offset;
        break;
    }
    case 193: {
        const auto& o = *static_cast<const DecodedQSPC4_1*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Ra;
        out[2] = &o.Ra_URb;
        out[3] = &o.Ra_offset;
        break;
    }
    case 194: {
        const auto& o = *static_cast<const DecodedQSPC4_2*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Ra_URb;
        out[3] = &o.Ra_offset;
        break;
    }
    case 195: {
        const auto& o = *static_cast<const DecodedGETLMEMBASE1*>(inst);
        out[0] = &o.Rd;
        break;
    }
    case 196: {
        const auto& o = *static_cast<const DecodedSETLMEMBASE1*>(inst);
        out[0] = &o.Ra;
        break;
    }
    case 197: {
        const auto& o = *static_cast<const DecodedREDUX2*>(inst);
        out[0] = &o.URd;
        out[1] = &o.Ra;
        break;
    }
    case 200: {
        const auto& o = *static_cast<const DecodedTTUST4*>(inst);
        out[0] = &o.ttuAddr;
        out[1] = &o.ImmU16;
        out[2] = &o.Rb;
        out[3] = &o.Rc;
        break;
    }
    case 201: {
        const auto& o = *static_cast<const DecodedTTUCLOSE1*>(inst);
        out[0] = &o.Pu;
        break;
    }
    case 202: {
        const auto& o = *static_cast<const DecodedTTULD5*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd2;
        out[2] = &o.Rd;
        out[3] = &o.ttuAddr;
        out[4] = &o.ImmU16;
        break;
    }
    case 205: {
        const auto& o = *static_cast<const DecodedFADD32I3*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Sc;
        break;
    }
    case 206: {
        const auto& o = *static_cast<const DecodedHADD24_0*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Sb;
        out[3] = &o.Sc;
        break;
    }
    case 207: {
        const auto& o = *static_cast<const DecodedHADD24_1*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Sc;
        out[3] = &o.Sc1;
        break;
    }
    case 208: {
        const auto& o = *static_cast<const DecodedHADD2_32I4*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Sc;
        out[3] = &o.Sc1;
        break;
    }
    case 209: {
        const auto& o = *static_cast<const DecodedHFMA26_0*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Sb;
        out[3] = &o.Sb1;
        out[4] = &o.Rc;
        out[5] = &o.Pp;
        break;
    }
    case 210: {
        const auto& o = *static_cast<const DecodedHFMA26_1*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Rb;
        out[3] = &o.Sc;
        out[4] = &o.Sc1;
        out[5] = &o.Pp;
        break;
    }
    case 211: {
        const auto& o = *static_cast<const DecodedHSET25*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Sc;
        out[3] = &o.Sc1;
        out[4] = &o.Pp;
        break;
    }
    case 212: {
        const auto& o = *static_cast<const DecodedHSETP26*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Pv;
        out[2] = &o.Ra;
        out[3] = &o.Sc;
        out[4] = &o.Sc1;
        out[5] = &o.Pp;
        break;
    }
    case 213: {
        const auto& o = *static_cast<const DecodedQMMA8*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Rb;
        out[3] = &o.Rc;
        out[4] = &o.UPp;
        out[5] = &o.Re;
        out[6] = &o.Rh;
        out[7] = &o.URi;
        break;
    }
    case 214: {
        const auto& o = *static_cast<const DecodedQMMA9*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Rb;
        out[3] = &o.Rc;
        out[4] = &o.UPp;
        out[5] = &o.Re;
        out[6] = &o.Rh;
        out[7] = &o.URi;
        out[8] = &o.sparseId;
        break;
    }
    case 215: {
        const auto& o = *static_cast<const DecodedMXQMMA8*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Rb;
        out[3] = &o.Rc;
        out[4] = &o.UPp;
        out[5] = &o.Re;
        out[6] = &o.Rh;
        out[7] = &o.URi;
        break;
    }
    case 216: {
        const auto& o = *static_cast<const DecodedOMMA8*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Rb;
        out[3] = &o.Rc;
        out[4] = &o.UPp;
        out[5] = &o.Re;
        out[6] = &o.Rh;
        out[7] = &o.URi;
        break;
    }
    case 217: {
        const auto& o = *static_cast<const DecodedOMMA9*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Rb;
        out[3] = &o.Rc;
        out[4] = &o.UPp;
        out[5] = &o.Re;
        out[6] = &o.Rh;
        out[7] = &o.URi;
        out[8] = &o.sparseId;
        break;
    }
    case 218: {
        const auto& o = *static_cast<const DecodedMOV64IUR2*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.b;
        break;
    }
    case 220: {
        const auto& o = *static_cast<const DecodedPMTRIG2*>(inst);
        out[0] = &o.Pp;
        out[1] = &o.imm;
        break;
    }
    case 221: {
        const auto& o = *static_cast<const DecodedMOV32I3*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Sb;
        out[2] = &o.PixMaskU04;
        break;
    }
    case 222: {
        const auto& o = *static_cast<const DecodedP2R2*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Pr;
        break;
    }
    case 223: {
        const auto& o = *static_cast<const DecodedCS2R2*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.SRa;
        break;
    }
    case 224: {
        const auto& o = *static_cast<const DecodedVOTE3*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Pu;
        out[2] = &o.Pp;
        break;
    }
    case 225: {
        const auto& o = *static_cast<const DecodedCSMTEST1*>(inst);
        out[0] = &o.Sa;
        break;
    }
    case 226: {
        const auto& o = *static_cast<const DecodedCSMTEST4*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Pv;
        out[2] = &o.Sa;
        out[3] = &o.Pp;
        break;
    }
    case 227: {
        const auto& o = *static_cast<const DecodedCSMTEST2*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Sa;
        break;
    }
    case 228: {
        const auto& o = *static_cast<const DecodedVOTE_VTG1*>(inst);
        out[0] = &o.Sa;
        break;
    }
    case 229: {
        const auto& o = *static_cast<const DecodedVOTE_VTG4*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Pv;
        out[2] = &o.Sa;
        out[3] = &o.Pp;
        break;
    }
    case 230: {
        const auto& o = *static_cast<const DecodedVOTE_VTG2*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Sa;
        break;
    }
    case 231: {
        const auto& o = *static_cast<const DecodedISCADD32I5*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Pu;
        out[2] = &o.Ra;
        out[3] = &o.Sb;
        out[4] = &o.scaleU5;
        break;
    }
    case 232: {
        const auto& o = *static_cast<const DecodedLOP32I5*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd;
        out[2] = &o.Ra;
        out[3] = &o.Sb;
        out[4] = &o.Pp;
        break;
    }
    case 233: {
        const auto& o = *static_cast<const DecodedLOP32I4*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd;
        out[2] = &o.Ra;
        out[3] = &o.Sb;
        break;
    }
    case 234: {
        const auto& o = *static_cast<const DecodedPLOP34_0*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Pp;
        out[2] = &o.Pq;
        out[3] = &o.Pr;
        break;
    }
    case 235: {
        const auto& o = *static_cast<const DecodedPLOP34_1*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Pp;
        out[2] = &o.Pq;
        out[3] = &o.UPr;
        break;
    }
    case 236: {
        const auto& o = *static_cast<const DecodedPSETP5_0*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Pv;
        out[2] = &o.Pp;
        out[3] = &o.Pq;
        out[4] = &o.Pr;
        break;
    }
    case 237: {
        const auto& o = *static_cast<const DecodedPSETP5_1*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Pv;
        out[2] = &o.Pp;
        out[3] = &o.Pq;
        out[4] = &o.UPr;
        break;
    }
    case 238: {
        const auto& o = *static_cast<const DecodedPSETP3*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Pp;
        out[2] = &o.Pq;
        break;
    }
    case 239: {
        const auto& o = *static_cast<const DecodedFMUL32I3*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Sb;
        break;
    }
    case 240: {
        const auto& o = *static_cast<const DecodedFSWZADD4*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Rc;
        out[3] = &o.npCtrl;
        break;
    }
    case 241: {
        const auto& o = *static_cast<const DecodedFFMA32I4*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Sb;
        out[3] = &o.Rc;
        break;
    }
    case 242: {
        const auto& o = *static_cast<const DecodedIMUL32I3*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Sb;
        break;
    }
    case 243: {
        const auto& o = *static_cast<const DecodedIMUL32I4*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Pu;
        out[2] = &o.Ra;
        out[3] = &o.Sb;
        break;
    }
    case 246: {
        const auto& o = *static_cast<const DecodedELECT3_0*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.URd;
        out[2] = &o.Pp;
        break;
    }
    case 247: {
        const auto& o = *static_cast<const DecodedELECT3_1*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.URd;
        out[2] = &o.URa;
        break;
    }
    case 248: {
        const auto& o = *static_cast<const DecodedHFMA2_32I5*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Sb;
        out[3] = &o.Sb1;
        out[4] = &o.Rc;
        break;
    }
    case 249: {
        const auto& o = *static_cast<const DecodedHMUL24*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Sb;
        out[3] = &o.Sb1;
        break;
    }
    case 250: {
        const auto& o = *static_cast<const DecodedHMUL2_32I4*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Sb;
        out[3] = &o.Sb1;
        break;
    }
    case 251: {
        const auto& o = *static_cast<const DecodedIADD32I4*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Pu;
        out[2] = &o.Ra;
        out[3] = &o.Sb;
        break;
    }
    case 252: {
        const auto& o = *static_cast<const DecodedIADD32I5*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Pu;
        out[2] = &o.Ra;
        out[3] = &o.Sb;
        out[4] = &o.Pp;
        break;
    }
    case 253: {
        const auto& o = *static_cast<const DecodedLDSM3*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Ra_offset;
        break;
    }
    case 254: {
        const auto& o = *static_cast<const DecodedHMNMX25*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Sb;
        out[3] = &o.Sb1;
        out[4] = &o.Pp;
        break;
    }
    case 255: {
        const auto& o = *static_cast<const DecodedHMNMX27*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Pu;
        out[2] = &o.Pv;
        out[3] = &o.Ra;
        out[4] = &o.Sb;
        out[5] = &o.Sb1;
        out[6] = &o.Pp;
        break;
    }
    case 256: {
        const auto& o = *static_cast<const DecodedSTSM3*>(inst);
        out[0] = &o.Ra;
        out[1] = &o.Ra_offset;
        out[2] = &o.Rb;
        break;
    }
    case 257: {
        const auto& o = *static_cast<const DecodedUVIRTCOUNT2_0*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.Sa;
        break;
    }
    case 258: {
        const auto& o = *static_cast<const DecodedUVIRTCOUNT2_1*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URa;
        break;
    }
    case 260: {
        const auto& o = *static_cast<const DecodedUMOV3*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.b;
        break;
    }
    case 261: {
        const auto& o = *static_cast<const DecodedVOTEU3*>(inst);
        out[0] = &o.URd;
        out[1] = &o.UPu;
        out[2] = &o.Pp;
        break;
    }
    case 262: {
        const auto& o = *static_cast<const DecodedUPLOP35*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.UPu;
        out[2] = &o.UPp;
        out[3] = &o.UPq;
        out[4] = &o.UPr;
        break;
    }
    case 263: {
        const auto& o = *static_cast<const DecodedUPLOP36_0*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.UPu;
        out[2] = &o.UPp;
        out[3] = &o.UPq;
        out[4] = &o.UPr;
        out[5] = &o.uimm8;
        break;
    }
    case 264: {
        const auto& o = *static_cast<const DecodedUPLOP36_1*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.UPu;
        out[2] = &o.UPp;
        out[3] = &o.URb;
        out[4] = &o.UPr;
        out[5] = &o.uimm8;
        break;
    }
    case 265: {
        const auto& o = *static_cast<const DecodedUPLOP36_2*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.UPu;
        out[2] = &o.UPp;
        out[3] = &o.URb;
        out[4] = &o.URc;
        out[5] = &o.uimm8;
        break;
    }
    case 266: {
        const auto& o = *static_cast<const DecodedUPLOP36_3*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.UPu;
        out[2] = &o.URa;
        out[3] = &o.URb;
        out[4] = &o.URc;
        out[5] = &o.uimm8;
        break;
    }
    case 267: {
        const auto& o = *static_cast<const DecodedUPLOP38_0*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.UPu;
        out[2] = &o.UPv;
        out[3] = &o.UPp;
        out[4] = &o.UPq;
        out[5] = &o.UPr;
        out[6] = &o.uimm8;
        out[7] = &o.vimm8;
        break;
    }
    case 268: {
        const auto& o = *static_cast<const DecodedUPLOP38_1*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.UPu;
        out[2] = &o.UPv;
        out[3] = &o.UPp;
        out[4] = &o.URb;
        out[5] = &o.UPr;
        out[6] = &o.uimm8;
        out[7] = &o.vimm8;
        break;
    }
    case 269: {
        const auto& o = *static_cast<const DecodedUPLOP38_2*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.UPu;
        out[2] = &o.UPv;
        out[3] = &o.UPp;
        out[4] = &o.URb;
        out[5] = &o.URc;
        out[6] = &o.uimm8;
        out[7] = &o.vimm8;
        break;
    }
    case 270: {
        const auto& o = *static_cast<const DecodedUPLOP38_3*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.UPu;
        out[2] = &o.UPv;
        out[3] = &o.URa;
        out[4] = &o.URb;
        out[5] = &o.URc;
        out[6] = &o.uimm8;
        out[7] = &o.vimm8;
        break;
    }
    case 271: {
        const auto& o = *static_cast<const DecodedUPSETP6*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.UPu;
        out[2] = &o.UPv;
        out[3] = &o.UPp;
        out[4] = &o.UPq;
        out[5] = &o.UPr;
        break;
    }
    case 272: {
        const auto& o = *static_cast<const DecodedUPSETP4*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.UPu;
        out[2] = &o.UPp;
        out[3] = &o.UPq;
        break;
    }
    case 273: {
        const auto& o = *static_cast<const DecodedCS2UR3*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.SRa;
        break;
    }
    case 275: {
        const auto& o = *static_cast<const DecodedS2R2*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.SRa;
        break;
    }
    case 276: {
        const auto& o = *static_cast<const DecodedDEPBAR3_0*>(inst);
        out[0] = &o.sbidx;
        out[1] = &o.URb;
        out[2] = &o.scoreboard_list;
        break;
    }
    case 277: {
        const auto& o = *static_cast<const DecodedDEPBAR3_1*>(inst);
        out[0] = &o.sbidx;
        out[1] = &o.cnt;
        out[2] = &o.scoreboard_list;
        break;
    }
    case 278: {
        const auto& o = *static_cast<const DecodedDEPBAR1*>(inst);
        out[0] = &o.scoreboard_list;
        break;
    }
    case 280: {
        const auto& o = *static_cast<const DecodedENDCOLLECTIVE1*>(inst);
        out[0] = &o.Pp;
        break;
    }
    case 281: {
        const auto& o = *static_cast<const DecodedAL2P3*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Ra_offset;
        break;
    }
    case 282: {
        const auto& o = *static_cast<const DecodedISBERD3*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Ra_offset;
        break;
    }
    case 283: {
        const auto& o = *static_cast<const DecodedPIXLD2*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Pu;
        break;
    }
    case 284: {
        const auto& o = *static_cast<const DecodedISBEWR3*>(inst);
        out[0] = &o.Ra;
        out[1] = &o.Ra_offset;
        out[2] = &o.Rb;
        break;
    }
    case 285: {
        const auto& o = *static_cast<const DecodedBSYNC2*>(inst);
        out[0] = &o.Pp;
        out[1] = &o.barReg;
        break;
    }
    case 286: {
        const auto& o = *static_cast<const DecodedBREAK2*>(inst);
        out[0] = &o.Pp;
        out[1] = &o.barReg;
        break;
    }
    case 287: {
        const auto& o = *static_cast<const DecodedBSSY3*>(inst);
        out[0] = &o.Pp;
        out[1] = &o.barReg;
        out[2] = &o.Sa;
        break;
    }
    case 288: {
        const auto& o = *static_cast<const DecodedYIELD1*>(inst);
        out[0] = &o.Pp;
        break;
    }
    case 289: {
        const auto& o = *static_cast<const DecodedBRA2*>(inst);
        out[0] = &o.Pp;
        out[1] = &o.sImm;
        break;
    }
    case 290: {
        const auto& o = *static_cast<const DecodedWARPSYNC1*>(inst);
        out[0] = &o.Pp;
        break;
    }
    case 291: {
        const auto& o = *static_cast<const DecodedBRX3*>(inst);
        out[0] = &o.Pp;
        out[1] = &o.Ra;
        out[2] = &o.Ra_offset;
        break;
    }
    case 292: {
        const auto& o = *static_cast<const DecodedJMP2*>(inst);
        out[0] = &o.Pp;
        out[1] = &o.Sa;
        break;
    }
    case 293: {
        const auto& o = *static_cast<const DecodedJMX3*>(inst);
        out[0] = &o.Pp;
        out[1] = &o.Ra;
        out[2] = &o.Ra_offset;
        break;
    }
    case 294: {
        const auto& o = *static_cast<const DecodedEXIT1*>(inst);
        out[0] = &o.Pp;
        break;
    }
    case 295: {
        const auto& o = *static_cast<const DecodedLEPC2*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.sImm58;
        break;
    }
    case 297: {
        const auto& o = *static_cast<const DecodedRET3*>(inst);
        out[0] = &o.Pp;
        out[1] = &o.a;
        out[2] = &o.off;
        break;
    }
    case 298: {
        const auto& o = *static_cast<const DecodedRET2*>(inst);
        out[0] = &o.Pp;
        out[1] = &o.a;
        break;
    }
    case 299: {
        const auto& o = *static_cast<const DecodedIDE1*>(inst);
        out[0] = &o.Sb;
        break;
    }
    case 300: {
        const auto& o = *static_cast<const DecodedKILL1*>(inst);
        out[0] = &o.Pp;
        break;
    }
    case 301: {
        const auto& o = *static_cast<const DecodedBPT1*>(inst);
        out[0] = &o.Sb;
        break;
    }
    case 302: {
        const auto& o = *static_cast<const DecodedNANOSLEEP1*>(inst);
        out[0] = &o.Pp;
        break;
    }
    case 303: {
        const auto& o = *static_cast<const DecodedLD4*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Ra_offset;
        out[3] = &o.Pnz;
        break;
    }
    case 304: {
        const auto& o = *static_cast<const DecodedLDL3*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Ra_offset;
        break;
    }
    case 305: {
        const auto& o = *static_cast<const DecodedLDS3*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Ra_offset;
        break;
    }
    case 306: {
        const auto& o = *static_cast<const DecodedREDG3*>(inst);
        out[0] = &o.Ra;
        out[1] = &o.Ra_offset;
        out[2] = &o.Rb;
        break;
    }
    case 307: {
        const auto& o = *static_cast<const DecodedCCTL2_0*>(inst);
        out[0] = &o.Ra;
        out[1] = &o.Ra_URb;
        break;
    }
    case 308: {
        const auto& o = *static_cast<const DecodedCCTL2_1*>(inst);
        out[0] = &o.a;
        out[1] = &o.off;
        break;
    }
    case 309: {
        const auto& o = *static_cast<const DecodedCCTL3_0*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Ra;
        out[2] = &o.Ra_URb;
        break;
    }
    case 310: {
        const auto& o = *static_cast<const DecodedCCTL3_1*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Ra;
        out[2] = &o.Ra_offset;
        break;
    }
    case 311: {
        const auto& o = *static_cast<const DecodedCCTL3_2*>(inst);
        out[0] = &o.Ra;
        out[1] = &o.Ra_URb;
        out[2] = &o.sector_count;
        break;
    }
    case 312: {
        const auto& o = *static_cast<const DecodedCCTL3_3*>(inst);
        out[0] = &o.Ra;
        out[1] = &o.Ra_offset;
        out[2] = &o.sector_count;
        break;
    }
    case 314: {
        const auto& o = *static_cast<const DecodedCCTLL2_0*>(inst);
        out[0] = &o.Ra;
        out[1] = &o.Ra_URb;
        break;
    }
    case 315: {
        const auto& o = *static_cast<const DecodedCCTLL2_1*>(inst);
        out[0] = &o.Ra;
        out[1] = &o.Ra_offset;
        break;
    }
    case 317: {
        const auto& o = *static_cast<const DecodedSULD5*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd;
        out[2] = &o.Ra;
        out[3] = &o.c;
        out[4] = &o.URe;
        break;
    }
    case 318: {
        const auto& o = *static_cast<const DecodedSULD5_0*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd;
        out[2] = &o.Ra;
        out[3] = &o.bank5;
        out[4] = &o.tsPtrIdx;
        break;
    }
    case 319: {
        const auto& o = *static_cast<const DecodedSULD5_1*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd;
        out[2] = &o.Ra;
        out[3] = &o.URc;
        out[4] = &o.tid8;
        break;
    }
    case 320: {
        const auto& o = *static_cast<const DecodedSUST4*>(inst);
        out[0] = &o.Ra;
        out[1] = &o.Rb;
        out[2] = &o.c;
        out[3] = &o.URe;
        break;
    }
    case 321: {
        const auto& o = *static_cast<const DecodedSUST4_0*>(inst);
        out[0] = &o.Ra;
        out[1] = &o.Rb;
        out[2] = &o.bank5;
        out[3] = &o.tsPtrIdx;
        break;
    }
    case 322: {
        const auto& o = *static_cast<const DecodedSUST4_1*>(inst);
        out[0] = &o.Ra;
        out[1] = &o.Rb;
        out[2] = &o.URc;
        out[3] = &o.tid8;
        break;
    }
    case 325: {
        const auto& o = *static_cast<const DecodedSUQUERY6*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd;
        out[2] = &o.Ra;
        out[3] = &o.queryType;
        out[4] = &o.c;
        out[5] = &o.URe;
        break;
    }
    case 326: {
        const auto& o = *static_cast<const DecodedSUQUERY6_0*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd;
        out[2] = &o.Ra;
        out[3] = &o.queryType;
        out[4] = &o.bank5;
        out[5] = &o.tsPtrIdx;
        break;
    }
    case 327: {
        const auto& o = *static_cast<const DecodedSUQUERY6_1*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd;
        out[2] = &o.Ra;
        out[3] = &o.queryType;
        out[4] = &o.URc;
        out[5] = &o.tid8;
        break;
    }
    case 328: {
        const auto& o = *static_cast<const DecodedUTMACMDFLUSH1*>(inst);
        out[0] = &o.UPg;
        break;
    }
    case 329: {
        const auto& o = *static_cast<const DecodedUTMACCTL1*>(inst);
        out[0] = &o.UPg;
        break;
    }
    case 330: {
        const auto& o = *static_cast<const DecodedS2UR3*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.SRa;
        break;
    }
    case 331: {
        const auto& o = *static_cast<const DecodedTTUMACROFUSE1*>(inst);
        out[0] = &o.Sb;
        break;
    }
    case 333: {
        const auto& o = *static_cast<const DecodedCCTL4_0*>(inst);
        out[0] = &o.Sa;
        out[1] = &o.Sa_bank;
        out[2] = &o.a;
        out[3] = &o.off;
        break;
    }
    case 334: {
        const auto& o = *static_cast<const DecodedCCTL4_1*>(inst);
        out[0] = &o.Sa;
        out[1] = &o.URa;
        out[2] = &o.b;
        out[3] = &o.Sa_offset;
        break;
    }
    case 335: {
        const auto& o = *static_cast<const DecodedLDC5_0*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Sa;
        out[2] = &o.Sa_bank;
        out[3] = &o.Ra;
        out[4] = &o.Ra_offset;
        break;
    }
    case 336: {
        const auto& o = *static_cast<const DecodedLDC5_1*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Sa;
        out[2] = &o.URa;
        out[3] = &o.Rb;
        out[4] = &o.Sa_offset;
        break;
    }
    case 337: {
        const auto& o = *static_cast<const DecodedUVIADD4*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.URa;
        out[3] = &o.b;
        break;
    }
    case 338: {
        const auto& o = *static_cast<const DecodedUVIMNMX5*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.URa;
        out[3] = &o.b;
        out[4] = &o.UPp;
        break;
    }
    case 339: {
        const auto& o = *static_cast<const DecodedUIABS3*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.b;
        break;
    }
    case 340: {
        const auto& o = *static_cast<const DecodedUI2I3*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.b;
        break;
    }
    case 341: {
        const auto& o = *static_cast<const DecodedUI2IP5*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.URa;
        out[3] = &o.b;
        out[4] = &o.URc;
        break;
    }
    case 342: {
        const auto& o = *static_cast<const DecodedUFMNMX5*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.URa;
        out[3] = &o.b;
        out[4] = &o.UPp;
        break;
    }
    case 343: {
        const auto& o = *static_cast<const DecodedUFMNMX6*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.UPu;
        out[3] = &o.URa;
        out[4] = &o.b;
        out[5] = &o.UPp;
        break;
    }
    case 344: {
        const auto& o = *static_cast<const DecodedUFSEL5*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.URa;
        out[3] = &o.b;
        out[4] = &o.UPp;
        break;
    }
    case 345: {
        const auto& o = *static_cast<const DecodedUFSET5*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.URa;
        out[3] = &o.b;
        out[4] = &o.UPp;
        break;
    }
    case 346: {
        const auto& o = *static_cast<const DecodedUFSET4*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.URa;
        out[3] = &o.b;
        break;
    }
    case 347: {
        const auto& o = *static_cast<const DecodedUFSETP6*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.UPu;
        out[2] = &o.UPv;
        out[3] = &o.URa;
        out[4] = &o.b;
        out[5] = &o.UPp;
        break;
    }
    case 348: {
        const auto& o = *static_cast<const DecodedUFSETP4*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.UPu;
        out[2] = &o.URa;
        out[3] = &o.b;
        break;
    }
    case 349: {
        const auto& o = *static_cast<const DecodedUFADD4*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.URa;
        out[3] = &o.c;
        break;
    }
    case 350: {
        const auto& o = *static_cast<const DecodedUFHADD4*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.URa;
        out[3] = &o.URc;
        break;
    }
    case 351: {
        const auto& o = *static_cast<const DecodedUFFMA5*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.URa;
        out[3] = &o.b;
        out[4] = &o.c;
        break;
    }
    case 352: {
        const auto& o = *static_cast<const DecodedUFHFMA5*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.URa;
        out[3] = &o.URb;
        out[4] = &o.URc;
        break;
    }
    case 353: {
        const auto& o = *static_cast<const DecodedUFMUL4*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.URa;
        out[3] = &o.b;
        break;
    }
    case 354: {
        const auto& o = *static_cast<const DecodedUF2IP5*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.URa;
        out[3] = &o.b;
        out[4] = &o.c;
        break;
    }
    case 355: {
        const auto& o = *static_cast<const DecodedUI2F3*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.b;
        break;
    }
    case 356: {
        const auto& o = *static_cast<const DecodedUF2F3*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.b;
        break;
    }
    case 357: {
        const auto& o = *static_cast<const DecodedUF2I3*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.b;
        break;
    }
    case 358: {
        const auto& o = *static_cast<const DecodedUFRND3*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.b;
        break;
    }
    case 359: {
        const auto& o = *static_cast<const DecodedUI2FP3*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.b;
        break;
    }
    case 360: {
        const auto& o = *static_cast<const DecodedUIMNMX8*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.UPu;
        out[2] = &o.UPv;
        out[3] = &o.URd;
        out[4] = &o.URa;
        out[5] = &o.b;
        out[6] = &o.UPp;
        out[7] = &o.UPq;
        break;
    }
    case 361: {
        const auto& o = *static_cast<const DecodedUIMNMX7*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.UPu;
        out[2] = &o.UPv;
        out[3] = &o.URd;
        out[4] = &o.URa;
        out[5] = &o.b;
        out[6] = &o.UPp;
        break;
    }
    case 362: {
        const auto& o = *static_cast<const DecodedUSEL5*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.URa;
        out[3] = &o.b;
        out[4] = &o.UPp;
        break;
    }
    case 363: {
        const auto& o = *static_cast<const DecodedUISETP6*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.UPu;
        out[2] = &o.UPv;
        out[3] = &o.URa;
        out[4] = &o.b;
        out[5] = &o.UPp;
        break;
    }
    case 364: {
        const auto& o = *static_cast<const DecodedUISETP7*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.UPu;
        out[2] = &o.UPv;
        out[3] = &o.URa;
        out[4] = &o.b;
        out[5] = &o.UPp;
        out[6] = &o.UPr;
        break;
    }
    case 365: {
        const auto& o = *static_cast<const DecodedUISETP4*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.UPu;
        out[2] = &o.URa;
        out[3] = &o.b;
        break;
    }
    case 366: {
        const auto& o = *static_cast<const DecodedUISETP5*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.UPu;
        out[2] = &o.URa;
        out[3] = &o.b;
        out[4] = &o.UPr;
        break;
    }
    case 367: {
        const auto& o = *static_cast<const DecodedUIADD37*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.UPu;
        out[3] = &o.UPv;
        out[4] = &o.URa;
        out[5] = &o.b;
        out[6] = &o.URc;
        break;
    }
    case 368: {
        const auto& o = *static_cast<const DecodedUIADD39*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.UPu;
        out[3] = &o.UPv;
        out[4] = &o.URa;
        out[5] = &o.b;
        out[6] = &o.URc;
        out[7] = &o.UPp;
        out[8] = &o.UPq;
        break;
    }
    case 369: {
        const auto& o = *static_cast<const DecodedULEA7_0*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.UPu;
        out[3] = &o.URa;
        out[4] = &o.b;
        out[5] = &o.c;
        out[6] = &o.scaleU5;
        break;
    }
    case 370: {
        const auto& o = *static_cast<const DecodedULEA7_1*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.UPu;
        out[3] = &o.URa;
        out[4] = &o.b;
        out[5] = &o.scaleU5;
        out[6] = &o.UPp;
        break;
    }
    case 371: {
        const auto& o = *static_cast<const DecodedULEA6*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.UPu;
        out[3] = &o.URa;
        out[4] = &o.b;
        out[5] = &o.scaleU5;
        break;
    }
    case 372: {
        const auto& o = *static_cast<const DecodedULEA8*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.UPu;
        out[3] = &o.URa;
        out[4] = &o.b;
        out[5] = &o.c;
        out[6] = &o.scaleU5;
        out[7] = &o.UPp;
        break;
    }
    case 373: {
        const auto& o = *static_cast<const DecodedULOP6*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.UPu;
        out[2] = &o.URd;
        out[3] = &o.URa;
        out[4] = &o.b;
        out[5] = &o.UPp;
        break;
    }
    case 374: {
        const auto& o = *static_cast<const DecodedULOP5*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.UPu;
        out[2] = &o.URd;
        out[3] = &o.URa;
        out[4] = &o.b;
        break;
    }
    case 375: {
        const auto& o = *static_cast<const DecodedULOP38*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.UPu;
        out[2] = &o.URd;
        out[3] = &o.URa;
        out[4] = &o.b;
        out[5] = &o.URc;
        out[6] = &o.imm8;
        out[7] = &o.UPp;
        break;
    }
    case 376: {
        const auto& o = *static_cast<const DecodedULOP37_0*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.UPu;
        out[2] = &o.URd;
        out[3] = &o.URa;
        out[4] = &o.b;
        out[5] = &o.URc;
        out[6] = &o.UPp;
        break;
    }
    case 377: {
        const auto& o = *static_cast<const DecodedULOP37_1*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.UPu;
        out[2] = &o.URd;
        out[3] = &o.URa;
        out[4] = &o.b;
        out[5] = &o.URc;
        out[6] = &o.imm8;
        break;
    }
    case 378: {
        const auto& o = *static_cast<const DecodedULOP36*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.UPu;
        out[2] = &o.URd;
        out[3] = &o.URa;
        out[4] = &o.b;
        out[5] = &o.URc;
        break;
    }
    case 379: {
        const auto& o = *static_cast<const DecodedUPRMT5*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.URa;
        out[3] = &o.b;
        out[4] = &o.URc;
        break;
    }
    case 380: {
        const auto& o = *static_cast<const DecodedUIADD3_647*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.UPu;
        out[3] = &o.UPv;
        out[4] = &o.URa;
        out[5] = &o.b;
        out[6] = &o.URc;
        break;
    }
    case 381: {
        const auto& o = *static_cast<const DecodedUIADD3_649*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.UPu;
        out[3] = &o.UPv;
        out[4] = &o.URa;
        out[5] = &o.b;
        out[6] = &o.URc;
        out[7] = &o.UPp;
        out[8] = &o.UPq;
        break;
    }
    case 382: {
        const auto& o = *static_cast<const DecodedUSHF5*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.URa;
        out[3] = &o.b;
        out[4] = &o.c;
        break;
    }
    case 383: {
        const auto& o = *static_cast<const DecodedUSHL4_0*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.Sa;
        out[3] = &o.URb;
        break;
    }
    case 384: {
        const auto& o = *static_cast<const DecodedUSHL4_1*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.URa;
        out[3] = &o.b;
        break;
    }
    case 385: {
        const auto& o = *static_cast<const DecodedUSHR4*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.URa;
        out[3] = &o.b;
        break;
    }
    case 386: {
        const auto& o = *static_cast<const DecodedUSGXT4*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.URa;
        out[3] = &o.b;
        break;
    }
    case 387: {
        const auto& o = *static_cast<const DecodedUBMSK4*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.URa;
        out[3] = &o.b;
        break;
    }
    case 388: {
        const auto& o = *static_cast<const DecodedUIMAD5*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.URa;
        out[3] = &o.b;
        out[4] = &o.c;
        break;
    }
    case 389: {
        const auto& o = *static_cast<const DecodedUIMAD6_0*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.UPu;
        out[3] = &o.URa;
        out[4] = &o.b;
        out[5] = &o.URc;
        break;
    }
    case 390: {
        const auto& o = *static_cast<const DecodedUIMAD6_1*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.URa;
        out[3] = &o.b;
        out[4] = &o.c;
        out[5] = &o.UPp;
        break;
    }
    case 391: {
        const auto& o = *static_cast<const DecodedUIMAD7*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.UPu;
        out[3] = &o.URa;
        out[4] = &o.b;
        out[5] = &o.URc;
        out[6] = &o.UPp;
        break;
    }
    case 392: {
        const auto& o = *static_cast<const DecodedUF2FP3*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.b;
        break;
    }
    case 393: {
        const auto& o = *static_cast<const DecodedUF2FP4_0*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.URa;
        out[3] = &o.b;
        break;
    }
    case 394: {
        const auto& o = *static_cast<const DecodedUF2FP4_1*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.b;
        out[3] = &o.c;
        break;
    }
    case 395: {
        const auto& o = *static_cast<const DecodedUF2FP5*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.URa;
        out[3] = &o.b;
        out[4] = &o.c;
        break;
    }
    case 396: {
        const auto& o = *static_cast<const DecodedUFLO4*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.UPu;
        out[3] = &o.b;
        break;
    }
    case 397: {
        const auto& o = *static_cast<const DecodedUBREV3*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.b;
        break;
    }
    case 398: {
        const auto& o = *static_cast<const DecodedUPOPC3*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.b;
        break;
    }
    case 399: {
        const auto& o = *static_cast<const DecodedLDCU7*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd2;
        out[2] = &o.URd;
        out[3] = &o.URa;
        out[4] = &o.Sa_offset;
        out[5] = &o.word_mask;
        out[6] = &o.UPp;
        break;
    }
    case 400: {
        const auto& o = *static_cast<const DecodedLDCU6_0*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.Sa;
        out[3] = &o.Sa_bank;
        out[4] = &o.URa;
        out[5] = &o.Sa_offset;
        break;
    }
    case 401: {
        const auto& o = *static_cast<const DecodedLDCU6_1*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.Sa;
        out[3] = &o.URa;
        out[4] = &o.URb;
        out[5] = &o.Sa_offset;
        break;
    }
    case 402: {
        const auto& o = *static_cast<const DecodedLDCU6_2*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd2;
        out[2] = &o.URd;
        out[3] = &o.URa;
        out[4] = &o.Sa_offset;
        out[5] = &o.word_mask;
        break;
    }
    case 403: {
        const auto& o = *static_cast<const DecodedLDTRAM4*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.srcAttr;
        out[2] = &o.URa;
        out[3] = &o.URa_offset;
        break;
    }
    case 404: {
        const auto& o = *static_cast<const DecodedSYNCS6*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.URa;
        out[3] = &o.URa_offset;
        out[4] = &o.URb;
        out[5] = &o.URc;
        break;
    }
    case 405: {
        const auto& o = *static_cast<const DecodedUTMALDG4*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URb;
        out[2] = &o.URa;
        out[3] = &o.URc;
        break;
    }
    case 406: {
        const auto& o = *static_cast<const DecodedUTMALDG6*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URb;
        out[2] = &o.URa;
        out[3] = &o.URc;
        out[4] = &o.desc;
        out[5] = &o.URe;
        break;
    }
    case 407: {
        const auto& o = *static_cast<const DecodedUTMASTG3*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URb;
        out[2] = &o.URa;
        break;
    }
    case 408: {
        const auto& o = *static_cast<const DecodedUTMASTG5*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URb;
        out[2] = &o.URa;
        out[3] = &o.desc;
        out[4] = &o.URe;
        break;
    }
    case 409: {
        const auto& o = *static_cast<const DecodedUTMAREDG3*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URb;
        out[2] = &o.URa;
        break;
    }
    case 410: {
        const auto& o = *static_cast<const DecodedUTMAREDG5*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URb;
        out[2] = &o.URa;
        out[3] = &o.desc;
        out[4] = &o.URe;
        break;
    }
    case 411: {
        const auto& o = *static_cast<const DecodedUTMAPF4*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URb;
        out[2] = &o.URa;
        out[3] = &o.URc;
        break;
    }
    case 412: {
        const auto& o = *static_cast<const DecodedUTMAPF6*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URb;
        out[2] = &o.URa;
        out[3] = &o.URc;
        out[4] = &o.desc;
        out[5] = &o.URe;
        break;
    }
    case 413: {
        const auto& o = *static_cast<const DecodedUBLKCP4*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URb;
        out[2] = &o.URa;
        out[3] = &o.URc;
        break;
    }
    case 414: {
        const auto& o = *static_cast<const DecodedUBLKCP6*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URb;
        out[2] = &o.URa;
        out[3] = &o.URc;
        out[4] = &o.desc;
        out[5] = &o.URe;
        break;
    }
    case 415: {
        const auto& o = *static_cast<const DecodedUBLKRED4*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URb;
        out[2] = &o.URa;
        out[3] = &o.URc;
        break;
    }
    case 416: {
        const auto& o = *static_cast<const DecodedUBLKRED6*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URb;
        out[2] = &o.URa;
        out[3] = &o.URc;
        out[4] = &o.desc;
        out[5] = &o.URe;
        break;
    }
    case 417: {
        const auto& o = *static_cast<const DecodedUBLKPF3*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URa;
        out[2] = &o.URc;
        break;
    }
    case 418: {
        const auto& o = *static_cast<const DecodedUBLKPF5*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URa;
        out[2] = &o.URc;
        out[3] = &o.desc;
        out[4] = &o.URe;
        break;
    }
    case 419: {
        const auto& o = *static_cast<const DecodedUCGABARSET2*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URb;
        break;
    }
    case 420: {
        const auto& o = *static_cast<const DecodedUCGABAR_SET2*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URb;
        break;
    }
    case 421: {
        const auto& o = *static_cast<const DecodedUSETMAXREG3*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.UPu;
        out[2] = &o.b;
        break;
    }
    case 422: {
        const auto& o = *static_cast<const DecodedUSETMAXREG2*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.b;
        break;
    }
    case 423: {
        const auto& o = *static_cast<const DecodedUSETSHMSZ2*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.b;
        break;
    }
    case 424: {
        const auto& o = *static_cast<const DecodedUGETNEXTWORKID3*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URa;
        out[2] = &o.URb;
        break;
    }
    case 425: {
        const auto& o = *static_cast<const DecodedUMEMSETS5*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URa;
        out[2] = &o.URa_offset;
        out[3] = &o.URb;
        out[4] = &o.URc;
        break;
    }
    case 426: {
        const auto& o = *static_cast<const DecodedULEPC2*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        break;
    }
    case 427: {
        const auto& o = *static_cast<const DecodedMOV4_0*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.indexURb;
        out[2] = &o.URb;
        out[3] = &o.PixMaskU04;
        break;
    }
    case 428: {
        const auto& o = *static_cast<const DecodedMOV4_1*>(inst);
        out[0] = &o.indexURd;
        out[1] = &o.URd;
        out[2] = &o.b;
        out[3] = &o.PixMaskU04;
        break;
    }
    case 429: {
        const auto& o = *static_cast<const DecodedIPA6*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Pu;
        out[2] = &o.srcAttr;
        out[3] = &o.URa;
        out[4] = &o.URa_offset;
        out[5] = &o.b;
        break;
    }
    case 430: {
        const auto& o = *static_cast<const DecodedBRA3_0*>(inst);
        out[0] = &o.Pp;
        out[1] = &o.UPq;
        out[2] = &o.sImm;
        break;
    }
    case 431: {
        const auto& o = *static_cast<const DecodedBRA3_1*>(inst);
        out[0] = &o.Pp;
        out[1] = &o.URb;
        out[2] = &o.sImm;
        break;
    }
    case 432: {
        const auto& o = *static_cast<const DecodedJMP3_0*>(inst);
        out[0] = &o.Pp;
        out[1] = &o.UPq;
        out[2] = &o.Sa;
        break;
    }
    case 433: {
        const auto& o = *static_cast<const DecodedJMP3_1*>(inst);
        out[0] = &o.Pp;
        out[1] = &o.URb;
        out[2] = &o.Sa;
        break;
    }
    case 434: {
        const auto& o = *static_cast<const DecodedSYNCS5_0*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Ra;
        out[2] = &o.Ra_URc;
        out[3] = &o.Ra_offset;
        out[4] = &o.Rb;
        break;
    }
    case 435: {
        const auto& o = *static_cast<const DecodedSYNCS5_1*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Ra_URc;
        out[3] = &o.Ra_offset;
        out[4] = &o.Rb;
        break;
    }
    case 436: {
        const auto& o = *static_cast<const DecodedSYNCS5_2*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.URa;
        out[3] = &o.URa_offset;
        out[4] = &o.URb;
        break;
    }
    case 437: {
        const auto& o = *static_cast<const DecodedLDCU8_0*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd2;
        out[2] = &o.URd;
        out[3] = &o.Sa;
        out[4] = &o.Sa_bank;
        out[5] = &o.URa;
        out[6] = &o.Sa_offset;
        out[7] = &o.word_mask;
        break;
    }
    case 438: {
        const auto& o = *static_cast<const DecodedLDCU8_1*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd2;
        out[2] = &o.URd;
        out[3] = &o.Sa;
        out[4] = &o.URa;
        out[5] = &o.URb;
        out[6] = &o.Sa_offset;
        out[7] = &o.word_mask;
        break;
    }
    case 439: {
        const auto& o = *static_cast<const DecodedSYNCS4_0*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Ra_URc;
        out[3] = &o.Ra_offset;
        break;
    }
    case 440: {
        const auto& o = *static_cast<const DecodedSYNCS4_1*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.URa;
        out[3] = &o.URa_offset;
        break;
    }
    case 441: {
        const auto& o = *static_cast<const DecodedSYNCS4_2*>(inst);
        out[0] = &o.Ra;
        out[1] = &o.Ra_URc;
        out[2] = &o.Ra_offset;
        out[3] = &o.Rb;
        break;
    }
    case 442: {
        const auto& o = *static_cast<const DecodedUTMALDG3*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URb;
        out[2] = &o.URa;
        break;
    }
    case 443: {
        const auto& o = *static_cast<const DecodedUTMALDG5*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URb;
        out[2] = &o.URa;
        out[3] = &o.desc;
        out[4] = &o.URe;
        break;
    }
    case 444: {
        const auto& o = *static_cast<const DecodedUTMAPF3*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URb;
        out[2] = &o.URa;
        break;
    }
    case 445: {
        const auto& o = *static_cast<const DecodedUTMAPF5*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URb;
        out[2] = &o.URa;
        out[3] = &o.desc;
        out[4] = &o.URe;
        break;
    }
    case 446: {
        const auto& o = *static_cast<const DecodedUCGABARGET2*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        break;
    }
    case 447: {
        const auto& o = *static_cast<const DecodedUCGABAR_GET2*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        break;
    }
    case 448: {
        const auto& o = *static_cast<const DecodedELECT2*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.URd;
        break;
    }
    case 449: {
        const auto& o = *static_cast<const DecodedLDSM4*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Ra_URb;
        out[3] = &o.Ra_offset;
        break;
    }
    case 450: {
        const auto& o = *static_cast<const DecodedSTSM4*>(inst);
        out[0] = &o.Ra;
        out[1] = &o.Ra_URc;
        out[2] = &o.Ra_offset;
        out[3] = &o.Rb;
        break;
    }
    case 451: {
        const auto& o = *static_cast<const DecodedUP2UR5*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.UPR;
        out[3] = &o.URa;
        out[4] = &o.b;
        break;
    }
    case 452: {
        const auto& o = *static_cast<const DecodedUP2UR3*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.UPR;
        break;
    }
    case 453: {
        const auto& o = *static_cast<const DecodedUR2UP4*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.UPR;
        out[2] = &o.URa;
        out[3] = &o.b;
        break;
    }
    case 454: {
        const auto& o = *static_cast<const DecodedULOP32I6*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.UPu;
        out[2] = &o.URd;
        out[3] = &o.URa;
        out[4] = &o.Sb;
        out[5] = &o.UPp;
        break;
    }
    case 455: {
        const auto& o = *static_cast<const DecodedULOP32I5*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.UPu;
        out[2] = &o.URd;
        out[3] = &o.URa;
        out[4] = &o.Sb;
        break;
    }
    case 456: {
        const auto& o = *static_cast<const DecodedUCLEA6*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.UPu;
        out[3] = &o.URa;
        out[4] = &o.b;
        out[5] = &o.constSizeU05;
        break;
    }
    case 457: {
        const auto& o = *static_cast<const DecodedUCLEA6_0*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.UPu;
        out[3] = &o.URa;
        out[4] = &o.b;
        out[5] = &o.constSizeU04;
        break;
    }
    case 458: {
        const auto& o = *static_cast<const DecodedBRXU3*>(inst);
        out[0] = &o.Pp;
        out[1] = &o.URa;
        out[2] = &o.UR_offset;
        break;
    }
    case 459: {
        const auto& o = *static_cast<const DecodedJMXU3*>(inst);
        out[0] = &o.Pp;
        out[1] = &o.URa;
        out[2] = &o.UR_offset;
        break;
    }
    case 460: {
        const auto& o = *static_cast<const DecodedLDG8*>(inst);
        out[0] = &o.Rd2;
        out[1] = &o.Rd;
        out[2] = &o.memoryDescriptor;
        out[3] = &o.Ra_URb;
        out[4] = &o.Ra;
        out[5] = &o.Ra_offset;
        out[6] = &o.word_mask;
        out[7] = &o.Pnz;
        break;
    }
    case 461: {
        const auto& o = *static_cast<const DecodedLDG7_0*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd;
        out[2] = &o.memoryDescriptor;
        out[3] = &o.Ra_URb;
        out[4] = &o.Ra;
        out[5] = &o.Ra_offset;
        out[6] = &o.Pnz;
        break;
    }
    case 462: {
        const auto& o = *static_cast<const DecodedLDG7_1*>(inst);
        out[0] = &o.Rd2;
        out[1] = &o.Rd;
        out[2] = &o.Ra;
        out[3] = &o.Ra_URb;
        out[4] = &o.Ra_offset;
        out[5] = &o.word_mask;
        out[6] = &o.Pnz;
        break;
    }
    case 463: {
        const auto& o = *static_cast<const DecodedSTG7*>(inst);
        out[0] = &o.memoryDescriptor;
        out[1] = &o.Ra_URc;
        out[2] = &o.Ra;
        out[3] = &o.Ra_offset;
        out[4] = &o.Rb;
        out[5] = &o.Rb2;
        out[6] = &o.word_mask;
        break;
    }
    case 464: {
        const auto& o = *static_cast<const DecodedSTG6*>(inst);
        out[0] = &o.Ra;
        out[1] = &o.Ra_URc;
        out[2] = &o.Ra_offset;
        out[3] = &o.Rb;
        out[4] = &o.Rb2;
        out[5] = &o.word_mask;
        break;
    }
    case 465: {
        const auto& o = *static_cast<const DecodedLD6*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.memoryDescriptor;
        out[2] = &o.Ra_URb;
        out[3] = &o.Ra;
        out[4] = &o.Ra_offset;
        out[5] = &o.Pnz;
        break;
    }
    case 466: {
        const auto& o = *static_cast<const DecodedLD5*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Ra_URb;
        out[3] = &o.Ra_offset;
        out[4] = &o.Pnz;
        break;
    }
    case 467: {
        const auto& o = *static_cast<const DecodedLDG6*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd;
        out[2] = &o.Ra;
        out[3] = &o.Ra_URb;
        out[4] = &o.Ra_offset;
        out[5] = &o.Pnz;
        break;
    }
    case 468: {
        const auto& o = *static_cast<const DecodedLDL5*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.memoryDescriptor;
        out[2] = &o.Ra_URb;
        out[3] = &o.Ra;
        out[4] = &o.Ra_offset;
        break;
    }
    case 469: {
        const auto& o = *static_cast<const DecodedLDL4*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Ra_URb;
        out[3] = &o.Ra_offset;
        break;
    }
    case 470: {
        const auto& o = *static_cast<const DecodedLDS4*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Ra_URb;
        out[3] = &o.Ra_offset;
        break;
    }
    case 471: {
        const auto& o = *static_cast<const DecodedST5*>(inst);
        out[0] = &o.memoryDescriptor;
        out[1] = &o.Ra_URc;
        out[2] = &o.Ra;
        out[3] = &o.Ra_offset;
        out[4] = &o.Rb;
        break;
    }
    case 472: {
        const auto& o = *static_cast<const DecodedST4*>(inst);
        out[0] = &o.Ra;
        out[1] = &o.Ra_URc;
        out[2] = &o.Ra_offset;
        out[3] = &o.Rb;
        break;
    }
    case 473: {
        const auto& o = *static_cast<const DecodedSTG5*>(inst);
        out[0] = &o.memoryDescriptor;
        out[1] = &o.Ra_URc;
        out[2] = &o.Ra;
        out[3] = &o.Ra_offset;
        out[4] = &o.Rb;
        break;
    }
    case 474: {
        const auto& o = *static_cast<const DecodedSTG4*>(inst);
        out[0] = &o.Ra;
        out[1] = &o.Ra_URc;
        out[2] = &o.Ra_offset;
        out[3] = &o.Rb;
        break;
    }
    case 475: {
        const auto& o = *static_cast<const DecodedSTL5*>(inst);
        out[0] = &o.memoryDescriptor;
        out[1] = &o.Ra_URc;
        out[2] = &o.Ra;
        out[3] = &o.Ra_offset;
        out[4] = &o.Rb;
        break;
    }
    case 476: {
        const auto& o = *static_cast<const DecodedSTL4*>(inst);
        out[0] = &o.Ra;
        out[1] = &o.Ra_URc;
        out[2] = &o.Ra_offset;
        out[3] = &o.Rb;
        break;
    }
    case 477: {
        const auto& o = *static_cast<const DecodedSTS4*>(inst);
        out[0] = &o.Ra;
        out[1] = &o.Ra_URc;
        out[2] = &o.Ra_offset;
        out[3] = &o.Rb;
        break;
    }
    case 478: {
        const auto& o = *static_cast<const DecodedATOM8*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd;
        out[2] = &o.memoryDescriptor;
        out[3] = &o.Ra_URc;
        out[4] = &o.Ra;
        out[5] = &o.Ra_offset;
        out[6] = &o.Rb;
        out[7] = &o.wr_early;
        break;
    }
    case 479: {
        const auto& o = *static_cast<const DecodedREDS4*>(inst);
        out[0] = &o.Ra;
        out[1] = &o.Ra_URc;
        out[2] = &o.Ra_offset;
        out[3] = &o.Rb;
        break;
    }
    case 480: {
        const auto& o = *static_cast<const DecodedREDG4*>(inst);
        out[0] = &o.Ra;
        out[1] = &o.Ra_URc;
        out[2] = &o.Ra_offset;
        out[3] = &o.Rb;
        break;
    }
    case 481: {
        const auto& o = *static_cast<const DecodedREDG5*>(inst);
        out[0] = &o.memoryDescriptor;
        out[1] = &o.Ra_URc;
        out[2] = &o.Ra;
        out[3] = &o.Ra_offset;
        out[4] = &o.Rb;
        break;
    }
    case 482: {
        const auto& o = *static_cast<const DecodedATOMG7*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd;
        out[2] = &o.memoryDescriptor;
        out[3] = &o.Ra_URc;
        out[4] = &o.Ra;
        out[5] = &o.Ra_offset;
        out[6] = &o.Rb;
        break;
    }
    case 483: {
        const auto& o = *static_cast<const DecodedLDGMC4*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Ra_URc;
        out[3] = &o.Ra_offset;
        break;
    }
    case 484: {
        const auto& o = *static_cast<const DecodedLDGMC5*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.memoryDescriptor;
        out[2] = &o.Ra_URc;
        out[3] = &o.Ra;
        out[4] = &o.Ra_offset;
        break;
    }
    case 485: {
        const auto& o = *static_cast<const DecodedQSPC5*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd;
        out[2] = &o.Ra;
        out[3] = &o.Ra_URb;
        out[4] = &o.Ra_offset;
        break;
    }
    case 486: {
        const auto& o = *static_cast<const DecodedLDCU5*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.URa;
        out[3] = &o.Sa_offset;
        out[4] = &o.UPp;
        break;
    }
    case 487: {
        const auto& o = *static_cast<const DecodedLDCU4*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.URa;
        out[3] = &o.Sa_offset;
        break;
    }
    case 488: {
        const auto& o = *static_cast<const DecodedARRIVES3*>(inst);
        out[0] = &o.Ra;
        out[1] = &o.Ra_URc;
        out[2] = &o.Ra_offset;
        break;
    }
    case 489: {
        const auto& o = *static_cast<const DecodedSYNCS3*>(inst);
        out[0] = &o.Ra;
        out[1] = &o.Ra_URc;
        out[2] = &o.Ra_offset;
        break;
    }
    case 490: {
        const auto& o = *static_cast<const DecodedUTMACCTL2*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URa;
        break;
    }
    case 491: {
        const auto& o = *static_cast<const DecodedUCGABARARV1*>(inst);
        out[0] = &o.UPg;
        break;
    }
    case 492: {
        const auto& o = *static_cast<const DecodedUCGABAR_ARV1*>(inst);
        out[0] = &o.UPg;
        break;
    }
    case 493: {
        const auto& o = *static_cast<const DecodedUSETSHMSZ1*>(inst);
        out[0] = &o.UPg;
        break;
    }
    case 494: {
        const auto& o = *static_cast<const DecodedULEPC3*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.sImm58;
        break;
    }
    case 495: {
        const auto& o = *static_cast<const DecodedTEX8*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd2;
        out[2] = &o.Rd;
        out[3] = &o.Ra;
        out[4] = &o.Rb;
        out[5] = &o.URe;
        out[6] = &o.paramA;
        out[7] = &o.wmsk;
        break;
    }
    case 496: {
        const auto& o = *static_cast<const DecodedTEX8_0*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd2;
        out[2] = &o.Rd;
        out[3] = &o.Ra;
        out[4] = &o.Rb;
        out[5] = &o.URc;
        out[6] = &o.paramA;
        out[7] = &o.wmsk;
        break;
    }
    case 497: {
        const auto& o = *static_cast<const DecodedTLD48*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd2;
        out[2] = &o.Rd;
        out[3] = &o.Ra;
        out[4] = &o.Rb;
        out[5] = &o.URe;
        out[6] = &o.paramA;
        out[7] = &o.wmsk;
        break;
    }
    case 498: {
        const auto& o = *static_cast<const DecodedTLD48_0*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd2;
        out[2] = &o.Rd;
        out[3] = &o.Ra;
        out[4] = &o.Rb;
        out[5] = &o.URc;
        out[6] = &o.paramA;
        out[7] = &o.wmsk;
        break;
    }
    case 499: {
        const auto& o = *static_cast<const DecodedTLD8*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd2;
        out[2] = &o.Rd;
        out[3] = &o.Ra;
        out[4] = &o.Rb;
        out[5] = &o.URe;
        out[6] = &o.paramA;
        out[7] = &o.wmsk;
        break;
    }
    case 500: {
        const auto& o = *static_cast<const DecodedTLD8_0*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd2;
        out[2] = &o.Rd;
        out[3] = &o.Ra;
        out[4] = &o.Rb;
        out[5] = &o.URc;
        out[6] = &o.paramA;
        out[7] = &o.wmsk;
        break;
    }
    case 501: {
        const auto& o = *static_cast<const DecodedTXD8*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd2;
        out[2] = &o.Rd;
        out[3] = &o.Ra;
        out[4] = &o.Rb;
        out[5] = &o.URe;
        out[6] = &o.paramA;
        out[7] = &o.wmsk;
        break;
    }
    case 502: {
        const auto& o = *static_cast<const DecodedTXD8_0*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd2;
        out[2] = &o.Rd;
        out[3] = &o.Ra;
        out[4] = &o.Rb;
        out[5] = &o.URc;
        out[6] = &o.paramA;
        out[7] = &o.wmsk;
        break;
    }
    case 503: {
        const auto& o = *static_cast<const DecodedFOOTPRINT6*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd2;
        out[2] = &o.Rd;
        out[3] = &o.Ra;
        out[4] = &o.Rb;
        out[5] = &o.paramA;
        break;
    }
    case 504: {
        const auto& o = *static_cast<const DecodedLDGSTS6_0*>(inst);
        out[0] = &o.Rb;
        out[1] = &o.Rb_URc;
        out[2] = &o.Rb_offset;
        out[3] = &o.Ra;
        out[4] = &o.Ra_offset;
        out[5] = &o.Pnz;
        break;
    }
    case 505: {
        const auto& o = *static_cast<const DecodedLDGSTS6_1*>(inst);
        out[0] = &o.Rb;
        out[1] = &o.Rb_offset;
        out[2] = &o.Ra;
        out[3] = &o.Ra_URc;
        out[4] = &o.Ra_offset;
        out[5] = &o.Pnz;
        break;
    }
    case 506: {
        const auto& o = *static_cast<const DecodedLDGSTS8*>(inst);
        out[0] = &o.Rb;
        out[1] = &o.Rb_URc;
        out[2] = &o.Rb_offset;
        out[3] = &o.memoryDescriptor;
        out[4] = &o.Ra_URd;
        out[5] = &o.Ra;
        out[6] = &o.Ra_offset;
        out[7] = &o.Pnz;
        break;
    }
    case 507: {
        const auto& o = *static_cast<const DecodedSUQUERY7*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd;
        out[2] = &o.Ra;
        out[3] = &o.queryType;
        out[4] = &o.Rc;
        out[5] = &o.URc;
        out[6] = &o.URe;
        break;
    }
    case 508: {
        const auto& o = *static_cast<const DecodedSUQUERY7_0*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd;
        out[2] = &o.Ra;
        out[3] = &o.queryType;
        out[4] = &o.bank5;
        out[5] = &o.hdrtblbase6;
        out[6] = &o.tid8;
        break;
    }
    case 509: {
        const auto& o = *static_cast<const DecodedSTAS4*>(inst);
        out[0] = &o.Ra;
        out[1] = &o.Ra_URc;
        out[2] = &o.Ra_offset;
        out[3] = &o.Rb;
        break;
    }
    case 510: {
        const auto& o = *static_cast<const DecodedREDAS4*>(inst);
        out[0] = &o.Ra;
        out[1] = &o.Ra_URc;
        out[2] = &o.Ra_offset;
        out[3] = &o.Rb;
        break;
    }
    case 511: {
        const auto& o = *static_cast<const DecodedUCGABARWAIT1*>(inst);
        out[0] = &o.UPg;
        break;
    }
    case 512: {
        const auto& o = *static_cast<const DecodedUCGABAR_WAIT1*>(inst);
        out[0] = &o.UPg;
        break;
    }
    case 513: {
        const auto& o = *static_cast<const DecodedHMMA9*>(inst);
        out[0] = &o.indexURd;
        out[1] = &o.URd;
        out[2] = &o.Ra;
        out[3] = &o.Rb;
        out[4] = &o.indexURc;
        out[5] = &o.URc;
        out[6] = &o.UPp;
        out[7] = &o.Re;
        out[8] = &o.id;
        break;
    }
    case 514: {
        const auto& o = *static_cast<const DecodedTLD49*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd2;
        out[2] = &o.Rd;
        out[3] = &o.Ra;
        out[4] = &o.Rb;
        out[5] = &o.URc;
        out[6] = &o.URe;
        out[7] = &o.paramA;
        out[8] = &o.wmsk;
        break;
    }
    case 515: {
        const auto& o = *static_cast<const DecodedTLD49_0*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd2;
        out[2] = &o.Rd;
        out[3] = &o.Ra;
        out[4] = &o.Rb;
        out[5] = &o.bank5;
        out[6] = &o.tsPtrIdx;
        out[7] = &o.paramA;
        out[8] = &o.wmsk;
        break;
    }
    case 516: {
        const auto& o = *static_cast<const DecodedTLD49_1*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd2;
        out[2] = &o.Rd;
        out[3] = &o.Ra;
        out[4] = &o.Rb;
        out[5] = &o.URc;
        out[6] = &o.tid8;
        out[7] = &o.paramA;
        out[8] = &o.wmsk;
        break;
    }
    case 517: {
        const auto& o = *static_cast<const DecodedTLD9*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd2;
        out[2] = &o.Rd;
        out[3] = &o.Ra;
        out[4] = &o.Rb;
        out[5] = &o.URc;
        out[6] = &o.URe;
        out[7] = &o.paramA;
        out[8] = &o.wmsk;
        break;
    }
    case 518: {
        const auto& o = *static_cast<const DecodedTLD9_0*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd2;
        out[2] = &o.Rd;
        out[3] = &o.Ra;
        out[4] = &o.Rb;
        out[5] = &o.bank5;
        out[6] = &o.tsPtrIdx;
        out[7] = &o.paramA;
        out[8] = &o.wmsk;
        break;
    }
    case 519: {
        const auto& o = *static_cast<const DecodedTLD9_1*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd2;
        out[2] = &o.Rd;
        out[3] = &o.Ra;
        out[4] = &o.Rb;
        out[5] = &o.URc;
        out[6] = &o.tid8;
        out[7] = &o.paramA;
        out[8] = &o.wmsk;
        break;
    }
    case 520: {
        const auto& o = *static_cast<const DecodedTMML7*>(inst);
        out[0] = &o.Rd2;
        out[1] = &o.Rd;
        out[2] = &o.Ra;
        out[3] = &o.Rb;
        out[4] = &o.URc;
        out[5] = &o.paramA;
        out[6] = &o.wmsk;
        break;
    }
    case 521: {
        const auto& o = *static_cast<const DecodedTXD9*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd2;
        out[2] = &o.Rd;
        out[3] = &o.Ra;
        out[4] = &o.Rb;
        out[5] = &o.URc;
        out[6] = &o.URe;
        out[7] = &o.paramA;
        out[8] = &o.wmsk;
        break;
    }
    case 522: {
        const auto& o = *static_cast<const DecodedTXD9_0*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd2;
        out[2] = &o.Rd;
        out[3] = &o.Ra;
        out[4] = &o.Rb;
        out[5] = &o.bank5;
        out[6] = &o.tsPtrIdx;
        out[7] = &o.paramA;
        out[8] = &o.wmsk;
        break;
    }
    case 523: {
        const auto& o = *static_cast<const DecodedTXD9_1*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd2;
        out[2] = &o.Rd;
        out[3] = &o.Ra;
        out[4] = &o.Rb;
        out[5] = &o.URc;
        out[6] = &o.tid8;
        out[7] = &o.paramA;
        out[8] = &o.wmsk;
        break;
    }
    case 524: {
        const auto& o = *static_cast<const DecodedTXQ6*>(inst);
        out[0] = &o.Rd2;
        out[1] = &o.Rd;
        out[2] = &o.Ra;
        out[3] = &o.query;
        out[4] = &o.URc;
        out[5] = &o.wmsk;
        break;
    }
    case 525: {
        const auto& o = *static_cast<const DecodedFOOTPRINT7*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd2;
        out[2] = &o.Rd;
        out[3] = &o.Ra;
        out[4] = &o.Rb;
        out[5] = &o.URc;
        out[6] = &o.paramA;
        break;
    }
    case 526: {
        const auto& o = *static_cast<const DecodedSUATOM7*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd;
        out[2] = &o.Ra;
        out[3] = &o.Rb;
        out[4] = &o.Rc;
        out[5] = &o.URc;
        out[6] = &o.URe;
        break;
    }
    case 527: {
        const auto& o = *static_cast<const DecodedSUATOM7_0*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd;
        out[2] = &o.Ra;
        out[3] = &o.Rb;
        out[4] = &o.bank5;
        out[5] = &o.hdrtblbase6;
        out[6] = &o.tid8;
        break;
    }
    case 528: {
        const auto& o = *static_cast<const DecodedSULD6*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd;
        out[2] = &o.Ra;
        out[3] = &o.Rc;
        out[4] = &o.URc;
        out[5] = &o.URe;
        break;
    }
    case 529: {
        const auto& o = *static_cast<const DecodedSULD6_0*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd;
        out[2] = &o.Ra;
        out[3] = &o.bank5;
        out[4] = &o.hdrtblbase6;
        out[5] = &o.tid8;
        break;
    }
    case 530: {
        const auto& o = *static_cast<const DecodedSUST5*>(inst);
        out[0] = &o.Ra;
        out[1] = &o.Rb;
        out[2] = &o.Rc;
        out[3] = &o.URc;
        out[4] = &o.URe;
        break;
    }
    case 531: {
        const auto& o = *static_cast<const DecodedSUST5_0*>(inst);
        out[0] = &o.Ra;
        out[1] = &o.Rb;
        out[2] = &o.bank5;
        out[3] = &o.hdrtblbase6;
        out[4] = &o.tid8;
        break;
    }
    case 532: {
        const auto& o = *static_cast<const DecodedSURED5*>(inst);
        out[0] = &o.Ra;
        out[1] = &o.Rb;
        out[2] = &o.Rc;
        out[3] = &o.URc;
        out[4] = &o.URe;
        break;
    }
    case 533: {
        const auto& o = *static_cast<const DecodedSURED5_0*>(inst);
        out[0] = &o.Ra;
        out[1] = &o.Rb;
        out[2] = &o.bank5;
        out[3] = &o.hdrtblbase6;
        out[4] = &o.tid8;
        break;
    }
    case 534: {
        const auto& o = *static_cast<const DecodedLDGSTS7*>(inst);
        out[0] = &o.Rb;
        out[1] = &o.Rb_offset;
        out[2] = &o.memoryDescriptor;
        out[3] = &o.Ra_URc;
        out[4] = &o.Ra;
        out[5] = &o.Ra_offset;
        out[6] = &o.Pnz;
        break;
    }
    case 535: {
        const auto& o = *static_cast<const DecodedVIMNMX35*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.b;
        out[3] = &o.Rc;
        out[4] = &o.Pp;
        break;
    }
    case 536: {
        const auto& o = *static_cast<const DecodedIADD6*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Pu;
        out[2] = &o.Ra;
        out[3] = &o.b;
        out[4] = &o.Rc;
        out[5] = &o.Pp;
        break;
    }
    case 537: {
        const auto& o = *static_cast<const DecodedVABSDIFF5*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Pu;
        out[2] = &o.Ra;
        out[3] = &o.b;
        out[4] = &o.c;
        break;
    }
    case 538: {
        const auto& o = *static_cast<const DecodedVABSDIFF45*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Pu;
        out[2] = &o.Ra;
        out[3] = &o.b;
        out[4] = &o.c;
        break;
    }
    case 539: {
        const auto& o = *static_cast<const DecodedIMNMX4*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.b;
        out[3] = &o.Pp;
        break;
    }
    case 540: {
        const auto& o = *static_cast<const DecodedSCATTER6*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Rb;
        out[3] = &o.Rc;
        out[4] = &o.vecidx;
        out[5] = &o.mask;
        break;
    }
    case 541: {
        const auto& o = *static_cast<const DecodedBITEXTRACT4*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Rb;
        out[3] = &o.Rc;
        break;
    }
    case 542: {
        const auto& o = *static_cast<const DecodedGATHER7*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Rb;
        out[3] = &o.Rc;
        out[4] = &o.mdidx;
        out[5] = &o.dstbyte;
        out[6] = &o.srchalf;
        break;
    }
    case 543: {
        const auto& o = *static_cast<const DecodedGENMETADATA6_0*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Rb;
        out[3] = &o.Rc;
        out[4] = &o.vecidx2;
        out[5] = &o.mdidx;
        break;
    }
    case 544: {
        const auto& o = *static_cast<const DecodedGENMETADATA6_1*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Rb;
        out[3] = &o.Rc;
        out[4] = &o.vecidx6;
        out[5] = &o.mdidx;
        break;
    }
    case 545: {
        const auto& o = *static_cast<const DecodedVIADDMNMX5*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.b;
        out[3] = &o.c;
        out[4] = &o.Pp;
        break;
    }
    case 546: {
        const auto& o = *static_cast<const DecodedVHMNMX5*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.b;
        out[3] = &o.Rc;
        out[4] = &o.Pp;
        break;
    }
    case 547: {
        const auto& o = *static_cast<const DecodedVIMNMX6*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Pu;
        out[2] = &o.Pv;
        out[3] = &o.Ra;
        out[4] = &o.b;
        out[5] = &o.Pp;
        break;
    }
    case 548: {
        const auto& o = *static_cast<const DecodedFFMA24*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.b;
        out[3] = &o.c;
        break;
    }
    case 549: {
        const auto& o = *static_cast<const DecodedFMUL23*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.b;
        break;
    }
    case 550: {
        const auto& o = *static_cast<const DecodedFADD23*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.c;
        break;
    }
    case 551: {
        const auto& o = *static_cast<const DecodedFMNMX35*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.b;
        out[3] = &o.Rc;
        out[4] = &o.Pp;
        break;
    }
    case 552: {
        const auto& o = *static_cast<const DecodedQFMA44*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.b;
        out[3] = &o.c;
        break;
    }
    case 553: {
        const auto& o = *static_cast<const DecodedQMUL43*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.b;
        break;
    }
    case 554: {
        const auto& o = *static_cast<const DecodedQADD43*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.c;
        break;
    }
    case 555: {
        const auto& o = *static_cast<const DecodedCREDUX2*>(inst);
        out[0] = &o.URd;
        out[1] = &o.Ra;
        break;
    }
    case 556: {
        const auto& o = *static_cast<const DecodedSUATOM5*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd;
        out[2] = &o.Ra;
        out[3] = &o.Rb;
        out[4] = &o.c;
        break;
    }
    case 557: {
        const auto& o = *static_cast<const DecodedSURED3*>(inst);
        out[0] = &o.Ra;
        out[1] = &o.Rb;
        out[2] = &o.c;
        break;
    }
    case 558: {
        const auto& o = *static_cast<const DecodedVHMNMX6*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Sb;
        out[3] = &o.Sb1;
        out[4] = &o.Rc;
        out[5] = &o.Pp;
        break;
    }
    case 559: {
        const auto& o = *static_cast<const DecodedSULD4*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd;
        out[2] = &o.Ra;
        out[3] = &o.c;
        break;
    }
    case 560: {
        const auto& o = *static_cast<const DecodedSUST3*>(inst);
        out[0] = &o.Ra;
        out[1] = &o.Rb;
        out[2] = &o.c;
        break;
    }
    case 561: {
        const auto& o = *static_cast<const DecodedSUQUERY5*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd;
        out[2] = &o.Ra;
        out[3] = &o.queryType;
        out[4] = &o.c;
        break;
    }
    case 562: {
        const auto& o = *static_cast<const DecodedUTCBAR1*>(inst);
        out[0] = &o.UPg;
        break;
    }
    case 563: {
        const auto& o = *static_cast<const DecodedUMOV_643*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.b;
        break;
    }
    case 564: {
        const auto& o = *static_cast<const DecodedUSTGR4*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URa;
        out[2] = &o.URa_offset;
        out[3] = &o.URb;
        break;
    }
    case 565: {
        const auto& o = *static_cast<const DecodedUREDGR4*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URa;
        out[2] = &o.URa_offset;
        out[3] = &o.URb;
        break;
    }
    case 566: {
        const auto& o = *static_cast<const DecodedUTCATOMSWS5*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.UPu;
        out[2] = &o.URd;
        out[3] = &o.URb;
        out[4] = &o.URc;
        break;
    }
    case 567: {
        const auto& o = *static_cast<const DecodedUTCBAR4*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URa;
        out[2] = &o.URb;
        out[3] = &o.URc;
        break;
    }
    case 568: {
        const auto& o = *static_cast<const DecodedUTCATOMSWS4*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.UPu;
        out[2] = &o.URd;
        out[3] = &o.URb;
        break;
    }
    case 569: {
        const auto& o = *static_cast<const DecodedUTCHMMA14_0*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.gdescA;
        out[2] = &o.URa;
        out[3] = &o.gdescB;
        out[4] = &o.URb;
        out[5] = &o.tmemC;
        out[6] = &o.URc;
        out[7] = &o.tmemE;
        out[8] = &o.URe;
        out[9] = &o.idesc;
        out[10] = &o.URh;
        out[11] = &o.URi;
        out[12] = &o.UPp;
        out[13] = &o.scaleU4;
        break;
    }
    case 570: {
        const auto& o = *static_cast<const DecodedUTCHMMA14_1*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.tmemA;
        out[2] = &o.URa;
        out[3] = &o.gdescB;
        out[4] = &o.URb;
        out[5] = &o.tmemC;
        out[6] = &o.URc;
        out[7] = &o.tmemE;
        out[8] = &o.URe;
        out[9] = &o.idesc;
        out[10] = &o.URh;
        out[11] = &o.URi;
        out[12] = &o.UPp;
        out[13] = &o.scaleU4;
        break;
    }
    case 571: {
        const auto& o = *static_cast<const DecodedUTCIMMA13_0*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.gdescA;
        out[2] = &o.URa;
        out[3] = &o.gdescB;
        out[4] = &o.URb;
        out[5] = &o.tmemC;
        out[6] = &o.URc;
        out[7] = &o.tmemE;
        out[8] = &o.URe;
        out[9] = &o.idesc;
        out[10] = &o.URh;
        out[11] = &o.URi;
        out[12] = &o.UPp;
        break;
    }
    case 572: {
        const auto& o = *static_cast<const DecodedUTCIMMA13_1*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.tmemA;
        out[2] = &o.URa;
        out[3] = &o.gdescB;
        out[4] = &o.URb;
        out[5] = &o.tmemC;
        out[6] = &o.URc;
        out[7] = &o.tmemE;
        out[8] = &o.URe;
        out[9] = &o.idesc;
        out[10] = &o.URh;
        out[11] = &o.URi;
        out[12] = &o.UPp;
        break;
    }
    case 573: {
        const auto& o = *static_cast<const DecodedUTCOMMA14_0*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.gdescA;
        out[2] = &o.URa;
        out[3] = &o.gdescB;
        out[4] = &o.URb;
        out[5] = &o.tmemC;
        out[6] = &o.URc;
        out[7] = &o.tmemE;
        out[8] = &o.URe;
        out[9] = &o.idesc;
        out[10] = &o.URh;
        out[11] = &o.tmemI;
        out[12] = &o.URi;
        out[13] = &o.UPp;
        break;
    }
    case 574: {
        const auto& o = *static_cast<const DecodedUTCOMMA14_1*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.tmemA;
        out[2] = &o.URa;
        out[3] = &o.gdescB;
        out[4] = &o.URb;
        out[5] = &o.tmemC;
        out[6] = &o.URc;
        out[7] = &o.tmemE;
        out[8] = &o.URe;
        out[9] = &o.idesc;
        out[10] = &o.URh;
        out[11] = &o.tmemI;
        out[12] = &o.URi;
        out[13] = &o.UPp;
        break;
    }
    case 575: {
        const auto& o = *static_cast<const DecodedUTCQMMA13_0*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.gdescA;
        out[2] = &o.URa;
        out[3] = &o.gdescB;
        out[4] = &o.URb;
        out[5] = &o.tmemC;
        out[6] = &o.URc;
        out[7] = &o.tmemE;
        out[8] = &o.URe;
        out[9] = &o.idesc;
        out[10] = &o.URh;
        out[11] = &o.URi;
        out[12] = &o.UPp;
        break;
    }
    case 576: {
        const auto& o = *static_cast<const DecodedUTCQMMA13_1*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.tmemA;
        out[2] = &o.URa;
        out[3] = &o.gdescB;
        out[4] = &o.URb;
        out[5] = &o.tmemC;
        out[6] = &o.URc;
        out[7] = &o.tmemE;
        out[8] = &o.URe;
        out[9] = &o.idesc;
        out[10] = &o.URh;
        out[11] = &o.URi;
        out[12] = &o.UPp;
        break;
    }
    case 577: {
        const auto& o = *static_cast<const DecodedUTCATOMSWS3*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.URb;
        break;
    }
    case 578: {
        const auto& o = *static_cast<const DecodedUTCSTSWS2*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URb;
        break;
    }
    case 579: {
        const auto& o = *static_cast<const DecodedUTCLDSWS2*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        break;
    }
    case 580: {
        const auto& o = *static_cast<const DecodedUTCSHIFT4*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.tmemB;
        out[2] = &o.URa;
        out[3] = &o.Sa_offset;
        break;
    }
    case 581: {
        const auto& o = *static_cast<const DecodedUTCCP6*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.tmemB;
        out[2] = &o.URa;
        out[3] = &o.Sa_offset;
        out[4] = &o.gdescB;
        out[5] = &o.URb;
        break;
    }
    case 582: {
        const auto& o = *static_cast<const DecodedSTT5*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.tmemC;
        out[2] = &o.URc;
        out[3] = &o.Sc_offset;
        out[4] = &o.Rb;
        break;
    }
    case 583: {
        const auto& o = *static_cast<const DecodedSTTM5*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.tmemC;
        out[2] = &o.URc;
        out[3] = &o.Sc_offset;
        out[4] = &o.Rb;
        break;
    }
    case 584: {
        const auto& o = *static_cast<const DecodedLDT5*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.Rd;
        out[2] = &o.tmemB;
        out[3] = &o.URb;
        out[4] = &o.Sb_offset;
        break;
    }
    case 585: {
        const auto& o = *static_cast<const DecodedLDTM5*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.Rd;
        out[2] = &o.tmemB;
        out[3] = &o.URb;
        out[4] = &o.Sb_offset;
        break;
    }
    case 586: {
        const auto& o = *static_cast<const DecodedTEX7*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd2;
        out[2] = &o.Rd;
        out[3] = &o.Ra;
        out[4] = &o.Rb;
        out[5] = &o.paramA;
        out[6] = &o.wmsk;
        break;
    }
    case 587: {
        const auto& o = *static_cast<const DecodedTLD47*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd2;
        out[2] = &o.Rd;
        out[3] = &o.Ra;
        out[4] = &o.Rb;
        out[5] = &o.paramA;
        out[6] = &o.wmsk;
        break;
    }
    case 588: {
        const auto& o = *static_cast<const DecodedTLD7*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd2;
        out[2] = &o.Rd;
        out[3] = &o.Ra;
        out[4] = &o.Rb;
        out[5] = &o.paramA;
        out[6] = &o.wmsk;
        break;
    }
    case 589: {
        const auto& o = *static_cast<const DecodedTXD7*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd2;
        out[2] = &o.Rd;
        out[3] = &o.Ra;
        out[4] = &o.Rb;
        out[5] = &o.paramA;
        out[6] = &o.wmsk;
        break;
    }
    case 590: {
        const auto& o = *static_cast<const DecodedUTCMXQMMA14_0*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.gdescA;
        out[2] = &o.URa;
        out[3] = &o.gdescB;
        out[4] = &o.URb;
        out[5] = &o.tmemC;
        out[6] = &o.URc;
        out[7] = &o.tmemE;
        out[8] = &o.URe;
        out[9] = &o.idesc;
        out[10] = &o.URh;
        out[11] = &o.tmemI;
        out[12] = &o.URi;
        out[13] = &o.UPp;
        break;
    }
    case 591: {
        const auto& o = *static_cast<const DecodedUTCMXQMMA14_1*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.tmemA;
        out[2] = &o.URa;
        out[3] = &o.gdescB;
        out[4] = &o.URb;
        out[5] = &o.tmemC;
        out[6] = &o.URc;
        out[7] = &o.tmemE;
        out[8] = &o.URe;
        out[9] = &o.idesc;
        out[10] = &o.URh;
        out[11] = &o.tmemI;
        out[12] = &o.URi;
        out[13] = &o.UPp;
        break;
    }
    case 592: {
        const auto& o = *static_cast<const DecodedUTCQMMA14_0*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.gdescA;
        out[2] = &o.URa;
        out[3] = &o.gdescB;
        out[4] = &o.URb;
        out[5] = &o.tmemC;
        out[6] = &o.URc;
        out[7] = &o.tmemE;
        out[8] = &o.URe;
        out[9] = &o.idesc;
        out[10] = &o.URh;
        out[11] = &o.tmemI;
        out[12] = &o.URi;
        out[13] = &o.UPp;
        break;
    }
    case 593: {
        const auto& o = *static_cast<const DecodedUTCQMMA14_1*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.tmemA;
        out[2] = &o.URa;
        out[3] = &o.gdescB;
        out[4] = &o.URb;
        out[5] = &o.tmemC;
        out[6] = &o.URc;
        out[7] = &o.tmemE;
        out[8] = &o.URe;
        out[9] = &o.idesc;
        out[10] = &o.URh;
        out[11] = &o.tmemI;
        out[12] = &o.URi;
        out[13] = &o.UPp;
        break;
    }
    case 594: {
        const auto& o = *static_cast<const DecodedSPMETADATA6*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Rb;
        out[2] = &o.Rc;
        out[3] = &o.vecidx;
        out[4] = &o.mask;
        out[5] = &o.destidx;
        break;
    }
    case 595: {
        const auto& o = *static_cast<const DecodedHFMA2_MMA4*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.b;
        out[3] = &o.c;
        break;
    }
    case 596: {
        const auto& o = *static_cast<const DecodedHFMA2_MMA5_0*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Sb;
        out[3] = &o.Sb1;
        out[4] = &o.Rc;
        break;
    }
    case 597: {
        const auto& o = *static_cast<const DecodedHFMA2_MMA5_1*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.b;
        out[3] = &o.c;
        out[4] = &o.Pp;
        break;
    }
    case 598: {
        const auto& o = *static_cast<const DecodedHFMA2_MMA5_2*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Rb;
        out[3] = &o.Sc;
        out[4] = &o.Sc1;
        break;
    }
    case 599: {
        const auto& o = *static_cast<const DecodedBMMA5*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Rb;
        out[3] = &o.Rc;
        out[4] = &o.UPp;
        break;
    }
    case 600: {
        const auto& o = *static_cast<const DecodedHFMA2_MMA6_0*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Sb;
        out[3] = &o.Sb1;
        out[4] = &o.Rc;
        out[5] = &o.Pp;
        break;
    }
    case 601: {
        const auto& o = *static_cast<const DecodedHFMA2_MMA6_1*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.Rb;
        out[3] = &o.Sc;
        out[4] = &o.Sc1;
        out[5] = &o.Pp;
        break;
    }
    case 602: {
        const auto& o = *static_cast<const DecodedRED3*>(inst);
        out[0] = &o.Ra;
        out[1] = &o.Ra_offset;
        out[2] = &o.Rb;
        break;
    }
    case 604: {
        const auto& o = *static_cast<const DecodedWARPGROUP2*>(inst);
        out[0] = &o.gsb;
        out[1] = &o.gsbcnt;
        break;
    }
    case 605: {
        const auto& o = *static_cast<const DecodedULDC5_0*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.Sa;
        out[3] = &o.Sa_bank;
        out[4] = &o.Sa_addr;
        break;
    }
    case 606: {
        const auto& o = *static_cast<const DecodedULDC5_1*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.Sa;
        out[3] = &o.URa;
        out[4] = &o.Sa_offset;
        break;
    }
    case 607: {
        const auto& o = *static_cast<const DecodedULDC5_2*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.URa;
        out[3] = &o.Sa_offset;
        out[4] = &o.UPx;
        break;
    }
    case 608: {
        const auto& o = *static_cast<const DecodedTEX10*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd2;
        out[2] = &o.Rd;
        out[3] = &o.Ra;
        out[4] = &o.Rb;
        out[5] = &o.bank5;
        out[6] = &o.hdrtblbase6;
        out[7] = &o.tid8;
        out[8] = &o.paramA;
        out[9] = &o.wmsk;
        break;
    }
    case 609: {
        const auto& o = *static_cast<const DecodedTLD410*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd2;
        out[2] = &o.Rd;
        out[3] = &o.Ra;
        out[4] = &o.Rb;
        out[5] = &o.bank5;
        out[6] = &o.hdrtblbase6;
        out[7] = &o.tid8;
        out[8] = &o.paramA;
        out[9] = &o.wmsk;
        break;
    }
    case 610: {
        const auto& o = *static_cast<const DecodedTLD10*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd2;
        out[2] = &o.Rd;
        out[3] = &o.Ra;
        out[4] = &o.Rb;
        out[5] = &o.bank5;
        out[6] = &o.hdrtblbase6;
        out[7] = &o.tid8;
        out[8] = &o.paramA;
        out[9] = &o.wmsk;
        break;
    }
    case 611: {
        const auto& o = *static_cast<const DecodedTMML8_0*>(inst);
        out[0] = &o.Rd2;
        out[1] = &o.Rd;
        out[2] = &o.Ra;
        out[3] = &o.Rb;
        out[4] = &o.bank5;
        out[5] = &o.tsPtrIdx;
        out[6] = &o.paramA;
        out[7] = &o.wmsk;
        break;
    }
    case 612: {
        const auto& o = *static_cast<const DecodedTMML8_1*>(inst);
        out[0] = &o.Rd2;
        out[1] = &o.Rd;
        out[2] = &o.Ra;
        out[3] = &o.Rb;
        out[4] = &o.URc;
        out[5] = &o.tid8;
        out[6] = &o.paramA;
        out[7] = &o.wmsk;
        break;
    }
    case 613: {
        const auto& o = *static_cast<const DecodedTMML9*>(inst);
        out[0] = &o.Rd2;
        out[1] = &o.Rd;
        out[2] = &o.Ra;
        out[3] = &o.Rb;
        out[4] = &o.bank5;
        out[5] = &o.hdrtblbase6;
        out[6] = &o.tid8;
        out[7] = &o.paramA;
        out[8] = &o.wmsk;
        break;
    }
    case 614: {
        const auto& o = *static_cast<const DecodedTXD10*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd2;
        out[2] = &o.Rd;
        out[3] = &o.Ra;
        out[4] = &o.Rb;
        out[5] = &o.bank5;
        out[6] = &o.hdrtblbase6;
        out[7] = &o.tid8;
        out[8] = &o.paramA;
        out[9] = &o.wmsk;
        break;
    }
    case 615: {
        const auto& o = *static_cast<const DecodedTXQ7_0*>(inst);
        out[0] = &o.Rd2;
        out[1] = &o.Rd;
        out[2] = &o.Ra;
        out[3] = &o.query;
        out[4] = &o.bank5;
        out[5] = &o.tsPtrIdx;
        out[6] = &o.wmsk;
        break;
    }
    case 616: {
        const auto& o = *static_cast<const DecodedTXQ7_1*>(inst);
        out[0] = &o.Rd2;
        out[1] = &o.Rd;
        out[2] = &o.Ra;
        out[3] = &o.query;
        out[4] = &o.URc;
        out[5] = &o.tid8;
        out[6] = &o.wmsk;
        break;
    }
    case 617: {
        const auto& o = *static_cast<const DecodedTXQ8*>(inst);
        out[0] = &o.Rd2;
        out[1] = &o.Rd;
        out[2] = &o.Ra;
        out[3] = &o.query;
        out[4] = &o.bank5;
        out[5] = &o.hdrtblbase6;
        out[6] = &o.tid8;
        out[7] = &o.wmsk;
        break;
    }
    case 618: {
        const auto& o = *static_cast<const DecodedFOOTPRINT8_0*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd2;
        out[2] = &o.Rd;
        out[3] = &o.Ra;
        out[4] = &o.Rb;
        out[5] = &o.bank5;
        out[6] = &o.tsPtrIdx;
        out[7] = &o.paramA;
        break;
    }
    case 619: {
        const auto& o = *static_cast<const DecodedFOOTPRINT8_1*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd2;
        out[2] = &o.Rd;
        out[3] = &o.Ra;
        out[4] = &o.Rb;
        out[5] = &o.URc;
        out[6] = &o.tid8;
        out[7] = &o.paramA;
        break;
    }
    case 620: {
        const auto& o = *static_cast<const DecodedFOOTPRINT9*>(inst);
        out[0] = &o.Pu;
        out[1] = &o.Rd2;
        out[2] = &o.Rd;
        out[3] = &o.Ra;
        out[4] = &o.Rb;
        out[5] = &o.bank5;
        out[6] = &o.hdrtblbase6;
        out[7] = &o.tid8;
        out[8] = &o.paramA;
        break;
    }
    case 621: {
        const auto& o = *static_cast<const DecodedCCTLT2*>(inst);
        out[0] = &o.Sb_bank;
        out[1] = &o.Sb_offset;
        break;
    }
    case 622: {
        const auto& o = *static_cast<const DecodedHGMMA7_0*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.gdesc;
        out[3] = &o.URb;
        out[4] = &o.Rc;
        out[5] = &o.UPp;
        out[6] = &o.gsb;
        break;
    }
    case 623: {
        const auto& o = *static_cast<const DecodedHGMMA7_1*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.gdesc;
        out[2] = &o.URa;
        out[3] = &o.Rb;
        out[4] = &o.Rc;
        out[5] = &o.UPp;
        out[6] = &o.gsb;
        break;
    }
    case 624: {
        const auto& o = *static_cast<const DecodedHGMMA9_0*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.gdesc;
        out[3] = &o.URb;
        out[4] = &o.Rc;
        out[5] = &o.UPp;
        out[6] = &o.Re;
        out[7] = &o.id;
        out[8] = &o.gsb;
        break;
    }
    case 625: {
        const auto& o = *static_cast<const DecodedHGMMA9_1*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.gdesc;
        out[2] = &o.URa;
        out[3] = &o.Rb;
        out[4] = &o.Rc;
        out[5] = &o.UPp;
        out[6] = &o.Re;
        out[7] = &o.id;
        out[8] = &o.gsb;
        break;
    }
    case 626: {
        const auto& o = *static_cast<const DecodedIGMMA7_0*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.gdesc;
        out[3] = &o.URb;
        out[4] = &o.Rc;
        out[5] = &o.UPp;
        out[6] = &o.gsb;
        break;
    }
    case 627: {
        const auto& o = *static_cast<const DecodedIGMMA7_1*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.gdesc;
        out[2] = &o.URa;
        out[3] = &o.Rb;
        out[4] = &o.Rc;
        out[5] = &o.UPp;
        out[6] = &o.gsb;
        break;
    }
    case 628: {
        const auto& o = *static_cast<const DecodedIGMMA9_0*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.gdesc;
        out[3] = &o.URb;
        out[4] = &o.Rc;
        out[5] = &o.UPp;
        out[6] = &o.Re;
        out[7] = &o.id;
        out[8] = &o.gsb;
        break;
    }
    case 629: {
        const auto& o = *static_cast<const DecodedIGMMA9_1*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.gdesc;
        out[2] = &o.URa;
        out[3] = &o.Rb;
        out[4] = &o.Rc;
        out[5] = &o.UPp;
        out[6] = &o.Re;
        out[7] = &o.id;
        out[8] = &o.gsb;
        break;
    }
    case 630: {
        const auto& o = *static_cast<const DecodedBGMMA7_0*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.gdesc;
        out[3] = &o.URb;
        out[4] = &o.Rc;
        out[5] = &o.UPp;
        out[6] = &o.gsb;
        break;
    }
    case 631: {
        const auto& o = *static_cast<const DecodedBGMMA7_1*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.gdesc;
        out[2] = &o.URa;
        out[3] = &o.Rb;
        out[4] = &o.Rc;
        out[5] = &o.UPp;
        out[6] = &o.gsb;
        break;
    }
    case 632: {
        const auto& o = *static_cast<const DecodedQGMMA7_0*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.gdesc;
        out[3] = &o.URb;
        out[4] = &o.Rc;
        out[5] = &o.UPp;
        out[6] = &o.gsb;
        break;
    }
    case 633: {
        const auto& o = *static_cast<const DecodedQGMMA7_1*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.gdesc;
        out[2] = &o.URa;
        out[3] = &o.Rb;
        out[4] = &o.Rc;
        out[5] = &o.UPp;
        out[6] = &o.gsb;
        break;
    }
    case 634: {
        const auto& o = *static_cast<const DecodedQGMMA9_0*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.Ra;
        out[2] = &o.gdesc;
        out[3] = &o.URb;
        out[4] = &o.Rc;
        out[5] = &o.UPp;
        out[6] = &o.Re;
        out[7] = &o.id;
        out[8] = &o.gsb;
        break;
    }
    case 635: {
        const auto& o = *static_cast<const DecodedQGMMA9_1*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.gdesc;
        out[2] = &o.URa;
        out[3] = &o.Rb;
        out[4] = &o.Rc;
        out[5] = &o.UPp;
        out[6] = &o.Re;
        out[7] = &o.id;
        out[8] = &o.gsb;
        break;
    }
    case 636: {
        const auto& o = *static_cast<const DecodedULDC4*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.URa;
        out[3] = &o.Sa_offset;
        break;
    }
    case 637: {
        const auto& o = *static_cast<const DecodedRED4*>(inst);
        out[0] = &o.Ra;
        out[1] = &o.Ra_URc;
        out[2] = &o.Ra_offset;
        out[3] = &o.Rb;
        break;
    }
    case 638: {
        const auto& o = *static_cast<const DecodedRED5*>(inst);
        out[0] = &o.memoryDescriptor;
        out[1] = &o.Ra_URc;
        out[2] = &o.Ra;
        out[3] = &o.Ra_offset;
        out[4] = &o.Rb;
        break;
    }
    case 639: {
        const auto& o = *static_cast<const DecodedHGMMA6*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.gdesc;
        out[2] = &o.URa;
        out[3] = &o.Rc;
        out[4] = &o.UPp;
        out[5] = &o.gsb;
        break;
    }
    case 640: {
        const auto& o = *static_cast<const DecodedHGMMA8*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.gdesc;
        out[2] = &o.URa;
        out[3] = &o.Rc;
        out[4] = &o.UPp;
        out[5] = &o.Re;
        out[6] = &o.id;
        out[7] = &o.gsb;
        break;
    }
    case 641: {
        const auto& o = *static_cast<const DecodedIGMMA6*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.gdesc;
        out[2] = &o.URa;
        out[3] = &o.Rc;
        out[4] = &o.UPp;
        out[5] = &o.gsb;
        break;
    }
    case 642: {
        const auto& o = *static_cast<const DecodedIGMMA8*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.gdesc;
        out[2] = &o.URa;
        out[3] = &o.Rc;
        out[4] = &o.UPp;
        out[5] = &o.Re;
        out[6] = &o.id;
        out[7] = &o.gsb;
        break;
    }
    case 643: {
        const auto& o = *static_cast<const DecodedBGMMA6*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.gdesc;
        out[2] = &o.URa;
        out[3] = &o.Rc;
        out[4] = &o.UPp;
        out[5] = &o.gsb;
        break;
    }
    case 644: {
        const auto& o = *static_cast<const DecodedQGMMA6*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.gdesc;
        out[2] = &o.URa;
        out[3] = &o.Rc;
        out[4] = &o.UPp;
        out[5] = &o.gsb;
        break;
    }
    case 645: {
        const auto& o = *static_cast<const DecodedQGMMA8*>(inst);
        out[0] = &o.Rd;
        out[1] = &o.gdesc;
        out[2] = &o.URa;
        out[3] = &o.Rc;
        out[4] = &o.UPp;
        out[5] = &o.Re;
        out[6] = &o.id;
        out[7] = &o.gsb;
        break;
    }
    case 646: {
        const auto& o = *static_cast<const DecodedULDC6*>(inst);
        out[0] = &o.UPg;
        out[1] = &o.URd;
        out[2] = &o.Sa;
        out[3] = &o.Sa_bank;
        out[4] = &o.URa;
        out[5] = &o.Sa_offset;
        break;
    }
    case 647: {
        const auto& o = *static_cast<const DecodedWARPGROUPSET1*>(inst);
        out[0] = &o.URb;
        break;
    }
    case 648: {
        const auto& o = *static_cast<const DecodedWARPGROUPSET2*>(inst);
        out[0] = &o.URb;
        out[1] = &o.gsb;
        break;
    }
    }
}

inline const OperandValue* operand_field(std::uint32_t vi,
                                         const DecodedInstruction* inst,
                                         std::uint16_t p) {
    if (!inst || vi >= isa::kNumVariants || p >= inst->n_ops ||
        p >= kShapeManifests[vi].n_ops) return nullptr;
    const OperandValue* f[16]{};
    fill_operand_fields(vi, inst, f);
    return f[p];
}

// Inspect only modifier fields present in this variant. A sibling
// in the same typed group can have a different set of modifiers.
inline std::optional<std::uint64_t> slot_value_by_variant(
    std::uint32_t vi, const DecodedInstruction* inst, const char* name) {
    if (!inst || !name || vi >= isa::kNumVariants) return std::nullopt;
    const auto& mf = kShapeManifests[vi];
    for (std::uint16_t i = 0; i < mf.n_ops; ++i) {
        if (std::strcmp(mf.ops[i].slot, name) != 0) continue;
        if (const auto* op = operand_field(vi, inst, i))
            return static_cast<std::uint64_t>(operand_value_as_i64(*op));
        return std::nullopt;
    }
    const auto& v = isa::kVariants[vi];
    bool present = false;
    for (std::uint16_t i = 0; i < v.nslots; ++i) {
        if (v.slots[i].modifier && std::strcmp(v.slots[i].name, name) == 0) {
            present = true;
            break;
        }
    }
    if (!present) return std::nullopt;
    switch (mf.group) {
    case 0: {
        const auto& o = *static_cast<const DecodedMOV2*>(inst);
        if (std::strcmp(name, "size") == 0)
            return static_cast<std::uint64_t>(o.size);
        if (std::strcmp(name, "nonconformity") == 0)
            return static_cast<std::uint64_t>(o.nonconformity);
        break;
    }
    case 2: {
        const auto& o = *static_cast<const DecodedP2R4*>(inst);
        if (std::strcmp(name, "insert") == 0)
            return static_cast<std::uint64_t>(o.insert);
        break;
    }
    case 3: {
        const auto& o = *static_cast<const DecodedR2P3*>(inst);
        if (std::strcmp(name, "a_bsel") == 0)
            return static_cast<std::uint64_t>(o.a_bsel);
        break;
    }
    case 4: {
        const auto& o = *static_cast<const DecodedSEL4*>(inst);
        if (std::strcmp(name, "size") == 0)
            return static_cast<std::uint64_t>(o.size);
        break;
    }
    case 5: {
        const auto& o = *static_cast<const DecodedFSEL4*>(inst);
        if (std::strcmp(name, "ftz") == 0)
            return static_cast<std::uint64_t>(o.ftz);
        break;
    }
    case 6: {
        const auto& o = *static_cast<const DecodedFMNMX4*>(inst);
        if (std::strcmp(name, "ftz") == 0)
            return static_cast<std::uint64_t>(o.ftz);
        if (std::strcmp(name, "nan") == 0)
            return static_cast<std::uint64_t>(o.nan);
        if (std::strcmp(name, "xorsign") == 0)
            return static_cast<std::uint64_t>(o.xorsign);
        break;
    }
    case 7: {
        const auto& o = *static_cast<const DecodedFMNMX5*>(inst);
        if (std::strcmp(name, "ftz") == 0)
            return static_cast<std::uint64_t>(o.ftz);
        if (std::strcmp(name, "nan") == 0)
            return static_cast<std::uint64_t>(o.nan);
        if (std::strcmp(name, "xorsign") == 0)
            return static_cast<std::uint64_t>(o.xorsign);
        if (std::strcmp(name, "is_A") == 0)
            return static_cast<std::uint64_t>(o.is_A);
        break;
    }
    case 8: {
        const auto& o = *static_cast<const DecodedFSET4*>(inst);
        if (std::strcmp(name, "bf") == 0)
            return static_cast<std::uint64_t>(o.bf);
        if (std::strcmp(name, "fcomp") == 0)
            return static_cast<std::uint64_t>(o.fcomp);
        if (std::strcmp(name, "ftz") == 0)
            return static_cast<std::uint64_t>(o.ftz);
        if (std::strcmp(name, "bop") == 0)
            return static_cast<std::uint64_t>(o.bop);
        break;
    }
    case 9: {
        const auto& o = *static_cast<const DecodedFSET3*>(inst);
        if (std::strcmp(name, "bf") == 0)
            return static_cast<std::uint64_t>(o.bf);
        if (std::strcmp(name, "fcomp") == 0)
            return static_cast<std::uint64_t>(o.fcomp);
        if (std::strcmp(name, "ftz") == 0)
            return static_cast<std::uint64_t>(o.ftz);
        break;
    }
    case 10: {
        const auto& o = *static_cast<const DecodedFSETP5*>(inst);
        if (std::strcmp(name, "fcomp") == 0)
            return static_cast<std::uint64_t>(o.fcomp);
        if (std::strcmp(name, "ftz") == 0)
            return static_cast<std::uint64_t>(o.ftz);
        if (std::strcmp(name, "bop") == 0)
            return static_cast<std::uint64_t>(o.bop);
        break;
    }
    case 11: {
        const auto& o = *static_cast<const DecodedFSETP3*>(inst);
        if (std::strcmp(name, "fcomp") == 0)
            return static_cast<std::uint64_t>(o.fcomp);
        if (std::strcmp(name, "ftz") == 0)
            return static_cast<std::uint64_t>(o.ftz);
        break;
    }
    case 12: {
        const auto& o = *static_cast<const DecodedISETP6*>(inst);
        if (std::strcmp(name, "icmp") == 0)
            return static_cast<std::uint64_t>(o.icmp);
        if (std::strcmp(name, "fmt") == 0)
            return static_cast<std::uint64_t>(o.fmt);
        if (std::strcmp(name, "bop") == 0)
            return static_cast<std::uint64_t>(o.bop);
        if (std::strcmp(name, "ex") == 0)
            return static_cast<std::uint64_t>(o.ex);
        break;
    }
    case 13: {
        const auto& o = *static_cast<const DecodedISETP5*>(inst);
        if (std::strcmp(name, "icmp") == 0)
            return static_cast<std::uint64_t>(o.icmp);
        if (std::strcmp(name, "fmt") == 0)
            return static_cast<std::uint64_t>(o.fmt);
        if (std::strcmp(name, "bop") == 0)
            return static_cast<std::uint64_t>(o.bop);
        break;
    }
    case 14: {
        const auto& o = *static_cast<const DecodedISETP4*>(inst);
        if (std::strcmp(name, "icmp") == 0)
            return static_cast<std::uint64_t>(o.icmp);
        if (std::strcmp(name, "fmt") == 0)
            return static_cast<std::uint64_t>(o.fmt);
        if (std::strcmp(name, "ex") == 0)
            return static_cast<std::uint64_t>(o.ex);
        break;
    }
    case 15: {
        const auto& o = *static_cast<const DecodedISETP3*>(inst);
        if (std::strcmp(name, "icmp") == 0)
            return static_cast<std::uint64_t>(o.icmp);
        if (std::strcmp(name, "fmt") == 0)
            return static_cast<std::uint64_t>(o.fmt);
        break;
    }
    case 17: {
        const auto& o = *static_cast<const DecodedIADD38*>(inst);
        if (std::strcmp(name, "X") == 0)
            return static_cast<std::uint64_t>(o.X);
        break;
    }
    case 19: {
        const auto& o = *static_cast<const DecodedLEA6_0*>(inst);
        if (std::strcmp(name, "hilo") == 0)
            return static_cast<std::uint64_t>(o.hilo);
        break;
    }
    case 20: {
        const auto& o = *static_cast<const DecodedLEA6_1*>(inst);
        if (std::strcmp(name, "hilo") == 0)
            return static_cast<std::uint64_t>(o.hilo);
        if (std::strcmp(name, "X") == 0)
            return static_cast<std::uint64_t>(o.X);
        if (std::strcmp(name, "sx32") == 0)
            return static_cast<std::uint64_t>(o.sx32);
        break;
    }
    case 21: {
        const auto& o = *static_cast<const DecodedLEA5*>(inst);
        if (std::strcmp(name, "hilo") == 0)
            return static_cast<std::uint64_t>(o.hilo);
        if (std::strcmp(name, "sx32") == 0)
            return static_cast<std::uint64_t>(o.sx32);
        break;
    }
    case 22: {
        const auto& o = *static_cast<const DecodedLEA7*>(inst);
        if (std::strcmp(name, "hilo") == 0)
            return static_cast<std::uint64_t>(o.hilo);
        if (std::strcmp(name, "X") == 0)
            return static_cast<std::uint64_t>(o.X);
        break;
    }
    case 23: {
        const auto& o = *static_cast<const DecodedLOP5*>(inst);
        if (std::strcmp(name, "lop") == 0)
            return static_cast<std::uint64_t>(o.lop);
        if (std::strcmp(name, "pop") == 0)
            return static_cast<std::uint64_t>(o.pop);
        break;
    }
    case 24: {
        const auto& o = *static_cast<const DecodedLOP4*>(inst);
        if (std::strcmp(name, "lop") == 0)
            return static_cast<std::uint64_t>(o.lop);
        break;
    }
    case 25: {
        const auto& o = *static_cast<const DecodedLOP37*>(inst);
        if (std::strcmp(name, "lut") == 0)
            return static_cast<std::uint64_t>(o.lut);
        if (std::strcmp(name, "pop") == 0)
            return static_cast<std::uint64_t>(o.pop);
        break;
    }
    case 26: {
        const auto& o = *static_cast<const DecodedLOP36_0*>(inst);
        if (std::strcmp(name, "lop") == 0)
            return static_cast<std::uint64_t>(o.lop);
        if (std::strcmp(name, "pop") == 0)
            return static_cast<std::uint64_t>(o.pop);
        break;
    }
    case 27: {
        const auto& o = *static_cast<const DecodedLOP36_1*>(inst);
        if (std::strcmp(name, "lut") == 0)
            return static_cast<std::uint64_t>(o.lut);
        break;
    }
    case 28: {
        const auto& o = *static_cast<const DecodedLOP35*>(inst);
        if (std::strcmp(name, "lop") == 0)
            return static_cast<std::uint64_t>(o.lop);
        break;
    }
    case 30: {
        const auto& o = *static_cast<const DecodedPRMT4*>(inst);
        if (std::strcmp(name, "pmode") == 0)
            return static_cast<std::uint64_t>(o.pmode);
        break;
    }
    case 31: {
        const auto& o = *static_cast<const DecodedIMNMX7*>(inst);
        if (std::strcmp(name, "fmt") == 0)
            return static_cast<std::uint64_t>(o.fmt);
        break;
    }
    case 32: {
        const auto& o = *static_cast<const DecodedIMNMX6*>(inst);
        if (std::strcmp(name, "fmt") == 0)
            return static_cast<std::uint64_t>(o.fmt);
        break;
    }
    case 33: {
        const auto& o = *static_cast<const DecodedSHF4*>(inst);
        if (std::strcmp(name, "dir") == 0)
            return static_cast<std::uint64_t>(o.dir);
        if (std::strcmp(name, "cw") == 0)
            return static_cast<std::uint64_t>(o.cw);
        if (std::strcmp(name, "fmt") == 0)
            return static_cast<std::uint64_t>(o.fmt);
        if (std::strcmp(name, "hilo") == 0)
            return static_cast<std::uint64_t>(o.hilo);
        if (std::strcmp(name, "xor") == 0)
            return static_cast<std::uint64_t>(o.xor_);
        break;
    }
    case 34: {
        const auto& o = *static_cast<const DecodedSHL3_0*>(inst);
        if (std::strcmp(name, "cw") == 0)
            return static_cast<std::uint64_t>(o.cw);
        break;
    }
    case 35: {
        const auto& o = *static_cast<const DecodedSHL3_1*>(inst);
        if (std::strcmp(name, "cw") == 0)
            return static_cast<std::uint64_t>(o.cw);
        break;
    }
    case 36: {
        const auto& o = *static_cast<const DecodedSHR3*>(inst);
        if (std::strcmp(name, "cw") == 0)
            return static_cast<std::uint64_t>(o.cw);
        if (std::strcmp(name, "fmt") == 0)
            return static_cast<std::uint64_t>(o.fmt);
        break;
    }
    case 37: {
        const auto& o = *static_cast<const DecodedSGXT3*>(inst);
        if (std::strcmp(name, "cw") == 0)
            return static_cast<std::uint64_t>(o.cw);
        if (std::strcmp(name, "fmt") == 0)
            return static_cast<std::uint64_t>(o.fmt);
        break;
    }
    case 38: {
        const auto& o = *static_cast<const DecodedBMSK3*>(inst);
        if (std::strcmp(name, "cw") == 0)
            return static_cast<std::uint64_t>(o.cw);
        break;
    }
    case 39: {
        const auto& o = *static_cast<const DecodedPLOP35_0*>(inst);
        if (std::strcmp(name, "lut") == 0)
            return static_cast<std::uint64_t>(o.lut);
        break;
    }
    case 40: {
        const auto& o = *static_cast<const DecodedPLOP35_1*>(inst);
        if (std::strcmp(name, "lut") == 0)
            return static_cast<std::uint64_t>(o.lut);
        break;
    }
    case 41: {
        const auto& o = *static_cast<const DecodedPLOP35_2*>(inst);
        if (std::strcmp(name, "lut") == 0)
            return static_cast<std::uint64_t>(o.lut);
        if (std::strcmp(name, "sign_b") == 0)
            return static_cast<std::uint64_t>(o.sign_b);
        if (std::strcmp(name, "sign") == 0)
            return static_cast<std::uint64_t>(o.sign);
        break;
    }
    case 42: {
        const auto& o = *static_cast<const DecodedPLOP35_3*>(inst);
        if (std::strcmp(name, "lut") == 0)
            return static_cast<std::uint64_t>(o.lut);
        if (std::strcmp(name, "sign_b") == 0)
            return static_cast<std::uint64_t>(o.sign_b);
        if (std::strcmp(name, "sign_c") == 0)
            return static_cast<std::uint64_t>(o.sign_c);
        if (std::strcmp(name, "sign") == 0)
            return static_cast<std::uint64_t>(o.sign);
        break;
    }
    case 43: {
        const auto& o = *static_cast<const DecodedPLOP35_4*>(inst);
        if (std::strcmp(name, "lut") == 0)
            return static_cast<std::uint64_t>(o.lut);
        if (std::strcmp(name, "sign_a") == 0)
            return static_cast<std::uint64_t>(o.sign_a);
        if (std::strcmp(name, "sign_b") == 0)
            return static_cast<std::uint64_t>(o.sign_b);
        if (std::strcmp(name, "sign_c") == 0)
            return static_cast<std::uint64_t>(o.sign_c);
        if (std::strcmp(name, "sign") == 0)
            return static_cast<std::uint64_t>(o.sign);
        break;
    }
    case 44: {
        const auto& o = *static_cast<const DecodedPLOP37_0*>(inst);
        if (std::strcmp(name, "lut") == 0)
            return static_cast<std::uint64_t>(o.lut);
        break;
    }
    case 45: {
        const auto& o = *static_cast<const DecodedPLOP37_1*>(inst);
        if (std::strcmp(name, "lut") == 0)
            return static_cast<std::uint64_t>(o.lut);
        break;
    }
    case 46: {
        const auto& o = *static_cast<const DecodedPLOP37_2*>(inst);
        if (std::strcmp(name, "lut") == 0)
            return static_cast<std::uint64_t>(o.lut);
        if (std::strcmp(name, "sign_b") == 0)
            return static_cast<std::uint64_t>(o.sign_b);
        if (std::strcmp(name, "sign") == 0)
            return static_cast<std::uint64_t>(o.sign);
        break;
    }
    case 47: {
        const auto& o = *static_cast<const DecodedPLOP37_3*>(inst);
        if (std::strcmp(name, "lut") == 0)
            return static_cast<std::uint64_t>(o.lut);
        if (std::strcmp(name, "sign_b") == 0)
            return static_cast<std::uint64_t>(o.sign_b);
        if (std::strcmp(name, "sign_c") == 0)
            return static_cast<std::uint64_t>(o.sign_c);
        if (std::strcmp(name, "sign") == 0)
            return static_cast<std::uint64_t>(o.sign);
        break;
    }
    case 48: {
        const auto& o = *static_cast<const DecodedPLOP37_4*>(inst);
        if (std::strcmp(name, "lut") == 0)
            return static_cast<std::uint64_t>(o.lut);
        if (std::strcmp(name, "sign_a") == 0)
            return static_cast<std::uint64_t>(o.sign_a);
        if (std::strcmp(name, "sign_b") == 0)
            return static_cast<std::uint64_t>(o.sign_b);
        if (std::strcmp(name, "sign_c") == 0)
            return static_cast<std::uint64_t>(o.sign_c);
        if (std::strcmp(name, "sign") == 0)
            return static_cast<std::uint64_t>(o.sign);
        break;
    }
    case 49: {
        const auto& o = *static_cast<const DecodedFMUL3*>(inst);
        if (std::strcmp(name, "fmz") == 0)
            return static_cast<std::uint64_t>(o.fmz);
        if (std::strcmp(name, "scale") == 0)
            return static_cast<std::uint64_t>(o.scale);
        if (std::strcmp(name, "rnd") == 0)
            return static_cast<std::uint64_t>(o.rnd);
        if (std::strcmp(name, "sat") == 0)
            return static_cast<std::uint64_t>(o.sat);
        break;
    }
    case 50: {
        const auto& o = *static_cast<const DecodedFADD3*>(inst);
        if (std::strcmp(name, "ftz") == 0)
            return static_cast<std::uint64_t>(o.ftz);
        if (std::strcmp(name, "rnd") == 0)
            return static_cast<std::uint64_t>(o.rnd);
        if (std::strcmp(name, "sat") == 0)
            return static_cast<std::uint64_t>(o.sat);
        break;
    }
    case 51: {
        const auto& o = *static_cast<const DecodedFHADD3*>(inst);
        if (std::strcmp(name, "mode16") == 0)
            return static_cast<std::uint64_t>(o.mode16);
        if (std::strcmp(name, "rnd") == 0)
            return static_cast<std::uint64_t>(o.rnd);
        if (std::strcmp(name, "sat") == 0)
            return static_cast<std::uint64_t>(o.sat);
        if (std::strcmp(name, "extract_a") == 0)
            return static_cast<std::uint64_t>(o.extract_a);
        break;
    }
    case 52: {
        const auto& o = *static_cast<const DecodedFFMA4*>(inst);
        if (std::strcmp(name, "fmz") == 0)
            return static_cast<std::uint64_t>(o.fmz);
        if (std::strcmp(name, "rnd") == 0)
            return static_cast<std::uint64_t>(o.rnd);
        if (std::strcmp(name, "sat") == 0)
            return static_cast<std::uint64_t>(o.sat);
        break;
    }
    case 53: {
        const auto& o = *static_cast<const DecodedFHFMA4*>(inst);
        if (std::strcmp(name, "mode16") == 0)
            return static_cast<std::uint64_t>(o.mode16);
        if (std::strcmp(name, "rnd") == 0)
            return static_cast<std::uint64_t>(o.rnd);
        if (std::strcmp(name, "sat") == 0)
            return static_cast<std::uint64_t>(o.sat);
        if (std::strcmp(name, "extract_a") == 0)
            return static_cast<std::uint64_t>(o.extract_a);
        if (std::strcmp(name, "extract_b") == 0)
            return static_cast<std::uint64_t>(o.extract_b);
        break;
    }
    case 54: {
        const auto& o = *static_cast<const DecodedIMAD4*>(inst);
        if (std::strcmp(name, "wide") == 0)
            return static_cast<std::uint64_t>(o.wide);
        if (std::strcmp(name, "fmt") == 0)
            return static_cast<std::uint64_t>(o.fmt);
        if (std::strcmp(name, "pseudo_opcode") == 0)
            return static_cast<std::uint64_t>(o.pseudo_opcode);
        break;
    }
    case 55: {
        const auto& o = *static_cast<const DecodedIMAD5_0*>(inst);
        if (std::strcmp(name, "wide") == 0)
            return static_cast<std::uint64_t>(o.wide);
        if (std::strcmp(name, "fmt") == 0)
            return static_cast<std::uint64_t>(o.fmt);
        if (std::strcmp(name, "pseudo_opcode") == 0)
            return static_cast<std::uint64_t>(o.pseudo_opcode);
        break;
    }
    case 56: {
        const auto& o = *static_cast<const DecodedIMAD5_1*>(inst);
        if (std::strcmp(name, "wide") == 0)
            return static_cast<std::uint64_t>(o.wide);
        if (std::strcmp(name, "pseudo_opcode") == 0)
            return static_cast<std::uint64_t>(o.pseudo_opcode);
        if (std::strcmp(name, "fmt") == 0)
            return static_cast<std::uint64_t>(o.fmt);
        break;
    }
    case 57: {
        const auto& o = *static_cast<const DecodedIMAD5_2*>(inst);
        if (std::strcmp(name, "wide") == 0)
            return static_cast<std::uint64_t>(o.wide);
        if (std::strcmp(name, "pseudo_opcode") == 0)
            return static_cast<std::uint64_t>(o.pseudo_opcode);
        if (std::strcmp(name, "fmt") == 0)
            return static_cast<std::uint64_t>(o.fmt);
        break;
    }
    case 58: {
        const auto& o = *static_cast<const DecodedIMAD5_3*>(inst);
        if (std::strcmp(name, "wide") == 0)
            return static_cast<std::uint64_t>(o.wide);
        if (std::strcmp(name, "pseudo_opcode") == 0)
            return static_cast<std::uint64_t>(o.pseudo_opcode);
        if (std::strcmp(name, "fmt") == 0)
            return static_cast<std::uint64_t>(o.fmt);
        break;
    }
    case 59: {
        const auto& o = *static_cast<const DecodedIMAD5_4*>(inst);
        if (std::strcmp(name, "wide") == 0)
            return static_cast<std::uint64_t>(o.wide);
        if (std::strcmp(name, "fmt") == 0)
            return static_cast<std::uint64_t>(o.fmt);
        if (std::strcmp(name, "X") == 0)
            return static_cast<std::uint64_t>(o.X);
        if (std::strcmp(name, "pseudo_opcode") == 0)
            return static_cast<std::uint64_t>(o.pseudo_opcode);
        break;
    }
    case 60: {
        const auto& o = *static_cast<const DecodedIMAD5_5*>(inst);
        if (std::strcmp(name, "wide") == 0)
            return static_cast<std::uint64_t>(o.wide);
        if (std::strcmp(name, "pseudo_opcode") == 0)
            return static_cast<std::uint64_t>(o.pseudo_opcode);
        if (std::strcmp(name, "fmt") == 0)
            return static_cast<std::uint64_t>(o.fmt);
        break;
    }
    case 61: {
        const auto& o = *static_cast<const DecodedIMAD5_6*>(inst);
        if (std::strcmp(name, "wide") == 0)
            return static_cast<std::uint64_t>(o.wide);
        if (std::strcmp(name, "pseudo_opcode") == 0)
            return static_cast<std::uint64_t>(o.pseudo_opcode);
        if (std::strcmp(name, "fmt") == 0)
            return static_cast<std::uint64_t>(o.fmt);
        break;
    }
    case 62: {
        const auto& o = *static_cast<const DecodedIMUL3*>(inst);
        if (std::strcmp(name, "wide") == 0)
            return static_cast<std::uint64_t>(o.wide);
        if (std::strcmp(name, "fmt") == 0)
            return static_cast<std::uint64_t>(o.fmt);
        break;
    }
    case 63: {
        const auto& o = *static_cast<const DecodedIMAD6*>(inst);
        if (std::strcmp(name, "wide") == 0)
            return static_cast<std::uint64_t>(o.wide);
        if (std::strcmp(name, "fmt") == 0)
            return static_cast<std::uint64_t>(o.fmt);
        if (std::strcmp(name, "X") == 0)
            return static_cast<std::uint64_t>(o.X);
        if (std::strcmp(name, "pseudo_opcode") == 0)
            return static_cast<std::uint64_t>(o.pseudo_opcode);
        break;
    }
    case 64: {
        const auto& o = *static_cast<const DecodedIMUL4*>(inst);
        if (std::strcmp(name, "wide") == 0)
            return static_cast<std::uint64_t>(o.wide);
        if (std::strcmp(name, "fmt") == 0)
            return static_cast<std::uint64_t>(o.fmt);
        break;
    }
    case 65: {
        const auto& o = *static_cast<const DecodedIMUL4_0*>(inst);
        if (std::strcmp(name, "wide") == 0)
            return static_cast<std::uint64_t>(o.wide);
        if (std::strcmp(name, "xor") == 0)
            return static_cast<std::uint64_t>(o.xor_);
        if (std::strcmp(name, "fmt") == 0)
            return static_cast<std::uint64_t>(o.fmt);
        break;
    }
    case 66: {
        const auto& o = *static_cast<const DecodedIDP4*>(inst);
        if (std::strcmp(name, "mode") == 0)
            return static_cast<std::uint64_t>(o.mode);
        if (std::strcmp(name, "SrcAFmt") == 0)
            return static_cast<std::uint64_t>(o.SrcAFmt);
        if (std::strcmp(name, "SrcBFmt") == 0)
            return static_cast<std::uint64_t>(o.SrcBFmt);
        break;
    }
    case 67: {
        const auto& o = *static_cast<const DecodedIDP4A4*>(inst);
        if (std::strcmp(name, "SrcAFmt") == 0)
            return static_cast<std::uint64_t>(o.SrcAFmt);
        if (std::strcmp(name, "SrcBFmt") == 0)
            return static_cast<std::uint64_t>(o.SrcBFmt);
        break;
    }
    case 68: {
        const auto& o = *static_cast<const DecodedDMUL3*>(inst);
        if (std::strcmp(name, "rnd") == 0)
            return static_cast<std::uint64_t>(o.rnd);
        break;
    }
    case 69: {
        const auto& o = *static_cast<const DecodedDADD3*>(inst);
        if (std::strcmp(name, "rnd") == 0)
            return static_cast<std::uint64_t>(o.rnd);
        break;
    }
    case 70: {
        const auto& o = *static_cast<const DecodedDSETP5*>(inst);
        if (std::strcmp(name, "test") == 0)
            return static_cast<std::uint64_t>(o.test);
        if (std::strcmp(name, "bop") == 0)
            return static_cast<std::uint64_t>(o.bop);
        break;
    }
    case 71: {
        const auto& o = *static_cast<const DecodedDSETP3*>(inst);
        if (std::strcmp(name, "test") == 0)
            return static_cast<std::uint64_t>(o.test);
        break;
    }
    case 72: {
        const auto& o = *static_cast<const DecodedDFMA4*>(inst);
        if (std::strcmp(name, "rnd") == 0)
            return static_cast<std::uint64_t>(o.rnd);
        break;
    }
    case 73: {
        const auto& o = *static_cast<const DecodedCLMAD4*>(inst);
        if (std::strcmp(name, "hilo") == 0)
            return static_cast<std::uint64_t>(o.hilo);
        break;
    }
    case 74: {
        const auto& o = *static_cast<const DecodedHADD23*>(inst);
        if (std::strcmp(name, "ofmt") == 0)
            return static_cast<std::uint64_t>(o.ofmt);
        if (std::strcmp(name, "ftz") == 0)
            return static_cast<std::uint64_t>(o.ftz);
        if (std::strcmp(name, "sat") == 0)
            return static_cast<std::uint64_t>(o.sat);
        if (std::strcmp(name, "iswzA") == 0)
            return static_cast<std::uint64_t>(o.iswzA);
        if (std::strcmp(name, "iswzB_as_C") == 0)
            return static_cast<std::uint64_t>(o.iswzB_as_C);
        if (std::strcmp(name, "iswzB") == 0)
            return static_cast<std::uint64_t>(o.iswzB);
        break;
    }
    case 75: {
        const auto& o = *static_cast<const DecodedHFMA24*>(inst);
        if (std::strcmp(name, "ofmt") == 0)
            return static_cast<std::uint64_t>(o.ofmt);
        if (std::strcmp(name, "fmz") == 0)
            return static_cast<std::uint64_t>(o.fmz);
        if (std::strcmp(name, "satrelu") == 0)
            return static_cast<std::uint64_t>(o.satrelu);
        if (std::strcmp(name, "iswzA") == 0)
            return static_cast<std::uint64_t>(o.iswzA);
        if (std::strcmp(name, "iswzB") == 0)
            return static_cast<std::uint64_t>(o.iswzB);
        if (std::strcmp(name, "iswzC") == 0)
            return static_cast<std::uint64_t>(o.iswzC);
        if (std::strcmp(name, "MMA") == 0)
            return static_cast<std::uint64_t>(o.MMA);
        if (std::strcmp(name, "iswzA_forced_H1_H0") == 0)
            return static_cast<std::uint64_t>(o.iswzA_forced_H1_H0);
        if (std::strcmp(name, "iswzB_forced_H1_H0") == 0)
            return static_cast<std::uint64_t>(o.iswzB_forced_H1_H0);
        if (std::strcmp(name, "iswzC_forced_H1_H0") == 0)
            return static_cast<std::uint64_t>(o.iswzC_forced_H1_H0);
        if (std::strcmp(name, "iswzC_as_B") == 0)
            return static_cast<std::uint64_t>(o.iswzC_as_B);
        if (std::strcmp(name, "iswzB_as_C") == 0)
            return static_cast<std::uint64_t>(o.iswzB_as_C);
        if (std::strcmp(name, "iswzC_as_B_forced_H1_H0") == 0)
            return static_cast<std::uint64_t>(o.iswzC_as_B_forced_H1_H0);
        if (std::strcmp(name, "iswzB_as_C_forced_H1_H0") == 0)
            return static_cast<std::uint64_t>(o.iswzB_as_C_forced_H1_H0);
        break;
    }
    case 76: {
        const auto& o = *static_cast<const DecodedHFMA25_0*>(inst);
        if (std::strcmp(name, "ofmt") == 0)
            return static_cast<std::uint64_t>(o.ofmt);
        if (std::strcmp(name, "fmz") == 0)
            return static_cast<std::uint64_t>(o.fmz);
        if (std::strcmp(name, "satrelu") == 0)
            return static_cast<std::uint64_t>(o.satrelu);
        if (std::strcmp(name, "iswzA") == 0)
            return static_cast<std::uint64_t>(o.iswzA);
        if (std::strcmp(name, "iswzC") == 0)
            return static_cast<std::uint64_t>(o.iswzC);
        if (std::strcmp(name, "MMA") == 0)
            return static_cast<std::uint64_t>(o.MMA);
        if (std::strcmp(name, "iswzA_forced_H1_H0") == 0)
            return static_cast<std::uint64_t>(o.iswzA_forced_H1_H0);
        if (std::strcmp(name, "iswzC_forced_H1_H0") == 0)
            return static_cast<std::uint64_t>(o.iswzC_forced_H1_H0);
        break;
    }
    case 77: {
        const auto& o = *static_cast<const DecodedHFMA25_1*>(inst);
        if (std::strcmp(name, "MMA") == 0)
            return static_cast<std::uint64_t>(o.MMA);
        if (std::strcmp(name, "ofmt") == 0)
            return static_cast<std::uint64_t>(o.ofmt);
        if (std::strcmp(name, "fmz") == 0)
            return static_cast<std::uint64_t>(o.fmz);
        if (std::strcmp(name, "satrelu") == 0)
            return static_cast<std::uint64_t>(o.satrelu);
        if (std::strcmp(name, "iswzA_forced_H1_H0") == 0)
            return static_cast<std::uint64_t>(o.iswzA_forced_H1_H0);
        if (std::strcmp(name, "iswzB_forced_H1_H0") == 0)
            return static_cast<std::uint64_t>(o.iswzB_forced_H1_H0);
        if (std::strcmp(name, "iswzC_forced_H1_H0") == 0)
            return static_cast<std::uint64_t>(o.iswzC_forced_H1_H0);
        if (std::strcmp(name, "iswzA") == 0)
            return static_cast<std::uint64_t>(o.iswzA);
        if (std::strcmp(name, "iswzB") == 0)
            return static_cast<std::uint64_t>(o.iswzB);
        if (std::strcmp(name, "iswzC") == 0)
            return static_cast<std::uint64_t>(o.iswzC);
        if (std::strcmp(name, "iswzC_as_B_forced_H1_H0") == 0)
            return static_cast<std::uint64_t>(o.iswzC_as_B_forced_H1_H0);
        if (std::strcmp(name, "iswzB_as_C_forced_H1_H0") == 0)
            return static_cast<std::uint64_t>(o.iswzB_as_C_forced_H1_H0);
        if (std::strcmp(name, "iswzC_as_B") == 0)
            return static_cast<std::uint64_t>(o.iswzC_as_B);
        if (std::strcmp(name, "iswzB_as_C") == 0)
            return static_cast<std::uint64_t>(o.iswzB_as_C);
        break;
    }
    case 78: {
        const auto& o = *static_cast<const DecodedHFMA25_2*>(inst);
        if (std::strcmp(name, "ofmt") == 0)
            return static_cast<std::uint64_t>(o.ofmt);
        if (std::strcmp(name, "fmz") == 0)
            return static_cast<std::uint64_t>(o.fmz);
        if (std::strcmp(name, "satrelu") == 0)
            return static_cast<std::uint64_t>(o.satrelu);
        if (std::strcmp(name, "iswzA") == 0)
            return static_cast<std::uint64_t>(o.iswzA);
        if (std::strcmp(name, "iswzC_as_B") == 0)
            return static_cast<std::uint64_t>(o.iswzC_as_B);
        if (std::strcmp(name, "MMA") == 0)
            return static_cast<std::uint64_t>(o.MMA);
        if (std::strcmp(name, "iswzA_forced_H1_H0") == 0)
            return static_cast<std::uint64_t>(o.iswzA_forced_H1_H0);
        if (std::strcmp(name, "iswzC_as_B_forced_H1_H0") == 0)
            return static_cast<std::uint64_t>(o.iswzC_as_B_forced_H1_H0);
        break;
    }
    case 79: {
        const auto& o = *static_cast<const DecodedHMUL23*>(inst);
        if (std::strcmp(name, "ofmt") == 0)
            return static_cast<std::uint64_t>(o.ofmt);
        if (std::strcmp(name, "fmz") == 0)
            return static_cast<std::uint64_t>(o.fmz);
        if (std::strcmp(name, "sat") == 0)
            return static_cast<std::uint64_t>(o.sat);
        if (std::strcmp(name, "iswzA") == 0)
            return static_cast<std::uint64_t>(o.iswzA);
        if (std::strcmp(name, "iswzB") == 0)
            return static_cast<std::uint64_t>(o.iswzB);
        break;
    }
    case 80: {
        const auto& o = *static_cast<const DecodedHSET24_0*>(inst);
        if (std::strcmp(name, "ofmt") == 0)
            return static_cast<std::uint64_t>(o.ofmt);
        if (std::strcmp(name, "bval") == 0)
            return static_cast<std::uint64_t>(o.bval);
        if (std::strcmp(name, "cmp") == 0)
            return static_cast<std::uint64_t>(o.cmp);
        if (std::strcmp(name, "ftz") == 0)
            return static_cast<std::uint64_t>(o.ftz);
        if (std::strcmp(name, "bop") == 0)
            return static_cast<std::uint64_t>(o.bop);
        if (std::strcmp(name, "iswzA") == 0)
            return static_cast<std::uint64_t>(o.iswzA);
        if (std::strcmp(name, "iswzB_as_C") == 0)
            return static_cast<std::uint64_t>(o.iswzB_as_C);
        if (std::strcmp(name, "iswzB") == 0)
            return static_cast<std::uint64_t>(o.iswzB);
        break;
    }
    case 81: {
        const auto& o = *static_cast<const DecodedHSET24_1*>(inst);
        if (std::strcmp(name, "ofmt") == 0)
            return static_cast<std::uint64_t>(o.ofmt);
        if (std::strcmp(name, "bval") == 0)
            return static_cast<std::uint64_t>(o.bval);
        if (std::strcmp(name, "cmp") == 0)
            return static_cast<std::uint64_t>(o.cmp);
        if (std::strcmp(name, "ftz") == 0)
            return static_cast<std::uint64_t>(o.ftz);
        if (std::strcmp(name, "iswzA") == 0)
            return static_cast<std::uint64_t>(o.iswzA);
        break;
    }
    case 82: {
        const auto& o = *static_cast<const DecodedHSET23*>(inst);
        if (std::strcmp(name, "ofmt") == 0)
            return static_cast<std::uint64_t>(o.ofmt);
        if (std::strcmp(name, "bval") == 0)
            return static_cast<std::uint64_t>(o.bval);
        if (std::strcmp(name, "cmp") == 0)
            return static_cast<std::uint64_t>(o.cmp);
        if (std::strcmp(name, "ftz") == 0)
            return static_cast<std::uint64_t>(o.ftz);
        if (std::strcmp(name, "iswzA") == 0)
            return static_cast<std::uint64_t>(o.iswzA);
        if (std::strcmp(name, "iswzB_as_C") == 0)
            return static_cast<std::uint64_t>(o.iswzB_as_C);
        if (std::strcmp(name, "iswzB") == 0)
            return static_cast<std::uint64_t>(o.iswzB);
        break;
    }
    case 83: {
        const auto& o = *static_cast<const DecodedHSETP25_0*>(inst);
        if (std::strcmp(name, "ofmt") == 0)
            return static_cast<std::uint64_t>(o.ofmt);
        if (std::strcmp(name, "cmp") == 0)
            return static_cast<std::uint64_t>(o.cmp);
        if (std::strcmp(name, "h_and") == 0)
            return static_cast<std::uint64_t>(o.h_and);
        if (std::strcmp(name, "ftz") == 0)
            return static_cast<std::uint64_t>(o.ftz);
        if (std::strcmp(name, "bop") == 0)
            return static_cast<std::uint64_t>(o.bop);
        if (std::strcmp(name, "iswzA") == 0)
            return static_cast<std::uint64_t>(o.iswzA);
        if (std::strcmp(name, "iswzB_as_C") == 0)
            return static_cast<std::uint64_t>(o.iswzB_as_C);
        if (std::strcmp(name, "iswzB") == 0)
            return static_cast<std::uint64_t>(o.iswzB);
        break;
    }
    case 84: {
        const auto& o = *static_cast<const DecodedHSETP25_1*>(inst);
        if (std::strcmp(name, "ofmt") == 0)
            return static_cast<std::uint64_t>(o.ofmt);
        if (std::strcmp(name, "cmp") == 0)
            return static_cast<std::uint64_t>(o.cmp);
        if (std::strcmp(name, "h_and") == 0)
            return static_cast<std::uint64_t>(o.h_and);
        if (std::strcmp(name, "ftz") == 0)
            return static_cast<std::uint64_t>(o.ftz);
        if (std::strcmp(name, "iswzA") == 0)
            return static_cast<std::uint64_t>(o.iswzA);
        break;
    }
    case 85: {
        const auto& o = *static_cast<const DecodedHSETP24*>(inst);
        if (std::strcmp(name, "ofmt") == 0)
            return static_cast<std::uint64_t>(o.ofmt);
        if (std::strcmp(name, "cmp") == 0)
            return static_cast<std::uint64_t>(o.cmp);
        if (std::strcmp(name, "h_and") == 0)
            return static_cast<std::uint64_t>(o.h_and);
        if (std::strcmp(name, "ftz") == 0)
            return static_cast<std::uint64_t>(o.ftz);
        if (std::strcmp(name, "iswzA") == 0)
            return static_cast<std::uint64_t>(o.iswzA);
        if (std::strcmp(name, "iswzB_as_C") == 0)
            return static_cast<std::uint64_t>(o.iswzB_as_C);
        if (std::strcmp(name, "iswzB") == 0)
            return static_cast<std::uint64_t>(o.iswzB);
        break;
    }
    case 86: {
        const auto& o = *static_cast<const DecodedIADD4*>(inst);
        if (std::strcmp(name, "size") == 0)
            return static_cast<std::uint64_t>(o.size);
        break;
    }
    case 87: {
        const auto& o = *static_cast<const DecodedIADD5*>(inst);
        if (std::strcmp(name, "size") == 0)
            return static_cast<std::uint64_t>(o.size);
        if (std::strcmp(name, "X") == 0)
            return static_cast<std::uint64_t>(o.X);
        break;
    }
    case 88: {
        const auto& o = *static_cast<const DecodedIADD5_0*>(inst);
        if (std::strcmp(name, "xor") == 0)
            return static_cast<std::uint64_t>(o.xor_);
        break;
    }
    case 89: {
        const auto& o = *static_cast<const DecodedVIADD3*>(inst);
        if (std::strcmp(name, "fmt") == 0)
            return static_cast<std::uint64_t>(o.fmt);
        if (std::strcmp(name, "isat") == 0)
            return static_cast<std::uint64_t>(o.isat);
        break;
    }
    case 90: {
        const auto& o = *static_cast<const DecodedIMMA5*>(inst);
        if (std::strcmp(name, "size") == 0)
            return static_cast<std::uint64_t>(o.size);
        if (std::strcmp(name, "srcFmtA") == 0)
            return static_cast<std::uint64_t>(o.srcFmtA);
        if (std::strcmp(name, "srcFmtB") == 0)
            return static_cast<std::uint64_t>(o.srcFmtB);
        if (std::strcmp(name, "SAT") == 0)
            return static_cast<std::uint64_t>(o.SAT_);
        if (std::strcmp(name, "row_A") == 0)
            return static_cast<std::uint64_t>(o.row_A);
        if (std::strcmp(name, "col_B") == 0)
            return static_cast<std::uint64_t>(o.col_B);
        break;
    }
    case 91: {
        const auto& o = *static_cast<const DecodedIMMA7*>(inst);
        if (std::strcmp(name, "sp") == 0)
            return static_cast<std::uint64_t>(o.sp);
        if (std::strcmp(name, "spformat") == 0)
            return static_cast<std::uint64_t>(o.spformat);
        if (std::strcmp(name, "size") == 0)
            return static_cast<std::uint64_t>(o.size);
        if (std::strcmp(name, "srcFmtA") == 0)
            return static_cast<std::uint64_t>(o.srcFmtA);
        if (std::strcmp(name, "srcFmtB") == 0)
            return static_cast<std::uint64_t>(o.srcFmtB);
        if (std::strcmp(name, "SAT") == 0)
            return static_cast<std::uint64_t>(o.SAT_);
        if (std::strcmp(name, "row_A") == 0)
            return static_cast<std::uint64_t>(o.row_A);
        if (std::strcmp(name, "col_B") == 0)
            return static_cast<std::uint64_t>(o.col_B);
        if (std::strcmp(name, "reuse_src_e") == 0)
            return static_cast<std::uint64_t>(o.reuse_src_e);
        break;
    }
    case 92: {
        const auto& o = *static_cast<const DecodedI2I2*>(inst);
        if (std::strcmp(name, "dstfmt") == 0)
            return static_cast<std::uint64_t>(o.dstfmt);
        if (std::strcmp(name, "srcfmt") == 0)
            return static_cast<std::uint64_t>(o.srcfmt);
        if (std::strcmp(name, "SAT") == 0)
            return static_cast<std::uint64_t>(o.SAT);
        break;
    }
    case 93: {
        const auto& o = *static_cast<const DecodedI2IP4*>(inst);
        if (std::strcmp(name, "dstfmt") == 0)
            return static_cast<std::uint64_t>(o.dstfmt);
        if (std::strcmp(name, "srcfmt") == 0)
            return static_cast<std::uint64_t>(o.srcfmt);
        if (std::strcmp(name, "satrelu") == 0)
            return static_cast<std::uint64_t>(o.satrelu);
        if (std::strcmp(name, "extract_limited") == 0)
            return static_cast<std::uint64_t>(o.extract_limited);
        break;
    }
    case 94: {
        const auto& o = *static_cast<const DecodedMOVM2*>(inst);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "mode") == 0)
            return static_cast<std::uint64_t>(o.mode);
        break;
    }
    case 95: {
        const auto& o = *static_cast<const DecodedHMMA7_0*>(inst);
        if (std::strcmp(name, "sp") == 0)
            return static_cast<std::uint64_t>(o.sp);
        if (std::strcmp(name, "spformat") == 0)
            return static_cast<std::uint64_t>(o.spformat);
        if (std::strcmp(name, "size") == 0)
            return static_cast<std::uint64_t>(o.size);
        if (std::strcmp(name, "dstfmt") == 0)
            return static_cast<std::uint64_t>(o.dstfmt);
        if (std::strcmp(name, "srcfmt") == 0)
            return static_cast<std::uint64_t>(o.srcfmt);
        if (std::strcmp(name, "reuse_src_e") == 0)
            return static_cast<std::uint64_t>(o.reuse_src_e);
        break;
    }
    case 96: {
        const auto& o = *static_cast<const DecodedHMMA7_1*>(inst);
        if (std::strcmp(name, "size") == 0)
            return static_cast<std::uint64_t>(o.size);
        if (std::strcmp(name, "dstfmt") == 0)
            return static_cast<std::uint64_t>(o.dstfmt);
        if (std::strcmp(name, "srcfmt") == 0)
            return static_cast<std::uint64_t>(o.srcfmt);
        break;
    }
    case 97: {
        const auto& o = *static_cast<const DecodedHMMA5*>(inst);
        if (std::strcmp(name, "size") == 0)
            return static_cast<std::uint64_t>(o.size);
        if (std::strcmp(name, "dstfmt") == 0)
            return static_cast<std::uint64_t>(o.dstfmt);
        if (std::strcmp(name, "srcfmt") == 0)
            return static_cast<std::uint64_t>(o.srcfmt);
        break;
    }
    case 98: {
        const auto& o = *static_cast<const DecodedF2FP2*>(inst);
        if (std::strcmp(name, "relu") == 0)
            return static_cast<std::uint64_t>(o.relu);
        if (std::strcmp(name, "dstfmt") == 0)
            return static_cast<std::uint64_t>(o.dstfmt);
        if (std::strcmp(name, "srcfmt") == 0)
            return static_cast<std::uint64_t>(o.srcfmt);
        if (std::strcmp(name, "merge") == 0)
            return static_cast<std::uint64_t>(o.merge);
        if (std::strcmp(name, "rndMode") == 0)
            return static_cast<std::uint64_t>(o.rndMode);
        if (std::strcmp(name, "selB") == 0)
            return static_cast<std::uint64_t>(o.selB);
        if (std::strcmp(name, "extract_B") == 0)
            return static_cast<std::uint64_t>(o.extract_B);
        if (std::strcmp(name, "satfinite") == 0)
            return static_cast<std::uint64_t>(o.satfinite);
        break;
    }
    case 99: {
        const auto& o = *static_cast<const DecodedF2FP3_0*>(inst);
        if (std::strcmp(name, "satfinite") == 0)
            return static_cast<std::uint64_t>(o.satfinite);
        if (std::strcmp(name, "relu") == 0)
            return static_cast<std::uint64_t>(o.relu);
        if (std::strcmp(name, "dstfmt") == 0)
            return static_cast<std::uint64_t>(o.dstfmt);
        if (std::strcmp(name, "srcfmt") == 0)
            return static_cast<std::uint64_t>(o.srcfmt);
        if (std::strcmp(name, "merge") == 0)
            return static_cast<std::uint64_t>(o.merge);
        if (std::strcmp(name, "rndMode") == 0)
            return static_cast<std::uint64_t>(o.rndMode);
        break;
    }
    case 100: {
        const auto& o = *static_cast<const DecodedF2FP3_1*>(inst);
        if (std::strcmp(name, "satfinite") == 0)
            return static_cast<std::uint64_t>(o.satfinite);
        if (std::strcmp(name, "relu") == 0)
            return static_cast<std::uint64_t>(o.relu);
        if (std::strcmp(name, "dstfmt") == 0)
            return static_cast<std::uint64_t>(o.dstfmt);
        if (std::strcmp(name, "srcfmt") == 0)
            return static_cast<std::uint64_t>(o.srcfmt);
        if (std::strcmp(name, "merge") == 0)
            return static_cast<std::uint64_t>(o.merge);
        if (std::strcmp(name, "rndMode") == 0)
            return static_cast<std::uint64_t>(o.rndMode);
        if (std::strcmp(name, "extract") == 0)
            return static_cast<std::uint64_t>(o.extract);
        if (std::strcmp(name, "satnarrow") == 0)
            return static_cast<std::uint64_t>(o.satnarrow);
        if (std::strcmp(name, "selB") == 0)
            return static_cast<std::uint64_t>(o.selB);
        if (std::strcmp(name, "iswzC") == 0)
            return static_cast<std::uint64_t>(o.iswzC);
        if (std::strcmp(name, "extract_B") == 0)
            return static_cast<std::uint64_t>(o.extract_B);
        break;
    }
    case 101: {
        const auto& o = *static_cast<const DecodedF2FP4*>(inst);
        if (std::strcmp(name, "satfinite") == 0)
            return static_cast<std::uint64_t>(o.satfinite);
        if (std::strcmp(name, "relu") == 0)
            return static_cast<std::uint64_t>(o.relu);
        if (std::strcmp(name, "dstfmt") == 0)
            return static_cast<std::uint64_t>(o.dstfmt);
        if (std::strcmp(name, "srcfmt") == 0)
            return static_cast<std::uint64_t>(o.srcfmt);
        if (std::strcmp(name, "merge") == 0)
            return static_cast<std::uint64_t>(o.merge);
        if (std::strcmp(name, "rndMode") == 0)
            return static_cast<std::uint64_t>(o.rndMode);
        if (std::strcmp(name, "extract") == 0)
            return static_cast<std::uint64_t>(o.extract);
        if (std::strcmp(name, "satnarrow") == 0)
            return static_cast<std::uint64_t>(o.satnarrow);
        break;
    }
    case 102: {
        const auto& o = *static_cast<const DecodedDMMA5*>(inst);
        if (std::strcmp(name, "size") == 0)
            return static_cast<std::uint64_t>(o.size);
        if (std::strcmp(name, "rnd") == 0)
            return static_cast<std::uint64_t>(o.rnd);
        break;
    }
    case 103: {
        const auto& o = *static_cast<const DecodedHMNMX24*>(inst);
        if (std::strcmp(name, "ofmt") == 0)
            return static_cast<std::uint64_t>(o.ofmt);
        if (std::strcmp(name, "ftz") == 0)
            return static_cast<std::uint64_t>(o.ftz);
        if (std::strcmp(name, "nan") == 0)
            return static_cast<std::uint64_t>(o.nan);
        if (std::strcmp(name, "xorsign") == 0)
            return static_cast<std::uint64_t>(o.xorsign);
        if (std::strcmp(name, "iswzA") == 0)
            return static_cast<std::uint64_t>(o.iswzA);
        if (std::strcmp(name, "iswzB") == 0)
            return static_cast<std::uint64_t>(o.iswzB);
        break;
    }
    case 104: {
        const auto& o = *static_cast<const DecodedHMNMX26*>(inst);
        if (std::strcmp(name, "ofmt") == 0)
            return static_cast<std::uint64_t>(o.ofmt);
        if (std::strcmp(name, "ftz") == 0)
            return static_cast<std::uint64_t>(o.ftz);
        if (std::strcmp(name, "nan") == 0)
            return static_cast<std::uint64_t>(o.nan);
        if (std::strcmp(name, "xorsign") == 0)
            return static_cast<std::uint64_t>(o.xorsign);
        if (std::strcmp(name, "isA") == 0)
            return static_cast<std::uint64_t>(o.isA);
        if (std::strcmp(name, "iswzA") == 0)
            return static_cast<std::uint64_t>(o.iswzA);
        if (std::strcmp(name, "iswzB") == 0)
            return static_cast<std::uint64_t>(o.iswzB);
        break;
    }
    case 105: {
        const auto& o = *static_cast<const DecodedF2IP4*>(inst);
        if (std::strcmp(name, "dstfmt") == 0)
            return static_cast<std::uint64_t>(o.dstfmt);
        if (std::strcmp(name, "srcfmt") == 0)
            return static_cast<std::uint64_t>(o.srcfmt);
        if (std::strcmp(name, "rnd") == 0)
            return static_cast<std::uint64_t>(o.rnd);
        if (std::strcmp(name, "ntz") == 0)
            return static_cast<std::uint64_t>(o.ntz);
        if (std::strcmp(name, "relu") == 0)
            return static_cast<std::uint64_t>(o.relu);
        if (std::strcmp(name, "extract") == 0)
            return static_cast<std::uint64_t>(o.extract);
        break;
    }
    case 106: {
        const auto& o = *static_cast<const DecodedI2FP2*>(inst);
        if (std::strcmp(name, "dstfmt") == 0)
            return static_cast<std::uint64_t>(o.dstfmt);
        if (std::strcmp(name, "srcfmt") == 0)
            return static_cast<std::uint64_t>(o.srcfmt);
        if (std::strcmp(name, "rnd") == 0)
            return static_cast<std::uint64_t>(o.rnd);
        if (std::strcmp(name, "selB") == 0)
            return static_cast<std::uint64_t>(o.selB);
        break;
    }
    case 107: {
        const auto& o = *static_cast<const DecodedVIMNMX4*>(inst);
        if (std::strcmp(name, "fmt") == 0)
            return static_cast<std::uint64_t>(o.fmt);
        if (std::strcmp(name, "relu") == 0)
            return static_cast<std::uint64_t>(o.relu);
        break;
    }
    case 108: {
        const auto& o = *static_cast<const DecodedQMMA5*>(inst);
        if (std::strcmp(name, "size") == 0)
            return static_cast<std::uint64_t>(o.size);
        if (std::strcmp(name, "dstfmt") == 0)
            return static_cast<std::uint64_t>(o.dstfmt);
        if (std::strcmp(name, "srcFmtA") == 0)
            return static_cast<std::uint64_t>(o.srcFmtA);
        if (std::strcmp(name, "srcFmtB") == 0)
            return static_cast<std::uint64_t>(o.srcFmtB);
        if (std::strcmp(name, "row_A") == 0)
            return static_cast<std::uint64_t>(o.row_A);
        if (std::strcmp(name, "col_B") == 0)
            return static_cast<std::uint64_t>(o.col_B);
        break;
    }
    case 109: {
        const auto& o = *static_cast<const DecodedQMMA7*>(inst);
        if (std::strcmp(name, "sp") == 0)
            return static_cast<std::uint64_t>(o.sp);
        if (std::strcmp(name, "spformat") == 0)
            return static_cast<std::uint64_t>(o.spformat);
        if (std::strcmp(name, "size") == 0)
            return static_cast<std::uint64_t>(o.size);
        if (std::strcmp(name, "dstfmt") == 0)
            return static_cast<std::uint64_t>(o.dstfmt);
        if (std::strcmp(name, "srcFmtA") == 0)
            return static_cast<std::uint64_t>(o.srcFmtA);
        if (std::strcmp(name, "srcFmtB") == 0)
            return static_cast<std::uint64_t>(o.srcFmtB);
        if (std::strcmp(name, "row_A") == 0)
            return static_cast<std::uint64_t>(o.row_A);
        if (std::strcmp(name, "col_B") == 0)
            return static_cast<std::uint64_t>(o.col_B);
        break;
    }
    case 110: {
        const auto& o = *static_cast<const DecodedR2UR3*>(inst);
        if (std::strcmp(name, "OR") == 0)
            return static_cast<std::uint64_t>(o.OR);
        if (std::strcmp(name, "nonconformity") == 0)
            return static_cast<std::uint64_t>(o.nonconformity);
        break;
    }
    case 111: {
        const auto& o = *static_cast<const DecodedFLO3*>(inst);
        if (std::strcmp(name, "fmt") == 0)
            return static_cast<std::uint64_t>(o.fmt);
        if (std::strcmp(name, "sh") == 0)
            return static_cast<std::uint64_t>(o.sh);
        break;
    }
    case 113: {
        const auto& o = *static_cast<const DecodedFCHK3*>(inst);
        if (std::strcmp(name, "mode") == 0)
            return static_cast<std::uint64_t>(o.mode);
        break;
    }
    case 114: {
        const auto& o = *static_cast<const DecodedF2F2*>(inst);
        if (std::strcmp(name, "ftz") == 0)
            return static_cast<std::uint64_t>(o.ftz);
        if (std::strcmp(name, "dstfmt.srcfmt") == 0)
            return static_cast<std::uint64_t>(o.dstfmt_srcfmt);
        if (std::strcmp(name, "rnd") == 0)
            return static_cast<std::uint64_t>(o.rnd);
        if (std::strcmp(name, "hsel") == 0)
            return static_cast<std::uint64_t>(o.hsel);
        break;
    }
    case 115: {
        const auto& o = *static_cast<const DecodedF2I2*>(inst);
        if (std::strcmp(name, "ftz") == 0)
            return static_cast<std::uint64_t>(o.ftz);
        if (std::strcmp(name, "dstfmt") == 0)
            return static_cast<std::uint64_t>(o.dstfmt);
        if (std::strcmp(name, "srcfmt") == 0)
            return static_cast<std::uint64_t>(o.srcfmt);
        if (std::strcmp(name, "rnd") == 0)
            return static_cast<std::uint64_t>(o.rnd);
        if (std::strcmp(name, "ntz") == 0)
            return static_cast<std::uint64_t>(o.ntz);
        if (std::strcmp(name, "hsel") == 0)
            return static_cast<std::uint64_t>(o.hsel);
        break;
    }
    case 116: {
        const auto& o = *static_cast<const DecodedI2F2*>(inst);
        if (std::strcmp(name, "dstfmt") == 0)
            return static_cast<std::uint64_t>(o.dstfmt);
        if (std::strcmp(name, "srcfmt") == 0)
            return static_cast<std::uint64_t>(o.srcfmt);
        if (std::strcmp(name, "rnd") == 0)
            return static_cast<std::uint64_t>(o.rnd);
        if (std::strcmp(name, "hsel") == 0)
            return static_cast<std::uint64_t>(o.hsel);
        if (std::strcmp(name, "bsel") == 0)
            return static_cast<std::uint64_t>(o.bsel);
        break;
    }
    case 117: {
        const auto& o = *static_cast<const DecodedFRND2*>(inst);
        if (std::strcmp(name, "ftz") == 0)
            return static_cast<std::uint64_t>(o.ftz);
        if (std::strcmp(name, "fmt") == 0)
            return static_cast<std::uint64_t>(o.fmt);
        if (std::strcmp(name, "rnd") == 0)
            return static_cast<std::uint64_t>(o.rnd);
        if (std::strcmp(name, "hsel") == 0)
            return static_cast<std::uint64_t>(o.hsel);
        break;
    }
    case 118: {
        const auto& o = *static_cast<const DecodedMUFU2*>(inst);
        if (std::strcmp(name, "mufuop") == 0)
            return static_cast<std::uint64_t>(o.mufuop);
        if (std::strcmp(name, "fmt") == 0)
            return static_cast<std::uint64_t>(o.fmt);
        if (std::strcmp(name, "extract") == 0)
            return static_cast<std::uint64_t>(o.extract);
        break;
    }
    case 120: {
        const auto& o = *static_cast<const DecodedB2R2_0*>(inst);
        if (std::strcmp(name, "mode") == 0)
            return static_cast<std::uint64_t>(o.mode);
        break;
    }
    case 121: {
        const auto& o = *static_cast<const DecodedB2R2_1*>(inst);
        if (std::strcmp(name, "mode") == 0)
            return static_cast<std::uint64_t>(o.mode);
        break;
    }
    case 122: {
        const auto& o = *static_cast<const DecodedB2R1*>(inst);
        if (std::strcmp(name, "mode") == 0)
            return static_cast<std::uint64_t>(o.mode);
        break;
    }
    case 123: {
        const auto& o = *static_cast<const DecodedBAR2*>(inst);
        if (std::strcmp(name, "barmode") == 0)
            return static_cast<std::uint64_t>(o.barmode);
        if (std::strcmp(name, "defer_blocking") == 0)
            return static_cast<std::uint64_t>(o.defer_blocking);
        break;
    }
    case 124: {
        const auto& o = *static_cast<const DecodedBAR3*>(inst);
        if (std::strcmp(name, "barmode") == 0)
            return static_cast<std::uint64_t>(o.barmode);
        if (std::strcmp(name, "op") == 0)
            return static_cast<std::uint64_t>(o.op);
        if (std::strcmp(name, "defer_blocking") == 0)
            return static_cast<std::uint64_t>(o.defer_blocking);
        break;
    }
    case 125: {
        const auto& o = *static_cast<const DecodedR2B2*>(inst);
        if (std::strcmp(name, "mode") == 0)
            return static_cast<std::uint64_t>(o.mode);
        break;
    }
    case 126: {
        const auto& o = *static_cast<const DecodedSETCTAID1*>(inst);
        if (std::strcmp(name, "dim") == 0)
            return static_cast<std::uint64_t>(o.dim);
        break;
    }
    case 127: {
        const auto& o = *static_cast<const DecodedALD4*>(inst);
        if (std::strcmp(name, "io") == 0)
            return static_cast<std::uint64_t>(o.io);
        if (std::strcmp(name, "p") == 0)
            return static_cast<std::uint64_t>(o.p);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        break;
    }
    case 128: {
        const auto& o = *static_cast<const DecodedALD5*>(inst);
        if (std::strcmp(name, "io") == 0)
            return static_cast<std::uint64_t>(o.io);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "p") == 0)
            return static_cast<std::uint64_t>(o.p);
        break;
    }
    case 129: {
        const auto& o = *static_cast<const DecodedAST4*>(inst);
        if (std::strcmp(name, "p") == 0)
            return static_cast<std::uint64_t>(o.p);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        break;
    }
    case 130: {
        const auto& o = *static_cast<const DecodedAST5*>(inst);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "p") == 0)
            return static_cast<std::uint64_t>(o.p);
        break;
    }
    case 131: {
        const auto& o = *static_cast<const DecodedOUT3*>(inst);
        if (std::strcmp(name, "type") == 0)
            return static_cast<std::uint64_t>(o.type);
        break;
    }
    case 132: {
        const auto& o = *static_cast<const DecodedOUT1*>(inst);
        if (std::strcmp(name, "type") == 0)
            return static_cast<std::uint64_t>(o.type);
        break;
    }
    case 133: {
        const auto& o = *static_cast<const DecodedIPA4*>(inst);
        if (std::strcmp(name, "ipaop") == 0)
            return static_cast<std::uint64_t>(o.ipaop);
        if (std::strcmp(name, "msi") == 0)
            return static_cast<std::uint64_t>(o.msi);
        break;
    }
    case 134: {
        const auto& o = *static_cast<const DecodedIPA5_0*>(inst);
        if (std::strcmp(name, "ipaop") == 0)
            return static_cast<std::uint64_t>(o.ipaop);
        if (std::strcmp(name, "msi") == 0)
            return static_cast<std::uint64_t>(o.msi);
        break;
    }
    case 135: {
        const auto& o = *static_cast<const DecodedIPA5_1*>(inst);
        if (std::strcmp(name, "ipaop") == 0)
            return static_cast<std::uint64_t>(o.ipaop);
        if (std::strcmp(name, "msi") == 0)
            return static_cast<std::uint64_t>(o.msi);
        break;
    }
    case 136: {
        const auto& o = *static_cast<const DecodedCCTL0*>(inst);
        if (std::strcmp(name, "cache") == 0)
            return static_cast<std::uint64_t>(o.cache);
        if (std::strcmp(name, "ldc") == 0)
            return static_cast<std::uint64_t>(o.ldc);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "depth") == 0)
            return static_cast<std::uint64_t>(o.depth);
        if (std::strcmp(name, "ldcu") == 0)
            return static_cast<std::uint64_t>(o.ldcu);
        break;
    }
    case 137: {
        const auto& o = *static_cast<const DecodedCALL3*>(inst);
        if (std::strcmp(name, "abs") == 0)
            return static_cast<std::uint64_t>(o.abs);
        if (std::strcmp(name, "depth") == 0)
            return static_cast<std::uint64_t>(o.depth);
        if (std::strcmp(name, "rel") == 0)
            return static_cast<std::uint64_t>(o.rel);
        if (std::strcmp(name, "rel_imm") == 0)
            return static_cast<std::uint64_t>(o.rel_imm);
        break;
    }
    case 138: {
        const auto& o = *static_cast<const DecodedCALL2_0*>(inst);
        if (std::strcmp(name, "abs") == 0)
            return static_cast<std::uint64_t>(o.abs);
        if (std::strcmp(name, "depth") == 0)
            return static_cast<std::uint64_t>(o.depth);
        if (std::strcmp(name, "rel") == 0)
            return static_cast<std::uint64_t>(o.rel);
        if (std::strcmp(name, "rel_imm") == 0)
            return static_cast<std::uint64_t>(o.rel_imm);
        break;
    }
    case 139: {
        const auto& o = *static_cast<const DecodedCALL2_1*>(inst);
        if (std::strcmp(name, "rel") == 0)
            return static_cast<std::uint64_t>(o.rel);
        if (std::strcmp(name, "depth") == 0)
            return static_cast<std::uint64_t>(o.depth);
        break;
    }
    case 140: {
        const auto& o = *static_cast<const DecodedWARPSYNC2_0*>(inst);
        if (std::strcmp(name, "div") == 0)
            return static_cast<std::uint64_t>(o.div);
        break;
    }
    case 141: {
        const auto& o = *static_cast<const DecodedWARPSYNC2_1*>(inst);
        if (std::strcmp(name, "div") == 0)
            return static_cast<std::uint64_t>(o.div);
        if (std::strcmp(name, "all") == 0)
            return static_cast<std::uint64_t>(o.all);
        if (std::strcmp(name, "rel") == 0)
            return static_cast<std::uint64_t>(o.rel);
        break;
    }
    case 142: {
        const auto& o = *static_cast<const DecodedWARPSYNC3*>(inst);
        if (std::strcmp(name, "div") == 0)
            return static_cast<std::uint64_t>(o.div);
        if (std::strcmp(name, "rel") == 0)
            return static_cast<std::uint64_t>(o.rel);
        break;
    }
    case 144: {
        const auto& o = *static_cast<const DecodedRPCMOV2_0*>(inst);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        break;
    }
    case 145: {
        const auto& o = *static_cast<const DecodedRPCMOV2_1*>(inst);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        break;
    }
    case 146: {
        const auto& o = *static_cast<const DecodedRPCMOV2_2*>(inst);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        break;
    }
    case 147: {
        const auto& o = *static_cast<const DecodedBMOV2_0*>(inst);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "clear") == 0)
            return static_cast<std::uint64_t>(o.clear);
        break;
    }
    case 148: {
        const auto& o = *static_cast<const DecodedBMOV2_1*>(inst);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        break;
    }
    case 149: {
        const auto& o = *static_cast<const DecodedBMOV2_2*>(inst);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "clear") == 0)
            return static_cast<std::uint64_t>(o.clear);
        break;
    }
    case 150: {
        const auto& o = *static_cast<const DecodedBMOV2_3*>(inst);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        break;
    }
    case 151: {
        const auto& o = *static_cast<const DecodedBMOV2_4*>(inst);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "pquad") == 0)
            return static_cast<std::uint64_t>(o.pquad);
        break;
    }
    case 152: {
        const auto& o = *static_cast<const DecodedBMOV2_5*>(inst);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "pquad") == 0)
            return static_cast<std::uint64_t>(o.pquad);
        break;
    }
    case 153: {
        const auto& o = *static_cast<const DecodedNANOTRAP2*>(inst);
        if (std::strcmp(name, "rand") == 0)
            return static_cast<std::uint64_t>(o.rand);
        break;
    }
    case 154: {
        const auto& o = *static_cast<const DecodedNANOSLEEP2*>(inst);
        if (std::strcmp(name, "rand") == 0)
            return static_cast<std::uint64_t>(o.rand);
        if (std::strcmp(name, "warp") == 0)
            return static_cast<std::uint64_t>(o.warp);
        if (std::strcmp(name, "syncs") == 0)
            return static_cast<std::uint64_t>(o.syncs);
        break;
    }
    case 155: {
        const auto& o = *static_cast<const DecodedTEX9*>(inst);
        if (std::strcmp(name, "b") == 0)
            return static_cast<std::uint64_t>(o.b);
        if (std::strcmp(name, "rm16") == 0)
            return static_cast<std::uint64_t>(o.rm16);
        if (std::strcmp(name, "lodlc") == 0)
            return static_cast<std::uint64_t>(o.lodlc);
        if (std::strcmp(name, "aoffi") == 0)
            return static_cast<std::uint64_t>(o.aoffi);
        if (std::strcmp(name, "uai") == 0)
            return static_cast<std::uint64_t>(o.uai);
        if (std::strcmp(name, "dc") == 0)
            return static_cast<std::uint64_t>(o.dc);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "div") == 0)
            return static_cast<std::uint64_t>(o.div);
        if (std::strcmp(name, "nodep") == 0)
            return static_cast<std::uint64_t>(o.nodep);
        if (std::strcmp(name, "scr") == 0)
            return static_cast<std::uint64_t>(o.scr);
        break;
    }
    case 156: {
        const auto& o = *static_cast<const DecodedTEX9_0*>(inst);
        if (std::strcmp(name, "f16rm") == 0)
            return static_cast<std::uint64_t>(o.f16rm);
        if (std::strcmp(name, "lodlc") == 0)
            return static_cast<std::uint64_t>(o.lodlc);
        if (std::strcmp(name, "aoffi") == 0)
            return static_cast<std::uint64_t>(o.aoffi);
        if (std::strcmp(name, "dc") == 0)
            return static_cast<std::uint64_t>(o.dc);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "ndv") == 0)
            return static_cast<std::uint64_t>(o.ndv);
        if (std::strcmp(name, "nodep") == 0)
            return static_cast<std::uint64_t>(o.nodep);
        if (std::strcmp(name, "b") == 0)
            return static_cast<std::uint64_t>(o.b);
        if (std::strcmp(name, "scr") == 0)
            return static_cast<std::uint64_t>(o.scr);
        break;
    }
    case 157: {
        const auto& o = *static_cast<const DecodedTEX9_1*>(inst);
        if (std::strcmp(name, "scr") == 0)
            return static_cast<std::uint64_t>(o.scr);
        if (std::strcmp(name, "f16rm") == 0)
            return static_cast<std::uint64_t>(o.f16rm);
        if (std::strcmp(name, "lodlc") == 0)
            return static_cast<std::uint64_t>(o.lodlc);
        if (std::strcmp(name, "aoffi") == 0)
            return static_cast<std::uint64_t>(o.aoffi);
        if (std::strcmp(name, "dc") == 0)
            return static_cast<std::uint64_t>(o.dc);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "ndv") == 0)
            return static_cast<std::uint64_t>(o.ndv);
        if (std::strcmp(name, "nodep") == 0)
            return static_cast<std::uint64_t>(o.nodep);
        break;
    }
    case 158: {
        const auto& o = *static_cast<const DecodedTMML6*>(inst);
        if (std::strcmp(name, "b") == 0)
            return static_cast<std::uint64_t>(o.b);
        if (std::strcmp(name, "lod") == 0)
            return static_cast<std::uint64_t>(o.lod);
        if (std::strcmp(name, "div") == 0)
            return static_cast<std::uint64_t>(o.div);
        if (std::strcmp(name, "nodep") == 0)
            return static_cast<std::uint64_t>(o.nodep);
        if (std::strcmp(name, "ndv") == 0)
            return static_cast<std::uint64_t>(o.ndv);
        break;
    }
    case 159: {
        const auto& o = *static_cast<const DecodedTXQ5*>(inst);
        if (std::strcmp(name, "b") == 0)
            return static_cast<std::uint64_t>(o.b);
        if (std::strcmp(name, "nodep") == 0)
            return static_cast<std::uint64_t>(o.nodep);
        break;
    }
    case 160: {
        const auto& o = *static_cast<const DecodedLDG5*>(inst);
        if (std::strcmp(name, "e") == 0)
            return static_cast<std::uint64_t>(o.e);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sp2") == 0)
            return static_cast<std::uint64_t>(o.sp2);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        break;
    }
    case 161: {
        const auto& o = *static_cast<const DecodedST3*>(inst);
        if (std::strcmp(name, "e") == 0)
            return static_cast<std::uint64_t>(o.e);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        break;
    }
    case 162: {
        const auto& o = *static_cast<const DecodedSTG3*>(inst);
        if (std::strcmp(name, "e") == 0)
            return static_cast<std::uint64_t>(o.e);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        if (std::strcmp(name, "order") == 0)
            return static_cast<std::uint64_t>(o.order);
        break;
    }
    case 163: {
        const auto& o = *static_cast<const DecodedSTL3*>(inst);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        break;
    }
    case 164: {
        const auto& o = *static_cast<const DecodedSTS3*>(inst);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "stride") == 0)
            return static_cast<std::uint64_t>(o.stride);
        break;
    }
    case 165: {
        const auto& o = *static_cast<const DecodedSHFL5*>(inst);
        if (std::strcmp(name, "shflmd") == 0)
            return static_cast<std::uint64_t>(o.shflmd);
        break;
    }
    case 166: {
        const auto& o = *static_cast<const DecodedATOM6_0*>(inst);
        if (std::strcmp(name, "e") == 0)
            return static_cast<std::uint64_t>(o.e);
        if (std::strcmp(name, "op") == 0)
            return static_cast<std::uint64_t>(o.op);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        if (std::strcmp(name, "input_reg_sz_32_100_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_32_100_dist);
        if (std::strcmp(name, "input_reg_sz_64_100_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_64_100_dist);
        if (std::strcmp(name, "input_reg_sz_32_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_32_dist);
        if (std::strcmp(name, "input_reg_sz_64_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_64_dist);
        break;
    }
    case 167: {
        const auto& o = *static_cast<const DecodedATOM6_1*>(inst);
        if (std::strcmp(name, "e") == 0)
            return static_cast<std::uint64_t>(o.e);
        if (std::strcmp(name, "op") == 0)
            return static_cast<std::uint64_t>(o.op);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        break;
    }
    case 168: {
        const auto& o = *static_cast<const DecodedATOM7_0*>(inst);
        if (std::strcmp(name, "e") == 0)
            return static_cast<std::uint64_t>(o.e);
        if (std::strcmp(name, "op") == 0)
            return static_cast<std::uint64_t>(o.op);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        if (std::strcmp(name, "input_reg_sz_32_100_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_32_100_dist);
        if (std::strcmp(name, "input_reg_sz_64_100_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_64_100_dist);
        if (std::strcmp(name, "input_reg_sz_32_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_32_dist);
        if (std::strcmp(name, "input_reg_sz_64_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_64_dist);
        break;
    }
    case 169: {
        const auto& o = *static_cast<const DecodedATOM7_1*>(inst);
        if (std::strcmp(name, "e") == 0)
            return static_cast<std::uint64_t>(o.e);
        if (std::strcmp(name, "cas") == 0)
            return static_cast<std::uint64_t>(o.cas);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        if (std::strcmp(name, "spin") == 0)
            return static_cast<std::uint64_t>(o.spin);
        break;
    }
    case 170: {
        const auto& o = *static_cast<const DecodedATOMS4_0*>(inst);
        if (std::strcmp(name, "op") == 0)
            return static_cast<std::uint64_t>(o.op);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "stride") == 0)
            return static_cast<std::uint64_t>(o.stride);
        break;
    }
    case 171: {
        const auto& o = *static_cast<const DecodedATOMS4_1*>(inst);
        if (std::strcmp(name, "op") == 0)
            return static_cast<std::uint64_t>(o.op);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "stride") == 0)
            return static_cast<std::uint64_t>(o.stride);
        break;
    }
    case 172: {
        const auto& o = *static_cast<const DecodedREDS3*>(inst);
        if (std::strcmp(name, "op") == 0)
            return static_cast<std::uint64_t>(o.op);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "stride") == 0)
            return static_cast<std::uint64_t>(o.stride);
        break;
    }
    case 173: {
        const auto& o = *static_cast<const DecodedATOMS5_0*>(inst);
        if (std::strcmp(name, "cas") == 0)
            return static_cast<std::uint64_t>(o.cas);
        if (std::strcmp(name, "spin") == 0)
            return static_cast<std::uint64_t>(o.spin);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "stride") == 0)
            return static_cast<std::uint64_t>(o.stride);
        break;
    }
    case 174: {
        const auto& o = *static_cast<const DecodedATOMS5_1*>(inst);
        if (std::strcmp(name, "op") == 0)
            return static_cast<std::uint64_t>(o.op);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "stride") == 0)
            return static_cast<std::uint64_t>(o.stride);
        break;
    }
    case 175: {
        const auto& o = *static_cast<const DecodedATOMS5_2*>(inst);
        if (std::strcmp(name, "cas") == 0)
            return static_cast<std::uint64_t>(o.cas);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "stride") == 0)
            return static_cast<std::uint64_t>(o.stride);
        if (std::strcmp(name, "spin") == 0)
            return static_cast<std::uint64_t>(o.spin);
        break;
    }
    case 176: {
        const auto& o = *static_cast<const DecodedCCTLT0*>(inst);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        break;
    }
    case 177: {
        const auto& o = *static_cast<const DecodedCCTLT1*>(inst);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        break;
    }
    case 178: {
        const auto& o = *static_cast<const DecodedSUATOM6*>(inst);
        if (std::strcmp(name, "d") == 0)
            return static_cast<std::uint64_t>(o.d);
        if (std::strcmp(name, "ba") == 0)
            return static_cast<std::uint64_t>(o.ba);
        if (std::strcmp(name, "dim") == 0)
            return static_cast<std::uint64_t>(o.dim);
        if (std::strcmp(name, "uai") == 0)
            return static_cast<std::uint64_t>(o.uai);
        if (std::strcmp(name, "op") == 0)
            return static_cast<std::uint64_t>(o.op);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        if (std::strcmp(name, "clamp") == 0)
            return static_cast<std::uint64_t>(o.clamp);
        break;
    }
    case 179: {
        const auto& o = *static_cast<const DecodedSUATOM6_0*>(inst);
        if (std::strcmp(name, "d") == 0)
            return static_cast<std::uint64_t>(o.d);
        if (std::strcmp(name, "ba") == 0)
            return static_cast<std::uint64_t>(o.ba);
        if (std::strcmp(name, "dim") == 0)
            return static_cast<std::uint64_t>(o.dim);
        if (std::strcmp(name, "op") == 0)
            return static_cast<std::uint64_t>(o.op);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        if (std::strcmp(name, "clamp") == 0)
            return static_cast<std::uint64_t>(o.clamp);
        break;
    }
    case 180: {
        const auto& o = *static_cast<const DecodedSUATOM6_1*>(inst);
        if (std::strcmp(name, "d") == 0)
            return static_cast<std::uint64_t>(o.d);
        if (std::strcmp(name, "ba") == 0)
            return static_cast<std::uint64_t>(o.ba);
        if (std::strcmp(name, "dim") == 0)
            return static_cast<std::uint64_t>(o.dim);
        if (std::strcmp(name, "op") == 0)
            return static_cast<std::uint64_t>(o.op);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        if (std::strcmp(name, "clamp") == 0)
            return static_cast<std::uint64_t>(o.clamp);
        break;
    }
    case 181: {
        const auto& o = *static_cast<const DecodedSURED4*>(inst);
        if (std::strcmp(name, "d") == 0)
            return static_cast<std::uint64_t>(o.d);
        if (std::strcmp(name, "ba") == 0)
            return static_cast<std::uint64_t>(o.ba);
        if (std::strcmp(name, "dim") == 0)
            return static_cast<std::uint64_t>(o.dim);
        if (std::strcmp(name, "uai") == 0)
            return static_cast<std::uint64_t>(o.uai);
        if (std::strcmp(name, "op") == 0)
            return static_cast<std::uint64_t>(o.op);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        if (std::strcmp(name, "clamp") == 0)
            return static_cast<std::uint64_t>(o.clamp);
        break;
    }
    case 182: {
        const auto& o = *static_cast<const DecodedSURED4_0*>(inst);
        if (std::strcmp(name, "d") == 0)
            return static_cast<std::uint64_t>(o.d);
        if (std::strcmp(name, "ba") == 0)
            return static_cast<std::uint64_t>(o.ba);
        if (std::strcmp(name, "dim") == 0)
            return static_cast<std::uint64_t>(o.dim);
        if (std::strcmp(name, "op") == 0)
            return static_cast<std::uint64_t>(o.op);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        if (std::strcmp(name, "clamp") == 0)
            return static_cast<std::uint64_t>(o.clamp);
        break;
    }
    case 183: {
        const auto& o = *static_cast<const DecodedSURED4_1*>(inst);
        if (std::strcmp(name, "d") == 0)
            return static_cast<std::uint64_t>(o.d);
        if (std::strcmp(name, "ba") == 0)
            return static_cast<std::uint64_t>(o.ba);
        if (std::strcmp(name, "dim") == 0)
            return static_cast<std::uint64_t>(o.dim);
        if (std::strcmp(name, "op") == 0)
            return static_cast<std::uint64_t>(o.op);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        if (std::strcmp(name, "clamp") == 0)
            return static_cast<std::uint64_t>(o.clamp);
        break;
    }
    case 184: {
        const auto& o = *static_cast<const DecodedMATCH3*>(inst);
        if (std::strcmp(name, "op") == 0)
            return static_cast<std::uint64_t>(o.op);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        break;
    }
    case 185: {
        const auto& o = *static_cast<const DecodedMATCH2*>(inst);
        if (std::strcmp(name, "op") == 0)
            return static_cast<std::uint64_t>(o.op);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        break;
    }
    case 186: {
        const auto& o = *static_cast<const DecodedATOMG5*>(inst);
        if (std::strcmp(name, "e") == 0)
            return static_cast<std::uint64_t>(o.e);
        if (std::strcmp(name, "op") == 0)
            return static_cast<std::uint64_t>(o.op);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        break;
    }
    case 187: {
        const auto& o = *static_cast<const DecodedSYNCS0*>(inst);
        if (std::strcmp(name, "op") == 0)
            return static_cast<std::uint64_t>(o.op);
        if (std::strcmp(name, "cctl_mode") == 0)
            return static_cast<std::uint64_t>(o.cctl_mode);
        if (std::strcmp(name, "cctlop") == 0)
            return static_cast<std::uint64_t>(o.cctlop);
        break;
    }
    case 188: {
        const auto& o = *static_cast<const DecodedATOMG6_0*>(inst);
        if (std::strcmp(name, "e") == 0)
            return static_cast<std::uint64_t>(o.e);
        if (std::strcmp(name, "op") == 0)
            return static_cast<std::uint64_t>(o.op);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        if (std::strcmp(name, "input_reg_sz_32_100_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_32_100_dist);
        if (std::strcmp(name, "input_reg_sz_64_100_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_64_100_dist);
        if (std::strcmp(name, "input_reg_sz_32_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_32_dist);
        if (std::strcmp(name, "input_reg_sz_64_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_64_dist);
        break;
    }
    case 189: {
        const auto& o = *static_cast<const DecodedATOMG6_1*>(inst);
        if (std::strcmp(name, "e") == 0)
            return static_cast<std::uint64_t>(o.e);
        if (std::strcmp(name, "cas") == 0)
            return static_cast<std::uint64_t>(o.cas);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        break;
    }
    case 190: {
        const auto& o = *static_cast<const DecodedQSPC3_0*>(inst);
        if (std::strcmp(name, "e") == 0)
            return static_cast<std::uint64_t>(o.e);
        if (std::strcmp(name, "space") == 0)
            return static_cast<std::uint64_t>(o.space);
        break;
    }
    case 191: {
        const auto& o = *static_cast<const DecodedQSPC3_1*>(inst);
        if (std::strcmp(name, "e") == 0)
            return static_cast<std::uint64_t>(o.e);
        if (std::strcmp(name, "space") == 0)
            return static_cast<std::uint64_t>(o.space);
        break;
    }
    case 192: {
        const auto& o = *static_cast<const DecodedQSPC4_0*>(inst);
        if (std::strcmp(name, "e") == 0)
            return static_cast<std::uint64_t>(o.e);
        if (std::strcmp(name, "space") == 0)
            return static_cast<std::uint64_t>(o.space);
        break;
    }
    case 193: {
        const auto& o = *static_cast<const DecodedQSPC4_1*>(inst);
        if (std::strcmp(name, "e") == 0)
            return static_cast<std::uint64_t>(o.e);
        if (std::strcmp(name, "space") == 0)
            return static_cast<std::uint64_t>(o.space);
        if (std::strcmp(name, "input_reg_sz_32_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_32_dist);
        if (std::strcmp(name, "input_reg_sz_64_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_64_dist);
        break;
    }
    case 194: {
        const auto& o = *static_cast<const DecodedQSPC4_2*>(inst);
        if (std::strcmp(name, "e") == 0)
            return static_cast<std::uint64_t>(o.e);
        if (std::strcmp(name, "space") == 0)
            return static_cast<std::uint64_t>(o.space);
        if (std::strcmp(name, "input_reg_sz_32_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_32_dist);
        if (std::strcmp(name, "input_reg_sz_64_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_64_dist);
        break;
    }
    case 197: {
        const auto& o = *static_cast<const DecodedREDUX2*>(inst);
        if (std::strcmp(name, "op") == 0)
            return static_cast<std::uint64_t>(o.op);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        break;
    }
    case 198: {
        const auto& o = *static_cast<const DecodedFENCE0*>(inst);
        if (std::strcmp(name, "type") == 0)
            return static_cast<std::uint64_t>(o.type);
        if (std::strcmp(name, "syncType") == 0)
            return static_cast<std::uint64_t>(o.syncType);
        if (std::strcmp(name, "memType") == 0)
            return static_cast<std::uint64_t>(o.memType);
        break;
    }
    case 199: {
        const auto& o = *static_cast<const DecodedTTUOPEN0*>(inst);
        if (std::strcmp(name, "dual") == 0)
            return static_cast<std::uint64_t>(o.dual);
        break;
    }
    case 202: {
        const auto& o = *static_cast<const DecodedTTULD5*>(inst);
        if (std::strcmp(name, "close") == 0)
            return static_cast<std::uint64_t>(o.close);
        break;
    }
    case 204: {
        const auto& o = *static_cast<const DecodedTTUCCTL0*>(inst);
        if (std::strcmp(name, "ivall") == 0)
            return static_cast<std::uint64_t>(o.ivall);
        break;
    }
    case 205: {
        const auto& o = *static_cast<const DecodedFADD32I3*>(inst);
        if (std::strcmp(name, "ftz") == 0)
            return static_cast<std::uint64_t>(o.ftz);
        break;
    }
    case 206: {
        const auto& o = *static_cast<const DecodedHADD24_0*>(inst);
        if (std::strcmp(name, "ofmt") == 0)
            return static_cast<std::uint64_t>(o.ofmt);
        if (std::strcmp(name, "ftz") == 0)
            return static_cast<std::uint64_t>(o.ftz);
        if (std::strcmp(name, "sat") == 0)
            return static_cast<std::uint64_t>(o.sat);
        if (std::strcmp(name, "iswzA") == 0)
            return static_cast<std::uint64_t>(o.iswzA);
        break;
    }
    case 207: {
        const auto& o = *static_cast<const DecodedHADD24_1*>(inst);
        if (std::strcmp(name, "ofmt") == 0)
            return static_cast<std::uint64_t>(o.ofmt);
        if (std::strcmp(name, "ftz") == 0)
            return static_cast<std::uint64_t>(o.ftz);
        if (std::strcmp(name, "sat") == 0)
            return static_cast<std::uint64_t>(o.sat);
        if (std::strcmp(name, "iswzA") == 0)
            return static_cast<std::uint64_t>(o.iswzA);
        break;
    }
    case 208: {
        const auto& o = *static_cast<const DecodedHADD2_32I4*>(inst);
        if (std::strcmp(name, "ftz") == 0)
            return static_cast<std::uint64_t>(o.ftz);
        if (std::strcmp(name, "sat") == 0)
            return static_cast<std::uint64_t>(o.sat);
        if (std::strcmp(name, "iswzA") == 0)
            return static_cast<std::uint64_t>(o.iswzA);
        break;
    }
    case 209: {
        const auto& o = *static_cast<const DecodedHFMA26_0*>(inst);
        if (std::strcmp(name, "MMA") == 0)
            return static_cast<std::uint64_t>(o.MMA);
        if (std::strcmp(name, "ofmt") == 0)
            return static_cast<std::uint64_t>(o.ofmt);
        if (std::strcmp(name, "fmz") == 0)
            return static_cast<std::uint64_t>(o.fmz);
        if (std::strcmp(name, "satrelu") == 0)
            return static_cast<std::uint64_t>(o.satrelu);
        if (std::strcmp(name, "iswzA_forced_H1_H0") == 0)
            return static_cast<std::uint64_t>(o.iswzA_forced_H1_H0);
        if (std::strcmp(name, "iswzC_forced_H1_H0") == 0)
            return static_cast<std::uint64_t>(o.iswzC_forced_H1_H0);
        if (std::strcmp(name, "iswzA") == 0)
            return static_cast<std::uint64_t>(o.iswzA);
        if (std::strcmp(name, "iswzC") == 0)
            return static_cast<std::uint64_t>(o.iswzC);
        break;
    }
    case 210: {
        const auto& o = *static_cast<const DecodedHFMA26_1*>(inst);
        if (std::strcmp(name, "MMA") == 0)
            return static_cast<std::uint64_t>(o.MMA);
        if (std::strcmp(name, "ofmt") == 0)
            return static_cast<std::uint64_t>(o.ofmt);
        if (std::strcmp(name, "fmz") == 0)
            return static_cast<std::uint64_t>(o.fmz);
        if (std::strcmp(name, "satrelu") == 0)
            return static_cast<std::uint64_t>(o.satrelu);
        if (std::strcmp(name, "iswzA_forced_H1_H0") == 0)
            return static_cast<std::uint64_t>(o.iswzA_forced_H1_H0);
        if (std::strcmp(name, "iswzC_as_B_forced_H1_H0") == 0)
            return static_cast<std::uint64_t>(o.iswzC_as_B_forced_H1_H0);
        if (std::strcmp(name, "iswzA") == 0)
            return static_cast<std::uint64_t>(o.iswzA);
        if (std::strcmp(name, "iswzC_as_B") == 0)
            return static_cast<std::uint64_t>(o.iswzC_as_B);
        break;
    }
    case 211: {
        const auto& o = *static_cast<const DecodedHSET25*>(inst);
        if (std::strcmp(name, "ofmt") == 0)
            return static_cast<std::uint64_t>(o.ofmt);
        if (std::strcmp(name, "bval") == 0)
            return static_cast<std::uint64_t>(o.bval);
        if (std::strcmp(name, "cmp") == 0)
            return static_cast<std::uint64_t>(o.cmp);
        if (std::strcmp(name, "ftz") == 0)
            return static_cast<std::uint64_t>(o.ftz);
        if (std::strcmp(name, "bop") == 0)
            return static_cast<std::uint64_t>(o.bop);
        if (std::strcmp(name, "iswzA") == 0)
            return static_cast<std::uint64_t>(o.iswzA);
        break;
    }
    case 212: {
        const auto& o = *static_cast<const DecodedHSETP26*>(inst);
        if (std::strcmp(name, "ofmt") == 0)
            return static_cast<std::uint64_t>(o.ofmt);
        if (std::strcmp(name, "cmp") == 0)
            return static_cast<std::uint64_t>(o.cmp);
        if (std::strcmp(name, "h_and") == 0)
            return static_cast<std::uint64_t>(o.h_and);
        if (std::strcmp(name, "ftz") == 0)
            return static_cast<std::uint64_t>(o.ftz);
        if (std::strcmp(name, "bop") == 0)
            return static_cast<std::uint64_t>(o.bop);
        if (std::strcmp(name, "iswzA") == 0)
            return static_cast<std::uint64_t>(o.iswzA);
        break;
    }
    case 213: {
        const auto& o = *static_cast<const DecodedQMMA8*>(inst);
        if (std::strcmp(name, "sf") == 0)
            return static_cast<std::uint64_t>(o.sf);
        if (std::strcmp(name, "size") == 0)
            return static_cast<std::uint64_t>(o.size);
        if (std::strcmp(name, "dstfmt") == 0)
            return static_cast<std::uint64_t>(o.dstfmt);
        if (std::strcmp(name, "srcFmtA") == 0)
            return static_cast<std::uint64_t>(o.srcFmtA);
        if (std::strcmp(name, "srcFmtB") == 0)
            return static_cast<std::uint64_t>(o.srcFmtB);
        if (std::strcmp(name, "scalefmt") == 0)
            return static_cast<std::uint64_t>(o.scalefmt);
        if (std::strcmp(name, "scaleVectorSz") == 0)
            return static_cast<std::uint64_t>(o.scaleVectorSz);
        if (std::strcmp(name, "reuse_src_h") == 0)
            return static_cast<std::uint64_t>(o.reuse_src_h);
        break;
    }
    case 214: {
        const auto& o = *static_cast<const DecodedQMMA9*>(inst);
        if (std::strcmp(name, "sf") == 0)
            return static_cast<std::uint64_t>(o.sf);
        if (std::strcmp(name, "sp") == 0)
            return static_cast<std::uint64_t>(o.sp);
        if (std::strcmp(name, "spformat") == 0)
            return static_cast<std::uint64_t>(o.spformat);
        if (std::strcmp(name, "size") == 0)
            return static_cast<std::uint64_t>(o.size);
        if (std::strcmp(name, "dstfmt") == 0)
            return static_cast<std::uint64_t>(o.dstfmt);
        if (std::strcmp(name, "srcFmtA") == 0)
            return static_cast<std::uint64_t>(o.srcFmtA);
        if (std::strcmp(name, "srcFmtB") == 0)
            return static_cast<std::uint64_t>(o.srcFmtB);
        if (std::strcmp(name, "scalefmt") == 0)
            return static_cast<std::uint64_t>(o.scalefmt);
        if (std::strcmp(name, "scaleVectorSz") == 0)
            return static_cast<std::uint64_t>(o.scaleVectorSz);
        if (std::strcmp(name, "reuse_src_h") == 0)
            return static_cast<std::uint64_t>(o.reuse_src_h);
        break;
    }
    case 215: {
        const auto& o = *static_cast<const DecodedMXQMMA8*>(inst);
        if (std::strcmp(name, "sf") == 0)
            return static_cast<std::uint64_t>(o.sf);
        if (std::strcmp(name, "size") == 0)
            return static_cast<std::uint64_t>(o.size);
        if (std::strcmp(name, "dstfmt") == 0)
            return static_cast<std::uint64_t>(o.dstfmt);
        if (std::strcmp(name, "srcFmtA") == 0)
            return static_cast<std::uint64_t>(o.srcFmtA);
        if (std::strcmp(name, "srcFmtB") == 0)
            return static_cast<std::uint64_t>(o.srcFmtB);
        if (std::strcmp(name, "scalefmt") == 0)
            return static_cast<std::uint64_t>(o.scalefmt);
        if (std::strcmp(name, "scaleVectorSz") == 0)
            return static_cast<std::uint64_t>(o.scaleVectorSz);
        if (std::strcmp(name, "reuse_src_h") == 0)
            return static_cast<std::uint64_t>(o.reuse_src_h);
        break;
    }
    case 216: {
        const auto& o = *static_cast<const DecodedOMMA8*>(inst);
        if (std::strcmp(name, "sf") == 0)
            return static_cast<std::uint64_t>(o.sf);
        if (std::strcmp(name, "size") == 0)
            return static_cast<std::uint64_t>(o.size);
        if (std::strcmp(name, "dstfmt") == 0)
            return static_cast<std::uint64_t>(o.dstfmt);
        if (std::strcmp(name, "srcFmtA") == 0)
            return static_cast<std::uint64_t>(o.srcFmtA);
        if (std::strcmp(name, "srcFmtB") == 0)
            return static_cast<std::uint64_t>(o.srcFmtB);
        if (std::strcmp(name, "scalefmt") == 0)
            return static_cast<std::uint64_t>(o.scalefmt);
        if (std::strcmp(name, "scaleVectorSz") == 0)
            return static_cast<std::uint64_t>(o.scaleVectorSz);
        if (std::strcmp(name, "reuse_src_h") == 0)
            return static_cast<std::uint64_t>(o.reuse_src_h);
        break;
    }
    case 217: {
        const auto& o = *static_cast<const DecodedOMMA9*>(inst);
        if (std::strcmp(name, "sf") == 0)
            return static_cast<std::uint64_t>(o.sf);
        if (std::strcmp(name, "sp") == 0)
            return static_cast<std::uint64_t>(o.sp);
        if (std::strcmp(name, "spformat") == 0)
            return static_cast<std::uint64_t>(o.spformat);
        if (std::strcmp(name, "size") == 0)
            return static_cast<std::uint64_t>(o.size);
        if (std::strcmp(name, "dstfmt") == 0)
            return static_cast<std::uint64_t>(o.dstfmt);
        if (std::strcmp(name, "srcFmtA") == 0)
            return static_cast<std::uint64_t>(o.srcFmtA);
        if (std::strcmp(name, "srcFmtB") == 0)
            return static_cast<std::uint64_t>(o.srcFmtB);
        if (std::strcmp(name, "scalefmt") == 0)
            return static_cast<std::uint64_t>(o.scalefmt);
        if (std::strcmp(name, "scaleVectorSz") == 0)
            return static_cast<std::uint64_t>(o.scaleVectorSz);
        if (std::strcmp(name, "reuse_src_h") == 0)
            return static_cast<std::uint64_t>(o.reuse_src_h);
        break;
    }
    case 222: {
        const auto& o = *static_cast<const DecodedP2R2*>(inst);
        if (std::strcmp(name, "insert") == 0)
            return static_cast<std::uint64_t>(o.insert);
        break;
    }
    case 223: {
        const auto& o = *static_cast<const DecodedCS2R2*>(inst);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        break;
    }
    case 224: {
        const auto& o = *static_cast<const DecodedVOTE3*>(inst);
        if (std::strcmp(name, "voteop") == 0)
            return static_cast<std::uint64_t>(o.voteop);
        break;
    }
    case 225: {
        const auto& o = *static_cast<const DecodedCSMTEST1*>(inst);
        if (std::strcmp(name, "vtgmode") == 0)
            return static_cast<std::uint64_t>(o.vtgmode);
        break;
    }
    case 226: {
        const auto& o = *static_cast<const DecodedCSMTEST4*>(inst);
        if (std::strcmp(name, "vtgmode") == 0)
            return static_cast<std::uint64_t>(o.vtgmode);
        if (std::strcmp(name, "ccmp") == 0)
            return static_cast<std::uint64_t>(o.ccmp);
        if (std::strcmp(name, "bop") == 0)
            return static_cast<std::uint64_t>(o.bop);
        break;
    }
    case 227: {
        const auto& o = *static_cast<const DecodedCSMTEST2*>(inst);
        if (std::strcmp(name, "vtgmode") == 0)
            return static_cast<std::uint64_t>(o.vtgmode);
        if (std::strcmp(name, "ccmp") == 0)
            return static_cast<std::uint64_t>(o.ccmp);
        break;
    }
    case 228: {
        const auto& o = *static_cast<const DecodedVOTE_VTG1*>(inst);
        if (std::strcmp(name, "vtgmode") == 0)
            return static_cast<std::uint64_t>(o.vtgmode);
        break;
    }
    case 229: {
        const auto& o = *static_cast<const DecodedVOTE_VTG4*>(inst);
        if (std::strcmp(name, "vtgmode") == 0)
            return static_cast<std::uint64_t>(o.vtgmode);
        if (std::strcmp(name, "ccmp") == 0)
            return static_cast<std::uint64_t>(o.ccmp);
        if (std::strcmp(name, "bop") == 0)
            return static_cast<std::uint64_t>(o.bop);
        break;
    }
    case 230: {
        const auto& o = *static_cast<const DecodedVOTE_VTG2*>(inst);
        if (std::strcmp(name, "vtgmode") == 0)
            return static_cast<std::uint64_t>(o.vtgmode);
        if (std::strcmp(name, "ccmp") == 0)
            return static_cast<std::uint64_t>(o.ccmp);
        break;
    }
    case 232: {
        const auto& o = *static_cast<const DecodedLOP32I5*>(inst);
        if (std::strcmp(name, "lop") == 0)
            return static_cast<std::uint64_t>(o.lop);
        if (std::strcmp(name, "pop") == 0)
            return static_cast<std::uint64_t>(o.pop);
        break;
    }
    case 233: {
        const auto& o = *static_cast<const DecodedLOP32I4*>(inst);
        if (std::strcmp(name, "lop") == 0)
            return static_cast<std::uint64_t>(o.lop);
        break;
    }
    case 234: {
        const auto& o = *static_cast<const DecodedPLOP34_0*>(inst);
        if (std::strcmp(name, "lop") == 0)
            return static_cast<std::uint64_t>(o.lop);
        break;
    }
    case 235: {
        const auto& o = *static_cast<const DecodedPLOP34_1*>(inst);
        if (std::strcmp(name, "lop") == 0)
            return static_cast<std::uint64_t>(o.lop);
        break;
    }
    case 236: {
        const auto& o = *static_cast<const DecodedPSETP5_0*>(inst);
        if (std::strcmp(name, "bop0") == 0)
            return static_cast<std::uint64_t>(o.bop0);
        if (std::strcmp(name, "bop1") == 0)
            return static_cast<std::uint64_t>(o.bop1);
        break;
    }
    case 237: {
        const auto& o = *static_cast<const DecodedPSETP5_1*>(inst);
        if (std::strcmp(name, "bop0") == 0)
            return static_cast<std::uint64_t>(o.bop0);
        if (std::strcmp(name, "bop1") == 0)
            return static_cast<std::uint64_t>(o.bop1);
        break;
    }
    case 238: {
        const auto& o = *static_cast<const DecodedPSETP3*>(inst);
        if (std::strcmp(name, "bop0") == 0)
            return static_cast<std::uint64_t>(o.bop0);
        break;
    }
    case 239: {
        const auto& o = *static_cast<const DecodedFMUL32I3*>(inst);
        if (std::strcmp(name, "fmz") == 0)
            return static_cast<std::uint64_t>(o.fmz);
        if (std::strcmp(name, "sat") == 0)
            return static_cast<std::uint64_t>(o.sat);
        break;
    }
    case 240: {
        const auto& o = *static_cast<const DecodedFSWZADD4*>(inst);
        if (std::strcmp(name, "ftz") == 0)
            return static_cast<std::uint64_t>(o.ftz);
        if (std::strcmp(name, "rnd") == 0)
            return static_cast<std::uint64_t>(o.rnd);
        if (std::strcmp(name, "div") == 0)
            return static_cast<std::uint64_t>(o.div);
        if (std::strcmp(name, "ndv") == 0)
            return static_cast<std::uint64_t>(o.ndv);
        break;
    }
    case 241: {
        const auto& o = *static_cast<const DecodedFFMA32I4*>(inst);
        if (std::strcmp(name, "fmz") == 0)
            return static_cast<std::uint64_t>(o.fmz);
        if (std::strcmp(name, "sat") == 0)
            return static_cast<std::uint64_t>(o.sat);
        break;
    }
    case 242: {
        const auto& o = *static_cast<const DecodedIMUL32I3*>(inst);
        if (std::strcmp(name, "wide") == 0)
            return static_cast<std::uint64_t>(o.wide);
        if (std::strcmp(name, "fmt") == 0)
            return static_cast<std::uint64_t>(o.fmt);
        break;
    }
    case 243: {
        const auto& o = *static_cast<const DecodedIMUL32I4*>(inst);
        if (std::strcmp(name, "wide") == 0)
            return static_cast<std::uint64_t>(o.wide);
        if (std::strcmp(name, "fmt") == 0)
            return static_cast<std::uint64_t>(o.fmt);
        break;
    }
    case 246: {
        const auto& o = *static_cast<const DecodedELECT3_0*>(inst);
        if (std::strcmp(name, "ignoreKill") == 0)
            return static_cast<std::uint64_t>(o.ignoreKill);
        break;
    }
    case 247: {
        const auto& o = *static_cast<const DecodedELECT3_1*>(inst);
        if (std::strcmp(name, "ignoreKill") == 0)
            return static_cast<std::uint64_t>(o.ignoreKill);
        break;
    }
    case 248: {
        const auto& o = *static_cast<const DecodedHFMA2_32I5*>(inst);
        if (std::strcmp(name, "fmz") == 0)
            return static_cast<std::uint64_t>(o.fmz);
        if (std::strcmp(name, "iswzA") == 0)
            return static_cast<std::uint64_t>(o.iswzA);
        if (std::strcmp(name, "iswzC") == 0)
            return static_cast<std::uint64_t>(o.iswzC);
        break;
    }
    case 249: {
        const auto& o = *static_cast<const DecodedHMUL24*>(inst);
        if (std::strcmp(name, "ofmt") == 0)
            return static_cast<std::uint64_t>(o.ofmt);
        if (std::strcmp(name, "fmz") == 0)
            return static_cast<std::uint64_t>(o.fmz);
        if (std::strcmp(name, "sat") == 0)
            return static_cast<std::uint64_t>(o.sat);
        if (std::strcmp(name, "iswzA") == 0)
            return static_cast<std::uint64_t>(o.iswzA);
        break;
    }
    case 250: {
        const auto& o = *static_cast<const DecodedHMUL2_32I4*>(inst);
        if (std::strcmp(name, "fmz") == 0)
            return static_cast<std::uint64_t>(o.fmz);
        if (std::strcmp(name, "sat") == 0)
            return static_cast<std::uint64_t>(o.sat);
        if (std::strcmp(name, "iswzA") == 0)
            return static_cast<std::uint64_t>(o.iswzA);
        break;
    }
    case 252: {
        const auto& o = *static_cast<const DecodedIADD32I5*>(inst);
        if (std::strcmp(name, "X") == 0)
            return static_cast<std::uint64_t>(o.X);
        break;
    }
    case 253: {
        const auto& o = *static_cast<const DecodedLDSM3*>(inst);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "mode") == 0)
            return static_cast<std::uint64_t>(o.mode);
        if (std::strcmp(name, "num") == 0)
            return static_cast<std::uint64_t>(o.num);
        if (std::strcmp(name, "pseudo_op") == 0)
            return static_cast<std::uint64_t>(o.pseudo_op);
        break;
    }
    case 254: {
        const auto& o = *static_cast<const DecodedHMNMX25*>(inst);
        if (std::strcmp(name, "ofmt") == 0)
            return static_cast<std::uint64_t>(o.ofmt);
        if (std::strcmp(name, "ftz") == 0)
            return static_cast<std::uint64_t>(o.ftz);
        if (std::strcmp(name, "nan") == 0)
            return static_cast<std::uint64_t>(o.nan);
        if (std::strcmp(name, "xorsign") == 0)
            return static_cast<std::uint64_t>(o.xorsign);
        if (std::strcmp(name, "iswzA") == 0)
            return static_cast<std::uint64_t>(o.iswzA);
        break;
    }
    case 255: {
        const auto& o = *static_cast<const DecodedHMNMX27*>(inst);
        if (std::strcmp(name, "ofmt") == 0)
            return static_cast<std::uint64_t>(o.ofmt);
        if (std::strcmp(name, "ftz") == 0)
            return static_cast<std::uint64_t>(o.ftz);
        if (std::strcmp(name, "nan") == 0)
            return static_cast<std::uint64_t>(o.nan);
        if (std::strcmp(name, "xorsign") == 0)
            return static_cast<std::uint64_t>(o.xorsign);
        if (std::strcmp(name, "isA") == 0)
            return static_cast<std::uint64_t>(o.isA);
        if (std::strcmp(name, "iswzA") == 0)
            return static_cast<std::uint64_t>(o.iswzA);
        break;
    }
    case 256: {
        const auto& o = *static_cast<const DecodedSTSM3*>(inst);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "mode") == 0)
            return static_cast<std::uint64_t>(o.mode);
        if (std::strcmp(name, "num") == 0)
            return static_cast<std::uint64_t>(o.num);
        break;
    }
    case 257: {
        const auto& o = *static_cast<const DecodedUVIRTCOUNT2_0*>(inst);
        if (std::strcmp(name, "op") == 0)
            return static_cast<std::uint64_t>(o.op);
        if (std::strcmp(name, "pool") == 0)
            return static_cast<std::uint64_t>(o.pool);
        if (std::strcmp(name, "one") == 0)
            return static_cast<std::uint64_t>(o.one);
        break;
    }
    case 258: {
        const auto& o = *static_cast<const DecodedUVIRTCOUNT2_1*>(inst);
        if (std::strcmp(name, "op") == 0)
            return static_cast<std::uint64_t>(o.op);
        if (std::strcmp(name, "pool") == 0)
            return static_cast<std::uint64_t>(o.pool);
        if (std::strcmp(name, "one") == 0)
            return static_cast<std::uint64_t>(o.one);
        break;
    }
    case 260: {
        const auto& o = *static_cast<const DecodedUMOV3*>(inst);
        if (std::strcmp(name, "size") == 0)
            return static_cast<std::uint64_t>(o.size);
        break;
    }
    case 261: {
        const auto& o = *static_cast<const DecodedVOTEU3*>(inst);
        if (std::strcmp(name, "voteop") == 0)
            return static_cast<std::uint64_t>(o.voteop);
        break;
    }
    case 262: {
        const auto& o = *static_cast<const DecodedUPLOP35*>(inst);
        if (std::strcmp(name, "lop") == 0)
            return static_cast<std::uint64_t>(o.lop);
        break;
    }
    case 263: {
        const auto& o = *static_cast<const DecodedUPLOP36_0*>(inst);
        if (std::strcmp(name, "lut") == 0)
            return static_cast<std::uint64_t>(o.lut);
        break;
    }
    case 264: {
        const auto& o = *static_cast<const DecodedUPLOP36_1*>(inst);
        if (std::strcmp(name, "lut") == 0)
            return static_cast<std::uint64_t>(o.lut);
        if (std::strcmp(name, "sign_b") == 0)
            return static_cast<std::uint64_t>(o.sign_b);
        break;
    }
    case 265: {
        const auto& o = *static_cast<const DecodedUPLOP36_2*>(inst);
        if (std::strcmp(name, "lut") == 0)
            return static_cast<std::uint64_t>(o.lut);
        if (std::strcmp(name, "sign_b") == 0)
            return static_cast<std::uint64_t>(o.sign_b);
        if (std::strcmp(name, "sign_c") == 0)
            return static_cast<std::uint64_t>(o.sign_c);
        break;
    }
    case 266: {
        const auto& o = *static_cast<const DecodedUPLOP36_3*>(inst);
        if (std::strcmp(name, "lut") == 0)
            return static_cast<std::uint64_t>(o.lut);
        if (std::strcmp(name, "sign_a") == 0)
            return static_cast<std::uint64_t>(o.sign_a);
        if (std::strcmp(name, "sign_b") == 0)
            return static_cast<std::uint64_t>(o.sign_b);
        if (std::strcmp(name, "sign_c") == 0)
            return static_cast<std::uint64_t>(o.sign_c);
        break;
    }
    case 267: {
        const auto& o = *static_cast<const DecodedUPLOP38_0*>(inst);
        if (std::strcmp(name, "lut") == 0)
            return static_cast<std::uint64_t>(o.lut);
        break;
    }
    case 268: {
        const auto& o = *static_cast<const DecodedUPLOP38_1*>(inst);
        if (std::strcmp(name, "lut") == 0)
            return static_cast<std::uint64_t>(o.lut);
        if (std::strcmp(name, "sign_b") == 0)
            return static_cast<std::uint64_t>(o.sign_b);
        break;
    }
    case 269: {
        const auto& o = *static_cast<const DecodedUPLOP38_2*>(inst);
        if (std::strcmp(name, "lut") == 0)
            return static_cast<std::uint64_t>(o.lut);
        if (std::strcmp(name, "sign_b") == 0)
            return static_cast<std::uint64_t>(o.sign_b);
        if (std::strcmp(name, "sign_c") == 0)
            return static_cast<std::uint64_t>(o.sign_c);
        break;
    }
    case 270: {
        const auto& o = *static_cast<const DecodedUPLOP38_3*>(inst);
        if (std::strcmp(name, "lut") == 0)
            return static_cast<std::uint64_t>(o.lut);
        if (std::strcmp(name, "sign_a") == 0)
            return static_cast<std::uint64_t>(o.sign_a);
        if (std::strcmp(name, "sign_b") == 0)
            return static_cast<std::uint64_t>(o.sign_b);
        if (std::strcmp(name, "sign_c") == 0)
            return static_cast<std::uint64_t>(o.sign_c);
        break;
    }
    case 271: {
        const auto& o = *static_cast<const DecodedUPSETP6*>(inst);
        if (std::strcmp(name, "bop0") == 0)
            return static_cast<std::uint64_t>(o.bop0);
        if (std::strcmp(name, "bop1") == 0)
            return static_cast<std::uint64_t>(o.bop1);
        break;
    }
    case 272: {
        const auto& o = *static_cast<const DecodedUPSETP4*>(inst);
        if (std::strcmp(name, "bop0") == 0)
            return static_cast<std::uint64_t>(o.bop0);
        break;
    }
    case 273: {
        const auto& o = *static_cast<const DecodedCS2UR3*>(inst);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        break;
    }
    case 276: {
        const auto& o = *static_cast<const DecodedDEPBAR3_0*>(inst);
        if (std::strcmp(name, "le") == 0)
            return static_cast<std::uint64_t>(o.le);
        break;
    }
    case 277: {
        const auto& o = *static_cast<const DecodedDEPBAR3_1*>(inst);
        if (std::strcmp(name, "le") == 0)
            return static_cast<std::uint64_t>(o.le);
        break;
    }
    case 279: {
        const auto& o = *static_cast<const DecodedDEPBAR0*>(inst);
        if (std::strcmp(name, "le") == 0)
            return static_cast<std::uint64_t>(o.le);
        break;
    }
    case 281: {
        const auto& o = *static_cast<const DecodedAL2P3*>(inst);
        if (std::strcmp(name, "io") == 0)
            return static_cast<std::uint64_t>(o.io);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        break;
    }
    case 282: {
        const auto& o = *static_cast<const DecodedISBERD3*>(inst);
        if (std::strcmp(name, "io") == 0)
            return static_cast<std::uint64_t>(o.io);
        if (std::strcmp(name, "base") == 0)
            return static_cast<std::uint64_t>(o.base);
        if (std::strcmp(name, "skew") == 0)
            return static_cast<std::uint64_t>(o.skew);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        break;
    }
    case 283: {
        const auto& o = *static_cast<const DecodedPIXLD2*>(inst);
        if (std::strcmp(name, "mode") == 0)
            return static_cast<std::uint64_t>(o.mode);
        break;
    }
    case 284: {
        const auto& o = *static_cast<const DecodedISBEWR3*>(inst);
        if (std::strcmp(name, "io") == 0)
            return static_cast<std::uint64_t>(o.io);
        if (std::strcmp(name, "base") == 0)
            return static_cast<std::uint64_t>(o.base);
        if (std::strcmp(name, "skew") == 0)
            return static_cast<std::uint64_t>(o.skew);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        break;
    }
    case 285: {
        const auto& o = *static_cast<const DecodedBSYNC2*>(inst);
        if (std::strcmp(name, "reliability") == 0)
            return static_cast<std::uint64_t>(o.reliability);
        break;
    }
    case 286: {
        const auto& o = *static_cast<const DecodedBREAK2*>(inst);
        if (std::strcmp(name, "reliability") == 0)
            return static_cast<std::uint64_t>(o.reliability);
        break;
    }
    case 287: {
        const auto& o = *static_cast<const DecodedBSSY3*>(inst);
        if (std::strcmp(name, "rel") == 0)
            return static_cast<std::uint64_t>(o.rel);
        if (std::strcmp(name, "reliability") == 0)
            return static_cast<std::uint64_t>(o.reliability);
        break;
    }
    case 289: {
        const auto& o = *static_cast<const DecodedBRA2*>(inst);
        if (std::strcmp(name, "depth") == 0)
            return static_cast<std::uint64_t>(o.depth);
        if (std::strcmp(name, "cond") == 0)
            return static_cast<std::uint64_t>(o.cond);
        if (std::strcmp(name, "usel") == 0)
            return static_cast<std::uint64_t>(o.usel);
        if (std::strcmp(name, "nottid0") == 0)
            return static_cast<std::uint64_t>(o.nottid0);
        if (std::strcmp(name, "rel") == 0)
            return static_cast<std::uint64_t>(o.rel);
        break;
    }
    case 290: {
        const auto& o = *static_cast<const DecodedWARPSYNC1*>(inst);
        if (std::strcmp(name, "all") == 0)
            return static_cast<std::uint64_t>(o.all);
        break;
    }
    case 291: {
        const auto& o = *static_cast<const DecodedBRX3*>(inst);
        if (std::strcmp(name, "depth") == 0)
            return static_cast<std::uint64_t>(o.depth);
        if (std::strcmp(name, "rel") == 0)
            return static_cast<std::uint64_t>(o.rel);
        break;
    }
    case 292: {
        const auto& o = *static_cast<const DecodedJMP2*>(inst);
        if (std::strcmp(name, "depth") == 0)
            return static_cast<std::uint64_t>(o.depth);
        if (std::strcmp(name, "cond") == 0)
            return static_cast<std::uint64_t>(o.cond);
        if (std::strcmp(name, "usel") == 0)
            return static_cast<std::uint64_t>(o.usel);
        if (std::strcmp(name, "rel") == 0)
            return static_cast<std::uint64_t>(o.rel);
        break;
    }
    case 293: {
        const auto& o = *static_cast<const DecodedJMX3*>(inst);
        if (std::strcmp(name, "depth") == 0)
            return static_cast<std::uint64_t>(o.depth);
        if (std::strcmp(name, "rel") == 0)
            return static_cast<std::uint64_t>(o.rel);
        break;
    }
    case 294: {
        const auto& o = *static_cast<const DecodedEXIT1*>(inst);
        if (std::strcmp(name, "mode") == 0)
            return static_cast<std::uint64_t>(o.mode);
        if (std::strcmp(name, "no_atexit") == 0)
            return static_cast<std::uint64_t>(o.no_atexit);
        break;
    }
    case 295: {
        const auto& o = *static_cast<const DecodedLEPC2*>(inst);
        if (std::strcmp(name, "rel") == 0)
            return static_cast<std::uint64_t>(o.rel);
        break;
    }
    case 297: {
        const auto& o = *static_cast<const DecodedRET3*>(inst);
        if (std::strcmp(name, "addr") == 0)
            return static_cast<std::uint64_t>(o.addr);
        if (std::strcmp(name, "depth") == 0)
            return static_cast<std::uint64_t>(o.depth);
        if (std::strcmp(name, "rel_imm") == 0)
            return static_cast<std::uint64_t>(o.rel_imm);
        break;
    }
    case 298: {
        const auto& o = *static_cast<const DecodedRET2*>(inst);
        if (std::strcmp(name, "addr") == 0)
            return static_cast<std::uint64_t>(o.addr);
        if (std::strcmp(name, "depth") == 0)
            return static_cast<std::uint64_t>(o.depth);
        break;
    }
    case 299: {
        const auto& o = *static_cast<const DecodedIDE1*>(inst);
        if (std::strcmp(name, "action") == 0)
            return static_cast<std::uint64_t>(o.action);
        break;
    }
    case 301: {
        const auto& o = *static_cast<const DecodedBPT1*>(inst);
        if (std::strcmp(name, "bpt") == 0)
            return static_cast<std::uint64_t>(o.bpt);
        break;
    }
    case 302: {
        const auto& o = *static_cast<const DecodedNANOSLEEP1*>(inst);
        if (std::strcmp(name, "clear") == 0)
            return static_cast<std::uint64_t>(o.clear);
        break;
    }
    case 303: {
        const auto& o = *static_cast<const DecodedLD4*>(inst);
        if (std::strcmp(name, "e") == 0)
            return static_cast<std::uint64_t>(o.e);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sp2") == 0)
            return static_cast<std::uint64_t>(o.sp2);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        break;
    }
    case 304: {
        const auto& o = *static_cast<const DecodedLDL3*>(inst);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        break;
    }
    case 305: {
        const auto& o = *static_cast<const DecodedLDS3*>(inst);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "stride") == 0)
            return static_cast<std::uint64_t>(o.stride);
        break;
    }
    case 306: {
        const auto& o = *static_cast<const DecodedREDG3*>(inst);
        if (std::strcmp(name, "e") == 0)
            return static_cast<std::uint64_t>(o.e);
        if (std::strcmp(name, "op") == 0)
            return static_cast<std::uint64_t>(o.op);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        break;
    }
    case 307: {
        const auto& o = *static_cast<const DecodedCCTL2_0*>(inst);
        if (std::strcmp(name, "e") == 0)
            return static_cast<std::uint64_t>(o.e);
        if (std::strcmp(name, "cache") == 0)
            return static_cast<std::uint64_t>(o.cache);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        break;
    }
    case 308: {
        const auto& o = *static_cast<const DecodedCCTL2_1*>(inst);
        if (std::strcmp(name, "e") == 0)
            return static_cast<std::uint64_t>(o.e);
        if (std::strcmp(name, "cache") == 0)
            return static_cast<std::uint64_t>(o.cache);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "ldc") == 0)
            return static_cast<std::uint64_t>(o.ldc);
        if (std::strcmp(name, "depth") == 0)
            return static_cast<std::uint64_t>(o.depth);
        if (std::strcmp(name, "ldcu") == 0)
            return static_cast<std::uint64_t>(o.ldcu);
        break;
    }
    case 309: {
        const auto& o = *static_cast<const DecodedCCTL3_0*>(inst);
        if (std::strcmp(name, "e") == 0)
            return static_cast<std::uint64_t>(o.e);
        if (std::strcmp(name, "cache") == 0)
            return static_cast<std::uint64_t>(o.cache);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "qfault") == 0)
            return static_cast<std::uint64_t>(o.qfault);
        break;
    }
    case 310: {
        const auto& o = *static_cast<const DecodedCCTL3_1*>(inst);
        if (std::strcmp(name, "e") == 0)
            return static_cast<std::uint64_t>(o.e);
        if (std::strcmp(name, "cache") == 0)
            return static_cast<std::uint64_t>(o.cache);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "qfault") == 0)
            return static_cast<std::uint64_t>(o.qfault);
        break;
    }
    case 311: {
        const auto& o = *static_cast<const DecodedCCTL3_2*>(inst);
        if (std::strcmp(name, "e") == 0)
            return static_cast<std::uint64_t>(o.e);
        if (std::strcmp(name, "cache") == 0)
            return static_cast<std::uint64_t>(o.cache);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        break;
    }
    case 312: {
        const auto& o = *static_cast<const DecodedCCTL3_3*>(inst);
        if (std::strcmp(name, "e") == 0)
            return static_cast<std::uint64_t>(o.e);
        if (std::strcmp(name, "cache") == 0)
            return static_cast<std::uint64_t>(o.cache);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        break;
    }
    case 313: {
        const auto& o = *static_cast<const DecodedCCTLL0*>(inst);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        break;
    }
    case 314: {
        const auto& o = *static_cast<const DecodedCCTLL2_0*>(inst);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        break;
    }
    case 315: {
        const auto& o = *static_cast<const DecodedCCTLL2_1*>(inst);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        break;
    }
    case 316: {
        const auto& o = *static_cast<const DecodedMEMBAR0*>(inst);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "mmio") == 0)
            return static_cast<std::uint64_t>(o.mmio);
        break;
    }
    case 317: {
        const auto& o = *static_cast<const DecodedSULD5*>(inst);
        if (std::strcmp(name, "p") == 0)
            return static_cast<std::uint64_t>(o.p);
        if (std::strcmp(name, "dim") == 0)
            return static_cast<std::uint64_t>(o.dim);
        if (std::strcmp(name, "uai") == 0)
            return static_cast<std::uint64_t>(o.uai);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        if (std::strcmp(name, "rgba") == 0)
            return static_cast<std::uint64_t>(o.rgba);
        if (std::strcmp(name, "clamp") == 0)
            return static_cast<std::uint64_t>(o.clamp);
        if (std::strcmp(name, "d") == 0)
            return static_cast<std::uint64_t>(o.d);
        if (std::strcmp(name, "ba") == 0)
            return static_cast<std::uint64_t>(o.ba);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        break;
    }
    case 318: {
        const auto& o = *static_cast<const DecodedSULD5_0*>(inst);
        if (std::strcmp(name, "p") == 0)
            return static_cast<std::uint64_t>(o.p);
        if (std::strcmp(name, "dim") == 0)
            return static_cast<std::uint64_t>(o.dim);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        if (std::strcmp(name, "rgba") == 0)
            return static_cast<std::uint64_t>(o.rgba);
        if (std::strcmp(name, "clamp") == 0)
            return static_cast<std::uint64_t>(o.clamp);
        if (std::strcmp(name, "d") == 0)
            return static_cast<std::uint64_t>(o.d);
        if (std::strcmp(name, "ba") == 0)
            return static_cast<std::uint64_t>(o.ba);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        break;
    }
    case 319: {
        const auto& o = *static_cast<const DecodedSULD5_1*>(inst);
        if (std::strcmp(name, "p") == 0)
            return static_cast<std::uint64_t>(o.p);
        if (std::strcmp(name, "dim") == 0)
            return static_cast<std::uint64_t>(o.dim);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        if (std::strcmp(name, "rgba") == 0)
            return static_cast<std::uint64_t>(o.rgba);
        if (std::strcmp(name, "clamp") == 0)
            return static_cast<std::uint64_t>(o.clamp);
        if (std::strcmp(name, "d") == 0)
            return static_cast<std::uint64_t>(o.d);
        if (std::strcmp(name, "ba") == 0)
            return static_cast<std::uint64_t>(o.ba);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        break;
    }
    case 320: {
        const auto& o = *static_cast<const DecodedSUST4*>(inst);
        if (std::strcmp(name, "p") == 0)
            return static_cast<std::uint64_t>(o.p);
        if (std::strcmp(name, "dim") == 0)
            return static_cast<std::uint64_t>(o.dim);
        if (std::strcmp(name, "uai") == 0)
            return static_cast<std::uint64_t>(o.uai);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        if (std::strcmp(name, "rgba") == 0)
            return static_cast<std::uint64_t>(o.rgba);
        if (std::strcmp(name, "clamp") == 0)
            return static_cast<std::uint64_t>(o.clamp);
        if (std::strcmp(name, "d") == 0)
            return static_cast<std::uint64_t>(o.d);
        if (std::strcmp(name, "ba") == 0)
            return static_cast<std::uint64_t>(o.ba);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        break;
    }
    case 321: {
        const auto& o = *static_cast<const DecodedSUST4_0*>(inst);
        if (std::strcmp(name, "p") == 0)
            return static_cast<std::uint64_t>(o.p);
        if (std::strcmp(name, "dim") == 0)
            return static_cast<std::uint64_t>(o.dim);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        if (std::strcmp(name, "rgba") == 0)
            return static_cast<std::uint64_t>(o.rgba);
        if (std::strcmp(name, "clamp") == 0)
            return static_cast<std::uint64_t>(o.clamp);
        if (std::strcmp(name, "d") == 0)
            return static_cast<std::uint64_t>(o.d);
        if (std::strcmp(name, "ba") == 0)
            return static_cast<std::uint64_t>(o.ba);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        break;
    }
    case 322: {
        const auto& o = *static_cast<const DecodedSUST4_1*>(inst);
        if (std::strcmp(name, "p") == 0)
            return static_cast<std::uint64_t>(o.p);
        if (std::strcmp(name, "dim") == 0)
            return static_cast<std::uint64_t>(o.dim);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        if (std::strcmp(name, "rgba") == 0)
            return static_cast<std::uint64_t>(o.rgba);
        if (std::strcmp(name, "clamp") == 0)
            return static_cast<std::uint64_t>(o.clamp);
        if (std::strcmp(name, "d") == 0)
            return static_cast<std::uint64_t>(o.d);
        if (std::strcmp(name, "ba") == 0)
            return static_cast<std::uint64_t>(o.ba);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        break;
    }
    case 325: {
        const auto& o = *static_cast<const DecodedSUQUERY6*>(inst);
        if (std::strcmp(name, "ba") == 0)
            return static_cast<std::uint64_t>(o.ba);
        if (std::strcmp(name, "dim") == 0)
            return static_cast<std::uint64_t>(o.dim);
        if (std::strcmp(name, "uai") == 0)
            return static_cast<std::uint64_t>(o.uai);
        break;
    }
    case 326: {
        const auto& o = *static_cast<const DecodedSUQUERY6_0*>(inst);
        if (std::strcmp(name, "ba") == 0)
            return static_cast<std::uint64_t>(o.ba);
        if (std::strcmp(name, "dim") == 0)
            return static_cast<std::uint64_t>(o.dim);
        break;
    }
    case 327: {
        const auto& o = *static_cast<const DecodedSUQUERY6_1*>(inst);
        if (std::strcmp(name, "ba") == 0)
            return static_cast<std::uint64_t>(o.ba);
        if (std::strcmp(name, "dim") == 0)
            return static_cast<std::uint64_t>(o.dim);
        break;
    }
    case 329: {
        const auto& o = *static_cast<const DecodedUTMACCTL1*>(inst);
        if (std::strcmp(name, "ivall") == 0)
            return static_cast<std::uint64_t>(o.ivall);
        if (std::strcmp(name, "one") == 0)
            return static_cast<std::uint64_t>(o.one);
        break;
    }
    case 332: {
        const auto& o = *static_cast<const DecodedBAR0*>(inst);
        if (std::strcmp(name, "barmode") == 0)
            return static_cast<std::uint64_t>(o.barmode);
        if (std::strcmp(name, "defer_blocking") == 0)
            return static_cast<std::uint64_t>(o.defer_blocking);
        break;
    }
    case 333: {
        const auto& o = *static_cast<const DecodedCCTL4_0*>(inst);
        if (std::strcmp(name, "cache") == 0)
            return static_cast<std::uint64_t>(o.cache);
        if (std::strcmp(name, "ldc") == 0)
            return static_cast<std::uint64_t>(o.ldc);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "depth") == 0)
            return static_cast<std::uint64_t>(o.depth);
        if (std::strcmp(name, "ldcu") == 0)
            return static_cast<std::uint64_t>(o.ldcu);
        break;
    }
    case 334: {
        const auto& o = *static_cast<const DecodedCCTL4_1*>(inst);
        if (std::strcmp(name, "cache") == 0)
            return static_cast<std::uint64_t>(o.cache);
        if (std::strcmp(name, "ldc") == 0)
            return static_cast<std::uint64_t>(o.ldc);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "depth") == 0)
            return static_cast<std::uint64_t>(o.depth);
        if (std::strcmp(name, "ldcu") == 0)
            return static_cast<std::uint64_t>(o.ldcu);
        break;
    }
    case 335: {
        const auto& o = *static_cast<const DecodedLDC5_0*>(inst);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "ad") == 0)
            return static_cast<std::uint64_t>(o.ad);
        break;
    }
    case 336: {
        const auto& o = *static_cast<const DecodedLDC5_1*>(inst);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "ad") == 0)
            return static_cast<std::uint64_t>(o.ad);
        break;
    }
    case 337: {
        const auto& o = *static_cast<const DecodedUVIADD4*>(inst);
        if (std::strcmp(name, "fmt") == 0)
            return static_cast<std::uint64_t>(o.fmt);
        if (std::strcmp(name, "isat") == 0)
            return static_cast<std::uint64_t>(o.isat);
        break;
    }
    case 338: {
        const auto& o = *static_cast<const DecodedUVIMNMX5*>(inst);
        if (std::strcmp(name, "fmt") == 0)
            return static_cast<std::uint64_t>(o.fmt);
        if (std::strcmp(name, "relu") == 0)
            return static_cast<std::uint64_t>(o.relu);
        break;
    }
    case 340: {
        const auto& o = *static_cast<const DecodedUI2I3*>(inst);
        if (std::strcmp(name, "dstfmt") == 0)
            return static_cast<std::uint64_t>(o.dstfmt);
        if (std::strcmp(name, "srcfmt") == 0)
            return static_cast<std::uint64_t>(o.srcfmt);
        if (std::strcmp(name, "SAT") == 0)
            return static_cast<std::uint64_t>(o.SAT);
        break;
    }
    case 341: {
        const auto& o = *static_cast<const DecodedUI2IP5*>(inst);
        if (std::strcmp(name, "dstfmt") == 0)
            return static_cast<std::uint64_t>(o.dstfmt);
        if (std::strcmp(name, "srcfmt") == 0)
            return static_cast<std::uint64_t>(o.srcfmt);
        if (std::strcmp(name, "satrelu") == 0)
            return static_cast<std::uint64_t>(o.satrelu);
        if (std::strcmp(name, "extract_limited") == 0)
            return static_cast<std::uint64_t>(o.extract_limited);
        break;
    }
    case 342: {
        const auto& o = *static_cast<const DecodedUFMNMX5*>(inst);
        if (std::strcmp(name, "ftz") == 0)
            return static_cast<std::uint64_t>(o.ftz);
        if (std::strcmp(name, "nan") == 0)
            return static_cast<std::uint64_t>(o.nan);
        if (std::strcmp(name, "xorsign") == 0)
            return static_cast<std::uint64_t>(o.xorsign);
        break;
    }
    case 343: {
        const auto& o = *static_cast<const DecodedUFMNMX6*>(inst);
        if (std::strcmp(name, "ftz") == 0)
            return static_cast<std::uint64_t>(o.ftz);
        if (std::strcmp(name, "nan") == 0)
            return static_cast<std::uint64_t>(o.nan);
        if (std::strcmp(name, "xorsign") == 0)
            return static_cast<std::uint64_t>(o.xorsign);
        if (std::strcmp(name, "is_A") == 0)
            return static_cast<std::uint64_t>(o.is_A);
        break;
    }
    case 344: {
        const auto& o = *static_cast<const DecodedUFSEL5*>(inst);
        if (std::strcmp(name, "ftz") == 0)
            return static_cast<std::uint64_t>(o.ftz);
        break;
    }
    case 345: {
        const auto& o = *static_cast<const DecodedUFSET5*>(inst);
        if (std::strcmp(name, "bf") == 0)
            return static_cast<std::uint64_t>(o.bf);
        if (std::strcmp(name, "fcomp") == 0)
            return static_cast<std::uint64_t>(o.fcomp);
        if (std::strcmp(name, "ftz") == 0)
            return static_cast<std::uint64_t>(o.ftz);
        if (std::strcmp(name, "bop") == 0)
            return static_cast<std::uint64_t>(o.bop);
        break;
    }
    case 346: {
        const auto& o = *static_cast<const DecodedUFSET4*>(inst);
        if (std::strcmp(name, "bf") == 0)
            return static_cast<std::uint64_t>(o.bf);
        if (std::strcmp(name, "fcomp") == 0)
            return static_cast<std::uint64_t>(o.fcomp);
        if (std::strcmp(name, "ftz") == 0)
            return static_cast<std::uint64_t>(o.ftz);
        break;
    }
    case 347: {
        const auto& o = *static_cast<const DecodedUFSETP6*>(inst);
        if (std::strcmp(name, "fcomp") == 0)
            return static_cast<std::uint64_t>(o.fcomp);
        if (std::strcmp(name, "ftz") == 0)
            return static_cast<std::uint64_t>(o.ftz);
        if (std::strcmp(name, "bop") == 0)
            return static_cast<std::uint64_t>(o.bop);
        break;
    }
    case 348: {
        const auto& o = *static_cast<const DecodedUFSETP4*>(inst);
        if (std::strcmp(name, "fcomp") == 0)
            return static_cast<std::uint64_t>(o.fcomp);
        if (std::strcmp(name, "ftz") == 0)
            return static_cast<std::uint64_t>(o.ftz);
        break;
    }
    case 349: {
        const auto& o = *static_cast<const DecodedUFADD4*>(inst);
        if (std::strcmp(name, "ftz") == 0)
            return static_cast<std::uint64_t>(o.ftz);
        if (std::strcmp(name, "rnd") == 0)
            return static_cast<std::uint64_t>(o.rnd);
        if (std::strcmp(name, "sat") == 0)
            return static_cast<std::uint64_t>(o.sat);
        break;
    }
    case 350: {
        const auto& o = *static_cast<const DecodedUFHADD4*>(inst);
        if (std::strcmp(name, "mode16") == 0)
            return static_cast<std::uint64_t>(o.mode16);
        if (std::strcmp(name, "rnd") == 0)
            return static_cast<std::uint64_t>(o.rnd);
        if (std::strcmp(name, "sat") == 0)
            return static_cast<std::uint64_t>(o.sat);
        if (std::strcmp(name, "extract_a") == 0)
            return static_cast<std::uint64_t>(o.extract_a);
        break;
    }
    case 351: {
        const auto& o = *static_cast<const DecodedUFFMA5*>(inst);
        if (std::strcmp(name, "fmz") == 0)
            return static_cast<std::uint64_t>(o.fmz);
        if (std::strcmp(name, "rnd") == 0)
            return static_cast<std::uint64_t>(o.rnd);
        if (std::strcmp(name, "sat") == 0)
            return static_cast<std::uint64_t>(o.sat);
        break;
    }
    case 352: {
        const auto& o = *static_cast<const DecodedUFHFMA5*>(inst);
        if (std::strcmp(name, "mode16") == 0)
            return static_cast<std::uint64_t>(o.mode16);
        if (std::strcmp(name, "rnd") == 0)
            return static_cast<std::uint64_t>(o.rnd);
        if (std::strcmp(name, "sat") == 0)
            return static_cast<std::uint64_t>(o.sat);
        if (std::strcmp(name, "extract_a") == 0)
            return static_cast<std::uint64_t>(o.extract_a);
        if (std::strcmp(name, "extract_b") == 0)
            return static_cast<std::uint64_t>(o.extract_b);
        break;
    }
    case 353: {
        const auto& o = *static_cast<const DecodedUFMUL4*>(inst);
        if (std::strcmp(name, "fmz") == 0)
            return static_cast<std::uint64_t>(o.fmz);
        if (std::strcmp(name, "scale") == 0)
            return static_cast<std::uint64_t>(o.scale);
        if (std::strcmp(name, "rnd") == 0)
            return static_cast<std::uint64_t>(o.rnd);
        if (std::strcmp(name, "sat") == 0)
            return static_cast<std::uint64_t>(o.sat);
        break;
    }
    case 354: {
        const auto& o = *static_cast<const DecodedUF2IP5*>(inst);
        if (std::strcmp(name, "dstfmt") == 0)
            return static_cast<std::uint64_t>(o.dstfmt);
        if (std::strcmp(name, "srcfmt") == 0)
            return static_cast<std::uint64_t>(o.srcfmt);
        if (std::strcmp(name, "rnd") == 0)
            return static_cast<std::uint64_t>(o.rnd);
        if (std::strcmp(name, "ntz") == 0)
            return static_cast<std::uint64_t>(o.ntz);
        if (std::strcmp(name, "relu") == 0)
            return static_cast<std::uint64_t>(o.relu);
        if (std::strcmp(name, "extract") == 0)
            return static_cast<std::uint64_t>(o.extract);
        break;
    }
    case 355: {
        const auto& o = *static_cast<const DecodedUI2F3*>(inst);
        if (std::strcmp(name, "dstfmt") == 0)
            return static_cast<std::uint64_t>(o.dstfmt);
        if (std::strcmp(name, "srcfmt") == 0)
            return static_cast<std::uint64_t>(o.srcfmt);
        if (std::strcmp(name, "rnd") == 0)
            return static_cast<std::uint64_t>(o.rnd);
        if (std::strcmp(name, "hsel") == 0)
            return static_cast<std::uint64_t>(o.hsel);
        if (std::strcmp(name, "bsel") == 0)
            return static_cast<std::uint64_t>(o.bsel);
        break;
    }
    case 356: {
        const auto& o = *static_cast<const DecodedUF2F3*>(inst);
        if (std::strcmp(name, "ftz") == 0)
            return static_cast<std::uint64_t>(o.ftz);
        if (std::strcmp(name, "dstfmt.srcfmt") == 0)
            return static_cast<std::uint64_t>(o.dstfmt_srcfmt);
        if (std::strcmp(name, "rnd") == 0)
            return static_cast<std::uint64_t>(o.rnd);
        if (std::strcmp(name, "hsel") == 0)
            return static_cast<std::uint64_t>(o.hsel);
        break;
    }
    case 357: {
        const auto& o = *static_cast<const DecodedUF2I3*>(inst);
        if (std::strcmp(name, "ftz") == 0)
            return static_cast<std::uint64_t>(o.ftz);
        if (std::strcmp(name, "dstfmt") == 0)
            return static_cast<std::uint64_t>(o.dstfmt);
        if (std::strcmp(name, "srcfmt") == 0)
            return static_cast<std::uint64_t>(o.srcfmt);
        if (std::strcmp(name, "rnd") == 0)
            return static_cast<std::uint64_t>(o.rnd);
        if (std::strcmp(name, "ntz") == 0)
            return static_cast<std::uint64_t>(o.ntz);
        if (std::strcmp(name, "hsel") == 0)
            return static_cast<std::uint64_t>(o.hsel);
        break;
    }
    case 358: {
        const auto& o = *static_cast<const DecodedUFRND3*>(inst);
        if (std::strcmp(name, "ftz") == 0)
            return static_cast<std::uint64_t>(o.ftz);
        if (std::strcmp(name, "fmt") == 0)
            return static_cast<std::uint64_t>(o.fmt);
        if (std::strcmp(name, "rnd") == 0)
            return static_cast<std::uint64_t>(o.rnd);
        if (std::strcmp(name, "hsel") == 0)
            return static_cast<std::uint64_t>(o.hsel);
        break;
    }
    case 359: {
        const auto& o = *static_cast<const DecodedUI2FP3*>(inst);
        if (std::strcmp(name, "dstfmt") == 0)
            return static_cast<std::uint64_t>(o.dstfmt);
        if (std::strcmp(name, "srcfmt") == 0)
            return static_cast<std::uint64_t>(o.srcfmt);
        if (std::strcmp(name, "rnd") == 0)
            return static_cast<std::uint64_t>(o.rnd);
        break;
    }
    case 360: {
        const auto& o = *static_cast<const DecodedUIMNMX8*>(inst);
        if (std::strcmp(name, "fmt") == 0)
            return static_cast<std::uint64_t>(o.fmt);
        break;
    }
    case 361: {
        const auto& o = *static_cast<const DecodedUIMNMX7*>(inst);
        if (std::strcmp(name, "fmt") == 0)
            return static_cast<std::uint64_t>(o.fmt);
        break;
    }
    case 362: {
        const auto& o = *static_cast<const DecodedUSEL5*>(inst);
        if (std::strcmp(name, "size") == 0)
            return static_cast<std::uint64_t>(o.size);
        break;
    }
    case 363: {
        const auto& o = *static_cast<const DecodedUISETP6*>(inst);
        if (std::strcmp(name, "icmp") == 0)
            return static_cast<std::uint64_t>(o.icmp);
        if (std::strcmp(name, "fmt") == 0)
            return static_cast<std::uint64_t>(o.fmt);
        if (std::strcmp(name, "bop") == 0)
            return static_cast<std::uint64_t>(o.bop);
        break;
    }
    case 364: {
        const auto& o = *static_cast<const DecodedUISETP7*>(inst);
        if (std::strcmp(name, "icmp") == 0)
            return static_cast<std::uint64_t>(o.icmp);
        if (std::strcmp(name, "fmt") == 0)
            return static_cast<std::uint64_t>(o.fmt);
        if (std::strcmp(name, "bop") == 0)
            return static_cast<std::uint64_t>(o.bop);
        if (std::strcmp(name, "ex") == 0)
            return static_cast<std::uint64_t>(o.ex);
        break;
    }
    case 365: {
        const auto& o = *static_cast<const DecodedUISETP4*>(inst);
        if (std::strcmp(name, "icmp") == 0)
            return static_cast<std::uint64_t>(o.icmp);
        if (std::strcmp(name, "fmt") == 0)
            return static_cast<std::uint64_t>(o.fmt);
        break;
    }
    case 366: {
        const auto& o = *static_cast<const DecodedUISETP5*>(inst);
        if (std::strcmp(name, "icmp") == 0)
            return static_cast<std::uint64_t>(o.icmp);
        if (std::strcmp(name, "fmt") == 0)
            return static_cast<std::uint64_t>(o.fmt);
        if (std::strcmp(name, "ex") == 0)
            return static_cast<std::uint64_t>(o.ex);
        break;
    }
    case 368: {
        const auto& o = *static_cast<const DecodedUIADD39*>(inst);
        if (std::strcmp(name, "X") == 0)
            return static_cast<std::uint64_t>(o.X);
        break;
    }
    case 369: {
        const auto& o = *static_cast<const DecodedULEA7_0*>(inst);
        if (std::strcmp(name, "hilo") == 0)
            return static_cast<std::uint64_t>(o.hilo);
        break;
    }
    case 370: {
        const auto& o = *static_cast<const DecodedULEA7_1*>(inst);
        if (std::strcmp(name, "hilo") == 0)
            return static_cast<std::uint64_t>(o.hilo);
        if (std::strcmp(name, "X") == 0)
            return static_cast<std::uint64_t>(o.X);
        if (std::strcmp(name, "sx32") == 0)
            return static_cast<std::uint64_t>(o.sx32);
        break;
    }
    case 371: {
        const auto& o = *static_cast<const DecodedULEA6*>(inst);
        if (std::strcmp(name, "hilo") == 0)
            return static_cast<std::uint64_t>(o.hilo);
        if (std::strcmp(name, "sx32") == 0)
            return static_cast<std::uint64_t>(o.sx32);
        break;
    }
    case 372: {
        const auto& o = *static_cast<const DecodedULEA8*>(inst);
        if (std::strcmp(name, "hilo") == 0)
            return static_cast<std::uint64_t>(o.hilo);
        if (std::strcmp(name, "X") == 0)
            return static_cast<std::uint64_t>(o.X);
        break;
    }
    case 373: {
        const auto& o = *static_cast<const DecodedULOP6*>(inst);
        if (std::strcmp(name, "lop") == 0)
            return static_cast<std::uint64_t>(o.lop);
        if (std::strcmp(name, "pop") == 0)
            return static_cast<std::uint64_t>(o.pop);
        break;
    }
    case 374: {
        const auto& o = *static_cast<const DecodedULOP5*>(inst);
        if (std::strcmp(name, "lop") == 0)
            return static_cast<std::uint64_t>(o.lop);
        if (std::strcmp(name, "pop") == 0)
            return static_cast<std::uint64_t>(o.pop);
        break;
    }
    case 375: {
        const auto& o = *static_cast<const DecodedULOP38*>(inst);
        if (std::strcmp(name, "lut") == 0)
            return static_cast<std::uint64_t>(o.lut);
        if (std::strcmp(name, "pop") == 0)
            return static_cast<std::uint64_t>(o.pop);
        break;
    }
    case 376: {
        const auto& o = *static_cast<const DecodedULOP37_0*>(inst);
        if (std::strcmp(name, "lop") == 0)
            return static_cast<std::uint64_t>(o.lop);
        if (std::strcmp(name, "pop") == 0)
            return static_cast<std::uint64_t>(o.pop);
        break;
    }
    case 377: {
        const auto& o = *static_cast<const DecodedULOP37_1*>(inst);
        if (std::strcmp(name, "lut") == 0)
            return static_cast<std::uint64_t>(o.lut);
        if (std::strcmp(name, "pop") == 0)
            return static_cast<std::uint64_t>(o.pop);
        break;
    }
    case 378: {
        const auto& o = *static_cast<const DecodedULOP36*>(inst);
        if (std::strcmp(name, "lop") == 0)
            return static_cast<std::uint64_t>(o.lop);
        if (std::strcmp(name, "pop") == 0)
            return static_cast<std::uint64_t>(o.pop);
        break;
    }
    case 379: {
        const auto& o = *static_cast<const DecodedUPRMT5*>(inst);
        if (std::strcmp(name, "idx") == 0)
            return static_cast<std::uint64_t>(o.idx);
        break;
    }
    case 381: {
        const auto& o = *static_cast<const DecodedUIADD3_649*>(inst);
        if (std::strcmp(name, "X") == 0)
            return static_cast<std::uint64_t>(o.X);
        break;
    }
    case 382: {
        const auto& o = *static_cast<const DecodedUSHF5*>(inst);
        if (std::strcmp(name, "dir") == 0)
            return static_cast<std::uint64_t>(o.dir);
        if (std::strcmp(name, "cw") == 0)
            return static_cast<std::uint64_t>(o.cw);
        if (std::strcmp(name, "fmt") == 0)
            return static_cast<std::uint64_t>(o.fmt);
        if (std::strcmp(name, "hilo") == 0)
            return static_cast<std::uint64_t>(o.hilo);
        break;
    }
    case 383: {
        const auto& o = *static_cast<const DecodedUSHL4_0*>(inst);
        if (std::strcmp(name, "cw") == 0)
            return static_cast<std::uint64_t>(o.cw);
        break;
    }
    case 384: {
        const auto& o = *static_cast<const DecodedUSHL4_1*>(inst);
        if (std::strcmp(name, "cw") == 0)
            return static_cast<std::uint64_t>(o.cw);
        break;
    }
    case 385: {
        const auto& o = *static_cast<const DecodedUSHR4*>(inst);
        if (std::strcmp(name, "cw") == 0)
            return static_cast<std::uint64_t>(o.cw);
        if (std::strcmp(name, "fmt") == 0)
            return static_cast<std::uint64_t>(o.fmt);
        break;
    }
    case 386: {
        const auto& o = *static_cast<const DecodedUSGXT4*>(inst);
        if (std::strcmp(name, "cw") == 0)
            return static_cast<std::uint64_t>(o.cw);
        if (std::strcmp(name, "fmt") == 0)
            return static_cast<std::uint64_t>(o.fmt);
        break;
    }
    case 387: {
        const auto& o = *static_cast<const DecodedUBMSK4*>(inst);
        if (std::strcmp(name, "cw") == 0)
            return static_cast<std::uint64_t>(o.cw);
        break;
    }
    case 388: {
        const auto& o = *static_cast<const DecodedUIMAD5*>(inst);
        if (std::strcmp(name, "wide") == 0)
            return static_cast<std::uint64_t>(o.wide);
        if (std::strcmp(name, "fmt") == 0)
            return static_cast<std::uint64_t>(o.fmt);
        break;
    }
    case 389: {
        const auto& o = *static_cast<const DecodedUIMAD6_0*>(inst);
        if (std::strcmp(name, "wide") == 0)
            return static_cast<std::uint64_t>(o.wide);
        if (std::strcmp(name, "fmt") == 0)
            return static_cast<std::uint64_t>(o.fmt);
        break;
    }
    case 390: {
        const auto& o = *static_cast<const DecodedUIMAD6_1*>(inst);
        if (std::strcmp(name, "wide") == 0)
            return static_cast<std::uint64_t>(o.wide);
        if (std::strcmp(name, "fmt") == 0)
            return static_cast<std::uint64_t>(o.fmt);
        if (std::strcmp(name, "X") == 0)
            return static_cast<std::uint64_t>(o.X);
        break;
    }
    case 391: {
        const auto& o = *static_cast<const DecodedUIMAD7*>(inst);
        if (std::strcmp(name, "wide") == 0)
            return static_cast<std::uint64_t>(o.wide);
        if (std::strcmp(name, "fmt") == 0)
            return static_cast<std::uint64_t>(o.fmt);
        if (std::strcmp(name, "X") == 0)
            return static_cast<std::uint64_t>(o.X);
        break;
    }
    case 392: {
        const auto& o = *static_cast<const DecodedUF2FP3*>(inst);
        if (std::strcmp(name, "relu") == 0)
            return static_cast<std::uint64_t>(o.relu);
        if (std::strcmp(name, "dstfmt") == 0)
            return static_cast<std::uint64_t>(o.dstfmt);
        if (std::strcmp(name, "srcfmt") == 0)
            return static_cast<std::uint64_t>(o.srcfmt);
        if (std::strcmp(name, "merge") == 0)
            return static_cast<std::uint64_t>(o.merge);
        if (std::strcmp(name, "rndMode") == 0)
            return static_cast<std::uint64_t>(o.rndMode);
        if (std::strcmp(name, "extract") == 0)
            return static_cast<std::uint64_t>(o.extract);
        if (std::strcmp(name, "satfinite") == 0)
            return static_cast<std::uint64_t>(o.satfinite);
        break;
    }
    case 393: {
        const auto& o = *static_cast<const DecodedUF2FP4_0*>(inst);
        if (std::strcmp(name, "satfinite") == 0)
            return static_cast<std::uint64_t>(o.satfinite);
        if (std::strcmp(name, "relu") == 0)
            return static_cast<std::uint64_t>(o.relu);
        if (std::strcmp(name, "dstfmt") == 0)
            return static_cast<std::uint64_t>(o.dstfmt);
        if (std::strcmp(name, "srcfmt") == 0)
            return static_cast<std::uint64_t>(o.srcfmt);
        if (std::strcmp(name, "merge") == 0)
            return static_cast<std::uint64_t>(o.merge);
        if (std::strcmp(name, "rndMode") == 0)
            return static_cast<std::uint64_t>(o.rndMode);
        if (std::strcmp(name, "dfmt.sfmt") == 0)
            return static_cast<std::uint64_t>(o.dfmt_sfmt);
        break;
    }
    case 394: {
        const auto& o = *static_cast<const DecodedUF2FP4_1*>(inst);
        if (std::strcmp(name, "satfinite") == 0)
            return static_cast<std::uint64_t>(o.satfinite);
        if (std::strcmp(name, "relu") == 0)
            return static_cast<std::uint64_t>(o.relu);
        if (std::strcmp(name, "dstfmt") == 0)
            return static_cast<std::uint64_t>(o.dstfmt);
        if (std::strcmp(name, "srcfmt") == 0)
            return static_cast<std::uint64_t>(o.srcfmt);
        if (std::strcmp(name, "merge") == 0)
            return static_cast<std::uint64_t>(o.merge);
        if (std::strcmp(name, "rndMode") == 0)
            return static_cast<std::uint64_t>(o.rndMode);
        if (std::strcmp(name, "extract") == 0)
            return static_cast<std::uint64_t>(o.extract);
        if (std::strcmp(name, "dfmt.sfmt") == 0)
            return static_cast<std::uint64_t>(o.dfmt_sfmt);
        break;
    }
    case 395: {
        const auto& o = *static_cast<const DecodedUF2FP5*>(inst);
        if (std::strcmp(name, "satfinite") == 0)
            return static_cast<std::uint64_t>(o.satfinite);
        if (std::strcmp(name, "relu") == 0)
            return static_cast<std::uint64_t>(o.relu);
        if (std::strcmp(name, "dstfmt") == 0)
            return static_cast<std::uint64_t>(o.dstfmt);
        if (std::strcmp(name, "srcfmt") == 0)
            return static_cast<std::uint64_t>(o.srcfmt);
        if (std::strcmp(name, "merge") == 0)
            return static_cast<std::uint64_t>(o.merge);
        if (std::strcmp(name, "rndMode") == 0)
            return static_cast<std::uint64_t>(o.rndMode);
        if (std::strcmp(name, "extract") == 0)
            return static_cast<std::uint64_t>(o.extract);
        break;
    }
    case 396: {
        const auto& o = *static_cast<const DecodedUFLO4*>(inst);
        if (std::strcmp(name, "fmt") == 0)
            return static_cast<std::uint64_t>(o.fmt);
        if (std::strcmp(name, "sh") == 0)
            return static_cast<std::uint64_t>(o.sh);
        break;
    }
    case 399: {
        const auto& o = *static_cast<const DecodedLDCU7*>(inst);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        break;
    }
    case 400: {
        const auto& o = *static_cast<const DecodedLDCU6_0*>(inst);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "texunpack") == 0)
            return static_cast<std::uint64_t>(o.texunpack);
        break;
    }
    case 401: {
        const auto& o = *static_cast<const DecodedLDCU6_1*>(inst);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "texunpack") == 0)
            return static_cast<std::uint64_t>(o.texunpack);
        break;
    }
    case 402: {
        const auto& o = *static_cast<const DecodedLDCU6_2*>(inst);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        break;
    }
    case 403: {
        const auto& o = *static_cast<const DecodedLDTRAM4*>(inst);
        if (std::strcmp(name, "mode") == 0)
            return static_cast<std::uint64_t>(o.mode);
        break;
    }
    case 404: {
        const auto& o = *static_cast<const DecodedSYNCS6*>(inst);
        if (std::strcmp(name, "emuop") == 0)
            return static_cast<std::uint64_t>(o.emuop);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        break;
    }
    case 405: {
        const auto& o = *static_cast<const DecodedUTMALDG4*>(inst);
        if (std::strcmp(name, "dim") == 0)
            return static_cast<std::uint64_t>(o.dim);
        if (std::strcmp(name, "mode") == 0)
            return static_cast<std::uint64_t>(o.mode);
        if (std::strcmp(name, "multicast") == 0)
            return static_cast<std::uint64_t>(o.multicast);
        if (std::strcmp(name, "cluster_sz") == 0)
            return static_cast<std::uint64_t>(o.cluster_sz);
        if (std::strcmp(name, "one") == 0)
            return static_cast<std::uint64_t>(o.one);
        if (std::strcmp(name, "im2col") == 0)
            return static_cast<std::uint64_t>(o.im2col);
        break;
    }
    case 406: {
        const auto& o = *static_cast<const DecodedUTMALDG6*>(inst);
        if (std::strcmp(name, "dim") == 0)
            return static_cast<std::uint64_t>(o.dim);
        if (std::strcmp(name, "mode") == 0)
            return static_cast<std::uint64_t>(o.mode);
        if (std::strcmp(name, "multicast") == 0)
            return static_cast<std::uint64_t>(o.multicast);
        if (std::strcmp(name, "cluster_sz") == 0)
            return static_cast<std::uint64_t>(o.cluster_sz);
        if (std::strcmp(name, "one") == 0)
            return static_cast<std::uint64_t>(o.one);
        if (std::strcmp(name, "im2col") == 0)
            return static_cast<std::uint64_t>(o.im2col);
        break;
    }
    case 407: {
        const auto& o = *static_cast<const DecodedUTMASTG3*>(inst);
        if (std::strcmp(name, "dim") == 0)
            return static_cast<std::uint64_t>(o.dim);
        if (std::strcmp(name, "mode") == 0)
            return static_cast<std::uint64_t>(o.mode);
        if (std::strcmp(name, "one") == 0)
            return static_cast<std::uint64_t>(o.one);
        if (std::strcmp(name, "im2col") == 0)
            return static_cast<std::uint64_t>(o.im2col);
        break;
    }
    case 408: {
        const auto& o = *static_cast<const DecodedUTMASTG5*>(inst);
        if (std::strcmp(name, "dim") == 0)
            return static_cast<std::uint64_t>(o.dim);
        if (std::strcmp(name, "mode") == 0)
            return static_cast<std::uint64_t>(o.mode);
        if (std::strcmp(name, "one") == 0)
            return static_cast<std::uint64_t>(o.one);
        if (std::strcmp(name, "im2col") == 0)
            return static_cast<std::uint64_t>(o.im2col);
        break;
    }
    case 409: {
        const auto& o = *static_cast<const DecodedUTMAREDG3*>(inst);
        if (std::strcmp(name, "dim") == 0)
            return static_cast<std::uint64_t>(o.dim);
        if (std::strcmp(name, "mode") == 0)
            return static_cast<std::uint64_t>(o.mode);
        if (std::strcmp(name, "op") == 0)
            return static_cast<std::uint64_t>(o.op);
        if (std::strcmp(name, "one") == 0)
            return static_cast<std::uint64_t>(o.one);
        if (std::strcmp(name, "im2col") == 0)
            return static_cast<std::uint64_t>(o.im2col);
        break;
    }
    case 410: {
        const auto& o = *static_cast<const DecodedUTMAREDG5*>(inst);
        if (std::strcmp(name, "dim") == 0)
            return static_cast<std::uint64_t>(o.dim);
        if (std::strcmp(name, "mode") == 0)
            return static_cast<std::uint64_t>(o.mode);
        if (std::strcmp(name, "op") == 0)
            return static_cast<std::uint64_t>(o.op);
        if (std::strcmp(name, "one") == 0)
            return static_cast<std::uint64_t>(o.one);
        if (std::strcmp(name, "im2col") == 0)
            return static_cast<std::uint64_t>(o.im2col);
        break;
    }
    case 411: {
        const auto& o = *static_cast<const DecodedUTMAPF4*>(inst);
        if (std::strcmp(name, "cache") == 0)
            return static_cast<std::uint64_t>(o.cache);
        if (std::strcmp(name, "dim") == 0)
            return static_cast<std::uint64_t>(o.dim);
        if (std::strcmp(name, "mode") == 0)
            return static_cast<std::uint64_t>(o.mode);
        if (std::strcmp(name, "one") == 0)
            return static_cast<std::uint64_t>(o.one);
        if (std::strcmp(name, "im2col") == 0)
            return static_cast<std::uint64_t>(o.im2col);
        break;
    }
    case 412: {
        const auto& o = *static_cast<const DecodedUTMAPF6*>(inst);
        if (std::strcmp(name, "cache") == 0)
            return static_cast<std::uint64_t>(o.cache);
        if (std::strcmp(name, "dim") == 0)
            return static_cast<std::uint64_t>(o.dim);
        if (std::strcmp(name, "mode") == 0)
            return static_cast<std::uint64_t>(o.mode);
        if (std::strcmp(name, "one") == 0)
            return static_cast<std::uint64_t>(o.one);
        if (std::strcmp(name, "im2col") == 0)
            return static_cast<std::uint64_t>(o.im2col);
        break;
    }
    case 413: {
        const auto& o = *static_cast<const DecodedUBLKCP4*>(inst);
        if (std::strcmp(name, "dst") == 0)
            return static_cast<std::uint64_t>(o.dst);
        if (std::strcmp(name, "src") == 0)
            return static_cast<std::uint64_t>(o.src);
        if (std::strcmp(name, "multicast") == 0)
            return static_cast<std::uint64_t>(o.multicast);
        if (std::strcmp(name, "byte_mask") == 0)
            return static_cast<std::uint64_t>(o.byte_mask);
        if (std::strcmp(name, "sp2") == 0)
            return static_cast<std::uint64_t>(o.sp2);
        if (std::strcmp(name, "seq") == 0)
            return static_cast<std::uint64_t>(o.seq);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "one") == 0)
            return static_cast<std::uint64_t>(o.one);
        if (std::strcmp(name, "counted") == 0)
            return static_cast<std::uint64_t>(o.counted);
        break;
    }
    case 414: {
        const auto& o = *static_cast<const DecodedUBLKCP6*>(inst);
        if (std::strcmp(name, "dst") == 0)
            return static_cast<std::uint64_t>(o.dst);
        if (std::strcmp(name, "src") == 0)
            return static_cast<std::uint64_t>(o.src);
        if (std::strcmp(name, "multicast") == 0)
            return static_cast<std::uint64_t>(o.multicast);
        if (std::strcmp(name, "byte_mask") == 0)
            return static_cast<std::uint64_t>(o.byte_mask);
        if (std::strcmp(name, "sp2") == 0)
            return static_cast<std::uint64_t>(o.sp2);
        if (std::strcmp(name, "seq") == 0)
            return static_cast<std::uint64_t>(o.seq);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "one") == 0)
            return static_cast<std::uint64_t>(o.one);
        if (std::strcmp(name, "counted") == 0)
            return static_cast<std::uint64_t>(o.counted);
        break;
    }
    case 415: {
        const auto& o = *static_cast<const DecodedUBLKRED4*>(inst);
        if (std::strcmp(name, "dst") == 0)
            return static_cast<std::uint64_t>(o.dst);
        if (std::strcmp(name, "src") == 0)
            return static_cast<std::uint64_t>(o.src);
        if (std::strcmp(name, "op") == 0)
            return static_cast<std::uint64_t>(o.op);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "one") == 0)
            return static_cast<std::uint64_t>(o.one);
        if (std::strcmp(name, "counted") == 0)
            return static_cast<std::uint64_t>(o.counted);
        break;
    }
    case 416: {
        const auto& o = *static_cast<const DecodedUBLKRED6*>(inst);
        if (std::strcmp(name, "dst") == 0)
            return static_cast<std::uint64_t>(o.dst);
        if (std::strcmp(name, "src") == 0)
            return static_cast<std::uint64_t>(o.src);
        if (std::strcmp(name, "op") == 0)
            return static_cast<std::uint64_t>(o.op);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "one") == 0)
            return static_cast<std::uint64_t>(o.one);
        if (std::strcmp(name, "counted") == 0)
            return static_cast<std::uint64_t>(o.counted);
        break;
    }
    case 417: {
        const auto& o = *static_cast<const DecodedUBLKPF3*>(inst);
        if (std::strcmp(name, "cache") == 0)
            return static_cast<std::uint64_t>(o.cache);
        if (std::strcmp(name, "one") == 0)
            return static_cast<std::uint64_t>(o.one);
        break;
    }
    case 418: {
        const auto& o = *static_cast<const DecodedUBLKPF5*>(inst);
        if (std::strcmp(name, "cache") == 0)
            return static_cast<std::uint64_t>(o.cache);
        if (std::strcmp(name, "one") == 0)
            return static_cast<std::uint64_t>(o.one);
        break;
    }
    case 421: {
        const auto& o = *static_cast<const DecodedUSETMAXREG3*>(inst);
        if (std::strcmp(name, "mode") == 0)
            return static_cast<std::uint64_t>(o.mode);
        if (std::strcmp(name, "pool") == 0)
            return static_cast<std::uint64_t>(o.pool);
        break;
    }
    case 422: {
        const auto& o = *static_cast<const DecodedUSETMAXREG2*>(inst);
        if (std::strcmp(name, "mode") == 0)
            return static_cast<std::uint64_t>(o.mode);
        if (std::strcmp(name, "pool") == 0)
            return static_cast<std::uint64_t>(o.pool);
        break;
    }
    case 424: {
        const auto& o = *static_cast<const DecodedUGETNEXTWORKID3*>(inst);
        if (std::strcmp(name, "cast") == 0)
            return static_cast<std::uint64_t>(o.cast);
        if (std::strcmp(name, "one") == 0)
            return static_cast<std::uint64_t>(o.one);
        break;
    }
    case 425: {
        const auto& o = *static_cast<const DecodedUMEMSETS5*>(inst);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        break;
    }
    case 429: {
        const auto& o = *static_cast<const DecodedIPA6*>(inst);
        if (std::strcmp(name, "ipaop") == 0)
            return static_cast<std::uint64_t>(o.ipaop);
        if (std::strcmp(name, "msi") == 0)
            return static_cast<std::uint64_t>(o.msi);
        break;
    }
    case 430: {
        const auto& o = *static_cast<const DecodedBRA3_0*>(inst);
        if (std::strcmp(name, "depth") == 0)
            return static_cast<std::uint64_t>(o.depth);
        if (std::strcmp(name, "cond") == 0)
            return static_cast<std::uint64_t>(o.cond);
        if (std::strcmp(name, "usel") == 0)
            return static_cast<std::uint64_t>(o.usel);
        if (std::strcmp(name, "rel") == 0)
            return static_cast<std::uint64_t>(o.rel);
        break;
    }
    case 431: {
        const auto& o = *static_cast<const DecodedBRA3_1*>(inst);
        if (std::strcmp(name, "depth") == 0)
            return static_cast<std::uint64_t>(o.depth);
        if (std::strcmp(name, "cond") == 0)
            return static_cast<std::uint64_t>(o.cond);
        if (std::strcmp(name, "rel") == 0)
            return static_cast<std::uint64_t>(o.rel);
        break;
    }
    case 432: {
        const auto& o = *static_cast<const DecodedJMP3_0*>(inst);
        if (std::strcmp(name, "depth") == 0)
            return static_cast<std::uint64_t>(o.depth);
        if (std::strcmp(name, "cond") == 0)
            return static_cast<std::uint64_t>(o.cond);
        if (std::strcmp(name, "usel") == 0)
            return static_cast<std::uint64_t>(o.usel);
        if (std::strcmp(name, "rel") == 0)
            return static_cast<std::uint64_t>(o.rel);
        break;
    }
    case 433: {
        const auto& o = *static_cast<const DecodedJMP3_1*>(inst);
        if (std::strcmp(name, "depth") == 0)
            return static_cast<std::uint64_t>(o.depth);
        if (std::strcmp(name, "cond") == 0)
            return static_cast<std::uint64_t>(o.cond);
        if (std::strcmp(name, "rel") == 0)
            return static_cast<std::uint64_t>(o.rel);
        break;
    }
    case 434: {
        const auto& o = *static_cast<const DecodedSYNCS5_0*>(inst);
        if (std::strcmp(name, "op") == 0)
            return static_cast<std::uint64_t>(o.op);
        if (std::strcmp(name, "bartype") == 0)
            return static_cast<std::uint64_t>(o.bartype);
        if (std::strcmp(name, "wait") == 0)
            return static_cast<std::uint64_t>(o.wait);
        break;
    }
    case 435: {
        const auto& o = *static_cast<const DecodedSYNCS5_1*>(inst);
        if (std::strcmp(name, "op") == 0)
            return static_cast<std::uint64_t>(o.op);
        if (std::strcmp(name, "bartype") == 0)
            return static_cast<std::uint64_t>(o.bartype);
        if (std::strcmp(name, "retval") == 0)
            return static_cast<std::uint64_t>(o.retval);
        if (std::strcmp(name, "optout") == 0)
            return static_cast<std::uint64_t>(o.optout);
        if (std::strcmp(name, "paramtype") == 0)
            return static_cast<std::uint64_t>(o.paramtype);
        break;
    }
    case 436: {
        const auto& o = *static_cast<const DecodedSYNCS5_2*>(inst);
        if (std::strcmp(name, "emuop") == 0)
            return static_cast<std::uint64_t>(o.emuop);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        break;
    }
    case 437: {
        const auto& o = *static_cast<const DecodedLDCU8_0*>(inst);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        break;
    }
    case 438: {
        const auto& o = *static_cast<const DecodedLDCU8_1*>(inst);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        break;
    }
    case 439: {
        const auto& o = *static_cast<const DecodedSYNCS4_0*>(inst);
        if (std::strcmp(name, "cctl_mode") == 0)
            return static_cast<std::uint64_t>(o.cctl_mode);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "watch") == 0)
            return static_cast<std::uint64_t>(o.watch);
        break;
    }
    case 440: {
        const auto& o = *static_cast<const DecodedSYNCS4_1*>(inst);
        if (std::strcmp(name, "emuop") == 0)
            return static_cast<std::uint64_t>(o.emuop);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        break;
    }
    case 441: {
        const auto& o = *static_cast<const DecodedSYNCS4_2*>(inst);
        if (std::strcmp(name, "op") == 0)
            return static_cast<std::uint64_t>(o.op);
        if (std::strcmp(name, "bartype") == 0)
            return static_cast<std::uint64_t>(o.bartype);
        if (std::strcmp(name, "retval") == 0)
            return static_cast<std::uint64_t>(o.retval);
        break;
    }
    case 442: {
        const auto& o = *static_cast<const DecodedUTMALDG3*>(inst);
        if (std::strcmp(name, "dim") == 0)
            return static_cast<std::uint64_t>(o.dim);
        if (std::strcmp(name, "mode") == 0)
            return static_cast<std::uint64_t>(o.mode);
        if (std::strcmp(name, "cluster_sz") == 0)
            return static_cast<std::uint64_t>(o.cluster_sz);
        if (std::strcmp(name, "one") == 0)
            return static_cast<std::uint64_t>(o.one);
        break;
    }
    case 443: {
        const auto& o = *static_cast<const DecodedUTMALDG5*>(inst);
        if (std::strcmp(name, "dim") == 0)
            return static_cast<std::uint64_t>(o.dim);
        if (std::strcmp(name, "mode") == 0)
            return static_cast<std::uint64_t>(o.mode);
        if (std::strcmp(name, "cluster_sz") == 0)
            return static_cast<std::uint64_t>(o.cluster_sz);
        if (std::strcmp(name, "one") == 0)
            return static_cast<std::uint64_t>(o.one);
        break;
    }
    case 444: {
        const auto& o = *static_cast<const DecodedUTMAPF3*>(inst);
        if (std::strcmp(name, "cache") == 0)
            return static_cast<std::uint64_t>(o.cache);
        if (std::strcmp(name, "dim") == 0)
            return static_cast<std::uint64_t>(o.dim);
        if (std::strcmp(name, "mode") == 0)
            return static_cast<std::uint64_t>(o.mode);
        if (std::strcmp(name, "one") == 0)
            return static_cast<std::uint64_t>(o.one);
        break;
    }
    case 445: {
        const auto& o = *static_cast<const DecodedUTMAPF5*>(inst);
        if (std::strcmp(name, "cache") == 0)
            return static_cast<std::uint64_t>(o.cache);
        if (std::strcmp(name, "dim") == 0)
            return static_cast<std::uint64_t>(o.dim);
        if (std::strcmp(name, "mode") == 0)
            return static_cast<std::uint64_t>(o.mode);
        if (std::strcmp(name, "one") == 0)
            return static_cast<std::uint64_t>(o.one);
        break;
    }
    case 448: {
        const auto& o = *static_cast<const DecodedELECT2*>(inst);
        if (std::strcmp(name, "ignoreKill") == 0)
            return static_cast<std::uint64_t>(o.ignoreKill);
        break;
    }
    case 449: {
        const auto& o = *static_cast<const DecodedLDSM4*>(inst);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "mode") == 0)
            return static_cast<std::uint64_t>(o.mode);
        if (std::strcmp(name, "num") == 0)
            return static_cast<std::uint64_t>(o.num);
        if (std::strcmp(name, "pseudo_op") == 0)
            return static_cast<std::uint64_t>(o.pseudo_op);
        break;
    }
    case 450: {
        const auto& o = *static_cast<const DecodedSTSM4*>(inst);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "mode") == 0)
            return static_cast<std::uint64_t>(o.mode);
        if (std::strcmp(name, "num") == 0)
            return static_cast<std::uint64_t>(o.num);
        break;
    }
    case 451: {
        const auto& o = *static_cast<const DecodedUP2UR5*>(inst);
        if (std::strcmp(name, "insert") == 0)
            return static_cast<std::uint64_t>(o.insert);
        break;
    }
    case 452: {
        const auto& o = *static_cast<const DecodedUP2UR3*>(inst);
        if (std::strcmp(name, "insert") == 0)
            return static_cast<std::uint64_t>(o.insert);
        break;
    }
    case 453: {
        const auto& o = *static_cast<const DecodedUR2UP4*>(inst);
        if (std::strcmp(name, "ur2up_selA") == 0)
            return static_cast<std::uint64_t>(o.ur2up_selA);
        break;
    }
    case 454: {
        const auto& o = *static_cast<const DecodedULOP32I6*>(inst);
        if (std::strcmp(name, "lop") == 0)
            return static_cast<std::uint64_t>(o.lop);
        if (std::strcmp(name, "pop") == 0)
            return static_cast<std::uint64_t>(o.pop);
        break;
    }
    case 455: {
        const auto& o = *static_cast<const DecodedULOP32I5*>(inst);
        if (std::strcmp(name, "lop") == 0)
            return static_cast<std::uint64_t>(o.lop);
        if (std::strcmp(name, "pop") == 0)
            return static_cast<std::uint64_t>(o.pop);
        break;
    }
    case 458: {
        const auto& o = *static_cast<const DecodedBRXU3*>(inst);
        if (std::strcmp(name, "depth") == 0)
            return static_cast<std::uint64_t>(o.depth);
        if (std::strcmp(name, "cond") == 0)
            return static_cast<std::uint64_t>(o.cond);
        if (std::strcmp(name, "rel") == 0)
            return static_cast<std::uint64_t>(o.rel);
        break;
    }
    case 459: {
        const auto& o = *static_cast<const DecodedJMXU3*>(inst);
        if (std::strcmp(name, "depth") == 0)
            return static_cast<std::uint64_t>(o.depth);
        if (std::strcmp(name, "cond") == 0)
            return static_cast<std::uint64_t>(o.cond);
        if (std::strcmp(name, "rel") == 0)
            return static_cast<std::uint64_t>(o.rel);
        break;
    }
    case 460: {
        const auto& o = *static_cast<const DecodedLDG8*>(inst);
        if (std::strcmp(name, "e") == 0)
            return static_cast<std::uint64_t>(o.e);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "cop2") == 0)
            return static_cast<std::uint64_t>(o.cop2);
        if (std::strcmp(name, "sp2") == 0)
            return static_cast<std::uint64_t>(o.sp2);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        if (std::strcmp(name, "input_reg_sz_64_bit75_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_64_bit75_dist);
        break;
    }
    case 461: {
        const auto& o = *static_cast<const DecodedLDG7_0*>(inst);
        if (std::strcmp(name, "e") == 0)
            return static_cast<std::uint64_t>(o.e);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sp2") == 0)
            return static_cast<std::uint64_t>(o.sp2);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        if (std::strcmp(name, "input_reg_sz_64_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_64_dist);
        break;
    }
    case 462: {
        const auto& o = *static_cast<const DecodedLDG7_1*>(inst);
        if (std::strcmp(name, "e") == 0)
            return static_cast<std::uint64_t>(o.e);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "cop2") == 0)
            return static_cast<std::uint64_t>(o.cop2);
        if (std::strcmp(name, "sp2") == 0)
            return static_cast<std::uint64_t>(o.sp2);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        if (std::strcmp(name, "input_reg_sz_32_bit75_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_32_bit75_dist);
        if (std::strcmp(name, "input_reg_sz_64_bit75_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_64_bit75_dist);
        break;
    }
    case 463: {
        const auto& o = *static_cast<const DecodedSTG7*>(inst);
        if (std::strcmp(name, "e") == 0)
            return static_cast<std::uint64_t>(o.e);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "cop2") == 0)
            return static_cast<std::uint64_t>(o.cop2);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        if (std::strcmp(name, "order") == 0)
            return static_cast<std::uint64_t>(o.order);
        if (std::strcmp(name, "input_reg_sz_64_bit75_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_64_bit75_dist);
        break;
    }
    case 464: {
        const auto& o = *static_cast<const DecodedSTG6*>(inst);
        if (std::strcmp(name, "e") == 0)
            return static_cast<std::uint64_t>(o.e);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "cop2") == 0)
            return static_cast<std::uint64_t>(o.cop2);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        if (std::strcmp(name, "order") == 0)
            return static_cast<std::uint64_t>(o.order);
        if (std::strcmp(name, "input_reg_sz_32_bit75_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_32_bit75_dist);
        if (std::strcmp(name, "input_reg_sz_64_bit75_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_64_bit75_dist);
        break;
    }
    case 465: {
        const auto& o = *static_cast<const DecodedLD6*>(inst);
        if (std::strcmp(name, "e") == 0)
            return static_cast<std::uint64_t>(o.e);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sp2") == 0)
            return static_cast<std::uint64_t>(o.sp2);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        if (std::strcmp(name, "input_reg_sz_64_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_64_dist);
        break;
    }
    case 466: {
        const auto& o = *static_cast<const DecodedLD5*>(inst);
        if (std::strcmp(name, "e") == 0)
            return static_cast<std::uint64_t>(o.e);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sp2") == 0)
            return static_cast<std::uint64_t>(o.sp2);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        if (std::strcmp(name, "input_reg_sz_32_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_32_dist);
        if (std::strcmp(name, "input_reg_sz_64_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_64_dist);
        break;
    }
    case 467: {
        const auto& o = *static_cast<const DecodedLDG6*>(inst);
        if (std::strcmp(name, "e") == 0)
            return static_cast<std::uint64_t>(o.e);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sp2") == 0)
            return static_cast<std::uint64_t>(o.sp2);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        if (std::strcmp(name, "input_reg_sz_32_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_32_dist);
        if (std::strcmp(name, "input_reg_sz_64_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_64_dist);
        break;
    }
    case 468: {
        const auto& o = *static_cast<const DecodedLDL5*>(inst);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        break;
    }
    case 469: {
        const auto& o = *static_cast<const DecodedLDL4*>(inst);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        break;
    }
    case 470: {
        const auto& o = *static_cast<const DecodedLDS4*>(inst);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "stride") == 0)
            return static_cast<std::uint64_t>(o.stride);
        break;
    }
    case 471: {
        const auto& o = *static_cast<const DecodedST5*>(inst);
        if (std::strcmp(name, "e") == 0)
            return static_cast<std::uint64_t>(o.e);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        if (std::strcmp(name, "input_reg_sz_64_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_64_dist);
        break;
    }
    case 472: {
        const auto& o = *static_cast<const DecodedST4*>(inst);
        if (std::strcmp(name, "e") == 0)
            return static_cast<std::uint64_t>(o.e);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        if (std::strcmp(name, "input_reg_sz_32_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_32_dist);
        if (std::strcmp(name, "input_reg_sz_64_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_64_dist);
        break;
    }
    case 473: {
        const auto& o = *static_cast<const DecodedSTG5*>(inst);
        if (std::strcmp(name, "e") == 0)
            return static_cast<std::uint64_t>(o.e);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        if (std::strcmp(name, "order") == 0)
            return static_cast<std::uint64_t>(o.order);
        if (std::strcmp(name, "input_reg_sz_64_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_64_dist);
        break;
    }
    case 474: {
        const auto& o = *static_cast<const DecodedSTG4*>(inst);
        if (std::strcmp(name, "e") == 0)
            return static_cast<std::uint64_t>(o.e);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        if (std::strcmp(name, "order") == 0)
            return static_cast<std::uint64_t>(o.order);
        if (std::strcmp(name, "input_reg_sz_32_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_32_dist);
        if (std::strcmp(name, "input_reg_sz_64_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_64_dist);
        break;
    }
    case 475: {
        const auto& o = *static_cast<const DecodedSTL5*>(inst);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        break;
    }
    case 476: {
        const auto& o = *static_cast<const DecodedSTL4*>(inst);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        break;
    }
    case 477: {
        const auto& o = *static_cast<const DecodedSTS4*>(inst);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "stride") == 0)
            return static_cast<std::uint64_t>(o.stride);
        break;
    }
    case 478: {
        const auto& o = *static_cast<const DecodedATOM8*>(inst);
        if (std::strcmp(name, "e") == 0)
            return static_cast<std::uint64_t>(o.e);
        if (std::strcmp(name, "op") == 0)
            return static_cast<std::uint64_t>(o.op);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        if (std::strcmp(name, "input_reg_sz_64_100_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_64_100_dist);
        if (std::strcmp(name, "input_reg_sz_64_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_64_dist);
        break;
    }
    case 479: {
        const auto& o = *static_cast<const DecodedREDS4*>(inst);
        if (std::strcmp(name, "op") == 0)
            return static_cast<std::uint64_t>(o.op);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "stride") == 0)
            return static_cast<std::uint64_t>(o.stride);
        break;
    }
    case 480: {
        const auto& o = *static_cast<const DecodedREDG4*>(inst);
        if (std::strcmp(name, "e") == 0)
            return static_cast<std::uint64_t>(o.e);
        if (std::strcmp(name, "op") == 0)
            return static_cast<std::uint64_t>(o.op);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        if (std::strcmp(name, "input_reg_sz_32_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_32_dist);
        if (std::strcmp(name, "input_reg_sz_64_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_64_dist);
        break;
    }
    case 481: {
        const auto& o = *static_cast<const DecodedREDG5*>(inst);
        if (std::strcmp(name, "e") == 0)
            return static_cast<std::uint64_t>(o.e);
        if (std::strcmp(name, "op") == 0)
            return static_cast<std::uint64_t>(o.op);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        if (std::strcmp(name, "input_reg_sz_64_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_64_dist);
        break;
    }
    case 482: {
        const auto& o = *static_cast<const DecodedATOMG7*>(inst);
        if (std::strcmp(name, "e") == 0)
            return static_cast<std::uint64_t>(o.e);
        if (std::strcmp(name, "op") == 0)
            return static_cast<std::uint64_t>(o.op);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        if (std::strcmp(name, "input_reg_sz_64_100_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_64_100_dist);
        if (std::strcmp(name, "input_reg_sz_64_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_64_dist);
        break;
    }
    case 483: {
        const auto& o = *static_cast<const DecodedLDGMC4*>(inst);
        if (std::strcmp(name, "e") == 0)
            return static_cast<std::uint64_t>(o.e);
        if (std::strcmp(name, "intOp") == 0)
            return static_cast<std::uint64_t>(o.intOp);
        if (std::strcmp(name, "intSz") == 0)
            return static_cast<std::uint64_t>(o.intSz);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "input_reg_sz_32_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_32_dist);
        if (std::strcmp(name, "input_reg_sz_64_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_64_dist);
        if (std::strcmp(name, "fpOp") == 0)
            return static_cast<std::uint64_t>(o.fpOp);
        if (std::strcmp(name, "fpSz") == 0)
            return static_cast<std::uint64_t>(o.fpSz);
        break;
    }
    case 484: {
        const auto& o = *static_cast<const DecodedLDGMC5*>(inst);
        if (std::strcmp(name, "e") == 0)
            return static_cast<std::uint64_t>(o.e);
        if (std::strcmp(name, "intOp") == 0)
            return static_cast<std::uint64_t>(o.intOp);
        if (std::strcmp(name, "intSz") == 0)
            return static_cast<std::uint64_t>(o.intSz);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "input_reg_sz_64_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_64_dist);
        if (std::strcmp(name, "fpOp") == 0)
            return static_cast<std::uint64_t>(o.fpOp);
        if (std::strcmp(name, "fpSz") == 0)
            return static_cast<std::uint64_t>(o.fpSz);
        break;
    }
    case 485: {
        const auto& o = *static_cast<const DecodedQSPC5*>(inst);
        if (std::strcmp(name, "e") == 0)
            return static_cast<std::uint64_t>(o.e);
        if (std::strcmp(name, "space") == 0)
            return static_cast<std::uint64_t>(o.space);
        if (std::strcmp(name, "input_reg_sz_32_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_32_dist);
        if (std::strcmp(name, "input_reg_sz_64_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_64_dist);
        break;
    }
    case 486: {
        const auto& o = *static_cast<const DecodedLDCU5*>(inst);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "texunpack") == 0)
            return static_cast<std::uint64_t>(o.texunpack);
        break;
    }
    case 487: {
        const auto& o = *static_cast<const DecodedLDCU4*>(inst);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "texunpack") == 0)
            return static_cast<std::uint64_t>(o.texunpack);
        break;
    }
    case 488: {
        const auto& o = *static_cast<const DecodedARRIVES3*>(inst);
        if (std::strcmp(name, "arrive") == 0)
            return static_cast<std::uint64_t>(o.arrive);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "barop") == 0)
            return static_cast<std::uint64_t>(o.barop);
        break;
    }
    case 489: {
        const auto& o = *static_cast<const DecodedSYNCS3*>(inst);
        if (std::strcmp(name, "cctl_mode") == 0)
            return static_cast<std::uint64_t>(o.cctl_mode);
        if (std::strcmp(name, "cctlop") == 0)
            return static_cast<std::uint64_t>(o.cctlop);
        break;
    }
    case 490: {
        const auto& o = *static_cast<const DecodedUTMACCTL2*>(inst);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "one") == 0)
            return static_cast<std::uint64_t>(o.one);
        break;
    }
    case 491: {
        const auto& o = *static_cast<const DecodedUCGABARARV1*>(inst);
        if (std::strcmp(name, "syncall") == 0)
            return static_cast<std::uint64_t>(o.syncall);
        break;
    }
    case 492: {
        const auto& o = *static_cast<const DecodedUCGABAR_ARV1*>(inst);
        if (std::strcmp(name, "syncall") == 0)
            return static_cast<std::uint64_t>(o.syncall);
        break;
    }
    case 493: {
        const auto& o = *static_cast<const DecodedUSETSHMSZ1*>(inst);
        if (std::strcmp(name, "flush") == 0)
            return static_cast<std::uint64_t>(o.flush);
        break;
    }
    case 494: {
        const auto& o = *static_cast<const DecodedULEPC3*>(inst);
        if (std::strcmp(name, "rel") == 0)
            return static_cast<std::uint64_t>(o.rel);
        break;
    }
    case 495: {
        const auto& o = *static_cast<const DecodedTEX8*>(inst);
        if (std::strcmp(name, "b") == 0)
            return static_cast<std::uint64_t>(o.b);
        if (std::strcmp(name, "rm16") == 0)
            return static_cast<std::uint64_t>(o.rm16);
        if (std::strcmp(name, "lodlc") == 0)
            return static_cast<std::uint64_t>(o.lodlc);
        if (std::strcmp(name, "aoffi") == 0)
            return static_cast<std::uint64_t>(o.aoffi);
        if (std::strcmp(name, "uai") == 0)
            return static_cast<std::uint64_t>(o.uai);
        if (std::strcmp(name, "dc") == 0)
            return static_cast<std::uint64_t>(o.dc);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "div") == 0)
            return static_cast<std::uint64_t>(o.div);
        if (std::strcmp(name, "nodep") == 0)
            return static_cast<std::uint64_t>(o.nodep);
        if (std::strcmp(name, "scr") == 0)
            return static_cast<std::uint64_t>(o.scr);
        break;
    }
    case 496: {
        const auto& o = *static_cast<const DecodedTEX8_0*>(inst);
        if (std::strcmp(name, "scr") == 0)
            return static_cast<std::uint64_t>(o.scr);
        if (std::strcmp(name, "rm16") == 0)
            return static_cast<std::uint64_t>(o.rm16);
        if (std::strcmp(name, "lodlc") == 0)
            return static_cast<std::uint64_t>(o.lodlc);
        if (std::strcmp(name, "aoffi") == 0)
            return static_cast<std::uint64_t>(o.aoffi);
        if (std::strcmp(name, "dc") == 0)
            return static_cast<std::uint64_t>(o.dc);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "div") == 0)
            return static_cast<std::uint64_t>(o.div);
        if (std::strcmp(name, "nodep") == 0)
            return static_cast<std::uint64_t>(o.nodep);
        break;
    }
    case 497: {
        const auto& o = *static_cast<const DecodedTLD48*>(inst);
        if (std::strcmp(name, "comp") == 0)
            return static_cast<std::uint64_t>(o.comp);
        if (std::strcmp(name, "b") == 0)
            return static_cast<std::uint64_t>(o.b);
        if (std::strcmp(name, "rm16") == 0)
            return static_cast<std::uint64_t>(o.rm16);
        if (std::strcmp(name, "toff") == 0)
            return static_cast<std::uint64_t>(o.toff);
        if (std::strcmp(name, "uai") == 0)
            return static_cast<std::uint64_t>(o.uai);
        if (std::strcmp(name, "dc") == 0)
            return static_cast<std::uint64_t>(o.dc);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "nodep") == 0)
            return static_cast<std::uint64_t>(o.nodep);
        if (std::strcmp(name, "scr") == 0)
            return static_cast<std::uint64_t>(o.scr);
        break;
    }
    case 498: {
        const auto& o = *static_cast<const DecodedTLD48_0*>(inst);
        if (std::strcmp(name, "scr") == 0)
            return static_cast<std::uint64_t>(o.scr);
        if (std::strcmp(name, "comp") == 0)
            return static_cast<std::uint64_t>(o.comp);
        if (std::strcmp(name, "rm16") == 0)
            return static_cast<std::uint64_t>(o.rm16);
        if (std::strcmp(name, "toff") == 0)
            return static_cast<std::uint64_t>(o.toff);
        if (std::strcmp(name, "dc") == 0)
            return static_cast<std::uint64_t>(o.dc);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "nodep") == 0)
            return static_cast<std::uint64_t>(o.nodep);
        break;
    }
    case 499: {
        const auto& o = *static_cast<const DecodedTLD8*>(inst);
        if (std::strcmp(name, "b") == 0)
            return static_cast<std::uint64_t>(o.b);
        if (std::strcmp(name, "rm16") == 0)
            return static_cast<std::uint64_t>(o.rm16);
        if (std::strcmp(name, "lodlc") == 0)
            return static_cast<std::uint64_t>(o.lodlc);
        if (std::strcmp(name, "aoffi") == 0)
            return static_cast<std::uint64_t>(o.aoffi);
        if (std::strcmp(name, "uai") == 0)
            return static_cast<std::uint64_t>(o.uai);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "ms") == 0)
            return static_cast<std::uint64_t>(o.ms);
        if (std::strcmp(name, "cl") == 0)
            return static_cast<std::uint64_t>(o.cl);
        if (std::strcmp(name, "nodep") == 0)
            return static_cast<std::uint64_t>(o.nodep);
        if (std::strcmp(name, "scr") == 0)
            return static_cast<std::uint64_t>(o.scr);
        break;
    }
    case 500: {
        const auto& o = *static_cast<const DecodedTLD8_0*>(inst);
        if (std::strcmp(name, "scr") == 0)
            return static_cast<std::uint64_t>(o.scr);
        if (std::strcmp(name, "rm16") == 0)
            return static_cast<std::uint64_t>(o.rm16);
        if (std::strcmp(name, "lodlc") == 0)
            return static_cast<std::uint64_t>(o.lodlc);
        if (std::strcmp(name, "aoffi") == 0)
            return static_cast<std::uint64_t>(o.aoffi);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "ms") == 0)
            return static_cast<std::uint64_t>(o.ms);
        if (std::strcmp(name, "cl") == 0)
            return static_cast<std::uint64_t>(o.cl);
        if (std::strcmp(name, "nodep") == 0)
            return static_cast<std::uint64_t>(o.nodep);
        break;
    }
    case 501: {
        const auto& o = *static_cast<const DecodedTXD8*>(inst);
        if (std::strcmp(name, "b") == 0)
            return static_cast<std::uint64_t>(o.b);
        if (std::strcmp(name, "rm16") == 0)
            return static_cast<std::uint64_t>(o.rm16);
        if (std::strcmp(name, "lc") == 0)
            return static_cast<std::uint64_t>(o.lc);
        if (std::strcmp(name, "aoffi") == 0)
            return static_cast<std::uint64_t>(o.aoffi);
        if (std::strcmp(name, "uai") == 0)
            return static_cast<std::uint64_t>(o.uai);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "nodep") == 0)
            return static_cast<std::uint64_t>(o.nodep);
        break;
    }
    case 502: {
        const auto& o = *static_cast<const DecodedTXD8_0*>(inst);
        if (std::strcmp(name, "rm16") == 0)
            return static_cast<std::uint64_t>(o.rm16);
        if (std::strcmp(name, "lc") == 0)
            return static_cast<std::uint64_t>(o.lc);
        if (std::strcmp(name, "aoffi") == 0)
            return static_cast<std::uint64_t>(o.aoffi);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "nodep") == 0)
            return static_cast<std::uint64_t>(o.nodep);
        break;
    }
    case 503: {
        const auto& o = *static_cast<const DecodedFOOTPRINT6*>(inst);
        if (std::strcmp(name, "b") == 0)
            return static_cast<std::uint64_t>(o.b);
        if (std::strcmp(name, "mode") == 0)
            return static_cast<std::uint64_t>(o.mode);
        if (std::strcmp(name, "lodctrl") == 0)
            return static_cast<std::uint64_t>(o.lodctrl);
        if (std::strcmp(name, "lodlc") == 0)
            return static_cast<std::uint64_t>(o.lodlc);
        if (std::strcmp(name, "div") == 0)
            return static_cast<std::uint64_t>(o.div);
        if (std::strcmp(name, "nodep") == 0)
            return static_cast<std::uint64_t>(o.nodep);
        if (std::strcmp(name, "scr") == 0)
            return static_cast<std::uint64_t>(o.scr);
        if (std::strcmp(name, "ndv") == 0)
            return static_cast<std::uint64_t>(o.ndv);
        break;
    }
    case 504: {
        const auto& o = *static_cast<const DecodedLDGSTS6_0*>(inst);
        if (std::strcmp(name, "e") == 0)
            return static_cast<std::uint64_t>(o.e);
        if (std::strcmp(name, "loc") == 0)
            return static_cast<std::uint64_t>(o.loc);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sp2") == 0)
            return static_cast<std::uint64_t>(o.sp2);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "fc") == 0)
            return static_cast<std::uint64_t>(o.fc);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        if (std::strcmp(name, "input_reg_sz_64_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_64_dist);
        break;
    }
    case 505: {
        const auto& o = *static_cast<const DecodedLDGSTS6_1*>(inst);
        if (std::strcmp(name, "e") == 0)
            return static_cast<std::uint64_t>(o.e);
        if (std::strcmp(name, "loc") == 0)
            return static_cast<std::uint64_t>(o.loc);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sp2") == 0)
            return static_cast<std::uint64_t>(o.sp2);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "fc") == 0)
            return static_cast<std::uint64_t>(o.fc);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        if (std::strcmp(name, "input_reg_sz_32_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_32_dist);
        if (std::strcmp(name, "input_reg_sz_64_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_64_dist);
        break;
    }
    case 506: {
        const auto& o = *static_cast<const DecodedLDGSTS8*>(inst);
        if (std::strcmp(name, "e") == 0)
            return static_cast<std::uint64_t>(o.e);
        if (std::strcmp(name, "loc") == 0)
            return static_cast<std::uint64_t>(o.loc);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sp2") == 0)
            return static_cast<std::uint64_t>(o.sp2);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "fc") == 0)
            return static_cast<std::uint64_t>(o.fc);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        if (std::strcmp(name, "input_reg_sz_64_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_64_dist);
        break;
    }
    case 507: {
        const auto& o = *static_cast<const DecodedSUQUERY7*>(inst);
        if (std::strcmp(name, "ba") == 0)
            return static_cast<std::uint64_t>(o.ba);
        if (std::strcmp(name, "dim") == 0)
            return static_cast<std::uint64_t>(o.dim);
        if (std::strcmp(name, "uai") == 0)
            return static_cast<std::uint64_t>(o.uai);
        break;
    }
    case 508: {
        const auto& o = *static_cast<const DecodedSUQUERY7_0*>(inst);
        if (std::strcmp(name, "ba") == 0)
            return static_cast<std::uint64_t>(o.ba);
        if (std::strcmp(name, "dim") == 0)
            return static_cast<std::uint64_t>(o.dim);
        break;
    }
    case 509: {
        const auto& o = *static_cast<const DecodedSTAS4*>(inst);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "input_reg_sz_64_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_64_dist);
        if (std::strcmp(name, "input_reg_sz_32_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_32_dist);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        break;
    }
    case 510: {
        const auto& o = *static_cast<const DecodedREDAS4*>(inst);
        if (std::strcmp(name, "op") == 0)
            return static_cast<std::uint64_t>(o.op);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "input_reg_sz_64_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_64_dist);
        if (std::strcmp(name, "input_reg_sz_32_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_32_dist);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        break;
    }
    case 513: {
        const auto& o = *static_cast<const DecodedHMMA9*>(inst);
        if (std::strcmp(name, "sp") == 0)
            return static_cast<std::uint64_t>(o.sp);
        if (std::strcmp(name, "spformat") == 0)
            return static_cast<std::uint64_t>(o.spformat);
        if (std::strcmp(name, "size") == 0)
            return static_cast<std::uint64_t>(o.size);
        if (std::strcmp(name, "dstfmt") == 0)
            return static_cast<std::uint64_t>(o.dstfmt);
        if (std::strcmp(name, "srcfmt") == 0)
            return static_cast<std::uint64_t>(o.srcfmt);
        if (std::strcmp(name, "reuse_src_e") == 0)
            return static_cast<std::uint64_t>(o.reuse_src_e);
        break;
    }
    case 514: {
        const auto& o = *static_cast<const DecodedTLD49*>(inst);
        if (std::strcmp(name, "scr") == 0)
            return static_cast<std::uint64_t>(o.scr);
        if (std::strcmp(name, "comp") == 0)
            return static_cast<std::uint64_t>(o.comp);
        if (std::strcmp(name, "rm16") == 0)
            return static_cast<std::uint64_t>(o.rm16);
        if (std::strcmp(name, "toff") == 0)
            return static_cast<std::uint64_t>(o.toff);
        if (std::strcmp(name, "uai") == 0)
            return static_cast<std::uint64_t>(o.uai);
        if (std::strcmp(name, "dc") == 0)
            return static_cast<std::uint64_t>(o.dc);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "nodep") == 0)
            return static_cast<std::uint64_t>(o.nodep);
        if (std::strcmp(name, "b") == 0)
            return static_cast<std::uint64_t>(o.b);
        break;
    }
    case 515: {
        const auto& o = *static_cast<const DecodedTLD49_0*>(inst);
        if (std::strcmp(name, "comp") == 0)
            return static_cast<std::uint64_t>(o.comp);
        if (std::strcmp(name, "f16rm") == 0)
            return static_cast<std::uint64_t>(o.f16rm);
        if (std::strcmp(name, "toff") == 0)
            return static_cast<std::uint64_t>(o.toff);
        if (std::strcmp(name, "dc") == 0)
            return static_cast<std::uint64_t>(o.dc);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "nodep") == 0)
            return static_cast<std::uint64_t>(o.nodep);
        if (std::strcmp(name, "b") == 0)
            return static_cast<std::uint64_t>(o.b);
        if (std::strcmp(name, "scr") == 0)
            return static_cast<std::uint64_t>(o.scr);
        break;
    }
    case 516: {
        const auto& o = *static_cast<const DecodedTLD49_1*>(inst);
        if (std::strcmp(name, "scr") == 0)
            return static_cast<std::uint64_t>(o.scr);
        if (std::strcmp(name, "comp") == 0)
            return static_cast<std::uint64_t>(o.comp);
        if (std::strcmp(name, "f16rm") == 0)
            return static_cast<std::uint64_t>(o.f16rm);
        if (std::strcmp(name, "toff") == 0)
            return static_cast<std::uint64_t>(o.toff);
        if (std::strcmp(name, "dc") == 0)
            return static_cast<std::uint64_t>(o.dc);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "nodep") == 0)
            return static_cast<std::uint64_t>(o.nodep);
        break;
    }
    case 517: {
        const auto& o = *static_cast<const DecodedTLD9*>(inst);
        if (std::strcmp(name, "scr") == 0)
            return static_cast<std::uint64_t>(o.scr);
        if (std::strcmp(name, "rm16") == 0)
            return static_cast<std::uint64_t>(o.rm16);
        if (std::strcmp(name, "lodlc") == 0)
            return static_cast<std::uint64_t>(o.lodlc);
        if (std::strcmp(name, "aoffi") == 0)
            return static_cast<std::uint64_t>(o.aoffi);
        if (std::strcmp(name, "uai") == 0)
            return static_cast<std::uint64_t>(o.uai);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "ms") == 0)
            return static_cast<std::uint64_t>(o.ms);
        if (std::strcmp(name, "cl") == 0)
            return static_cast<std::uint64_t>(o.cl);
        if (std::strcmp(name, "nodep") == 0)
            return static_cast<std::uint64_t>(o.nodep);
        if (std::strcmp(name, "b") == 0)
            return static_cast<std::uint64_t>(o.b);
        break;
    }
    case 518: {
        const auto& o = *static_cast<const DecodedTLD9_0*>(inst);
        if (std::strcmp(name, "f16rm") == 0)
            return static_cast<std::uint64_t>(o.f16rm);
        if (std::strcmp(name, "lodlc") == 0)
            return static_cast<std::uint64_t>(o.lodlc);
        if (std::strcmp(name, "aoffi") == 0)
            return static_cast<std::uint64_t>(o.aoffi);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "ms") == 0)
            return static_cast<std::uint64_t>(o.ms);
        if (std::strcmp(name, "cl") == 0)
            return static_cast<std::uint64_t>(o.cl);
        if (std::strcmp(name, "nodep") == 0)
            return static_cast<std::uint64_t>(o.nodep);
        if (std::strcmp(name, "b") == 0)
            return static_cast<std::uint64_t>(o.b);
        if (std::strcmp(name, "scr") == 0)
            return static_cast<std::uint64_t>(o.scr);
        break;
    }
    case 519: {
        const auto& o = *static_cast<const DecodedTLD9_1*>(inst);
        if (std::strcmp(name, "scr") == 0)
            return static_cast<std::uint64_t>(o.scr);
        if (std::strcmp(name, "f16rm") == 0)
            return static_cast<std::uint64_t>(o.f16rm);
        if (std::strcmp(name, "lodlc") == 0)
            return static_cast<std::uint64_t>(o.lodlc);
        if (std::strcmp(name, "aoffi") == 0)
            return static_cast<std::uint64_t>(o.aoffi);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "ms") == 0)
            return static_cast<std::uint64_t>(o.ms);
        if (std::strcmp(name, "cl") == 0)
            return static_cast<std::uint64_t>(o.cl);
        if (std::strcmp(name, "nodep") == 0)
            return static_cast<std::uint64_t>(o.nodep);
        break;
    }
    case 520: {
        const auto& o = *static_cast<const DecodedTMML7*>(inst);
        if (std::strcmp(name, "lod") == 0)
            return static_cast<std::uint64_t>(o.lod);
        if (std::strcmp(name, "div") == 0)
            return static_cast<std::uint64_t>(o.div);
        if (std::strcmp(name, "nodep") == 0)
            return static_cast<std::uint64_t>(o.nodep);
        if (std::strcmp(name, "b") == 0)
            return static_cast<std::uint64_t>(o.b);
        break;
    }
    case 521: {
        const auto& o = *static_cast<const DecodedTXD9*>(inst);
        if (std::strcmp(name, "rm16") == 0)
            return static_cast<std::uint64_t>(o.rm16);
        if (std::strcmp(name, "lc") == 0)
            return static_cast<std::uint64_t>(o.lc);
        if (std::strcmp(name, "aoffi") == 0)
            return static_cast<std::uint64_t>(o.aoffi);
        if (std::strcmp(name, "uai") == 0)
            return static_cast<std::uint64_t>(o.uai);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "nodep") == 0)
            return static_cast<std::uint64_t>(o.nodep);
        if (std::strcmp(name, "b") == 0)
            return static_cast<std::uint64_t>(o.b);
        break;
    }
    case 522: {
        const auto& o = *static_cast<const DecodedTXD9_0*>(inst);
        if (std::strcmp(name, "f16rm") == 0)
            return static_cast<std::uint64_t>(o.f16rm);
        if (std::strcmp(name, "lc") == 0)
            return static_cast<std::uint64_t>(o.lc);
        if (std::strcmp(name, "aoffi") == 0)
            return static_cast<std::uint64_t>(o.aoffi);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "nodep") == 0)
            return static_cast<std::uint64_t>(o.nodep);
        if (std::strcmp(name, "b") == 0)
            return static_cast<std::uint64_t>(o.b);
        break;
    }
    case 523: {
        const auto& o = *static_cast<const DecodedTXD9_1*>(inst);
        if (std::strcmp(name, "f16rm") == 0)
            return static_cast<std::uint64_t>(o.f16rm);
        if (std::strcmp(name, "lc") == 0)
            return static_cast<std::uint64_t>(o.lc);
        if (std::strcmp(name, "aoffi") == 0)
            return static_cast<std::uint64_t>(o.aoffi);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "nodep") == 0)
            return static_cast<std::uint64_t>(o.nodep);
        break;
    }
    case 524: {
        const auto& o = *static_cast<const DecodedTXQ6*>(inst);
        if (std::strcmp(name, "nodep") == 0)
            return static_cast<std::uint64_t>(o.nodep);
        if (std::strcmp(name, "b") == 0)
            return static_cast<std::uint64_t>(o.b);
        break;
    }
    case 525: {
        const auto& o = *static_cast<const DecodedFOOTPRINT7*>(inst);
        if (std::strcmp(name, "b") == 0)
            return static_cast<std::uint64_t>(o.b);
        if (std::strcmp(name, "mode") == 0)
            return static_cast<std::uint64_t>(o.mode);
        if (std::strcmp(name, "lodctrl") == 0)
            return static_cast<std::uint64_t>(o.lodctrl);
        if (std::strcmp(name, "lodlc") == 0)
            return static_cast<std::uint64_t>(o.lodlc);
        if (std::strcmp(name, "div") == 0)
            return static_cast<std::uint64_t>(o.div);
        if (std::strcmp(name, "nodep") == 0)
            return static_cast<std::uint64_t>(o.nodep);
        if (std::strcmp(name, "scr") == 0)
            return static_cast<std::uint64_t>(o.scr);
        break;
    }
    case 526: {
        const auto& o = *static_cast<const DecodedSUATOM7*>(inst);
        if (std::strcmp(name, "d") == 0)
            return static_cast<std::uint64_t>(o.d);
        if (std::strcmp(name, "ba") == 0)
            return static_cast<std::uint64_t>(o.ba);
        if (std::strcmp(name, "dim") == 0)
            return static_cast<std::uint64_t>(o.dim);
        if (std::strcmp(name, "uai") == 0)
            return static_cast<std::uint64_t>(o.uai);
        if (std::strcmp(name, "op") == 0)
            return static_cast<std::uint64_t>(o.op);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        if (std::strcmp(name, "clamp") == 0)
            return static_cast<std::uint64_t>(o.clamp);
        break;
    }
    case 527: {
        const auto& o = *static_cast<const DecodedSUATOM7_0*>(inst);
        if (std::strcmp(name, "d") == 0)
            return static_cast<std::uint64_t>(o.d);
        if (std::strcmp(name, "ba") == 0)
            return static_cast<std::uint64_t>(o.ba);
        if (std::strcmp(name, "dim") == 0)
            return static_cast<std::uint64_t>(o.dim);
        if (std::strcmp(name, "op") == 0)
            return static_cast<std::uint64_t>(o.op);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        if (std::strcmp(name, "clamp") == 0)
            return static_cast<std::uint64_t>(o.clamp);
        break;
    }
    case 528: {
        const auto& o = *static_cast<const DecodedSULD6*>(inst);
        if (std::strcmp(name, "p") == 0)
            return static_cast<std::uint64_t>(o.p);
        if (std::strcmp(name, "dim") == 0)
            return static_cast<std::uint64_t>(o.dim);
        if (std::strcmp(name, "uai") == 0)
            return static_cast<std::uint64_t>(o.uai);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        if (std::strcmp(name, "rgba") == 0)
            return static_cast<std::uint64_t>(o.rgba);
        if (std::strcmp(name, "clamp") == 0)
            return static_cast<std::uint64_t>(o.clamp);
        if (std::strcmp(name, "d") == 0)
            return static_cast<std::uint64_t>(o.d);
        if (std::strcmp(name, "ba") == 0)
            return static_cast<std::uint64_t>(o.ba);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        break;
    }
    case 529: {
        const auto& o = *static_cast<const DecodedSULD6_0*>(inst);
        if (std::strcmp(name, "p") == 0)
            return static_cast<std::uint64_t>(o.p);
        if (std::strcmp(name, "dim") == 0)
            return static_cast<std::uint64_t>(o.dim);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        if (std::strcmp(name, "rgba") == 0)
            return static_cast<std::uint64_t>(o.rgba);
        if (std::strcmp(name, "clamp") == 0)
            return static_cast<std::uint64_t>(o.clamp);
        if (std::strcmp(name, "d") == 0)
            return static_cast<std::uint64_t>(o.d);
        if (std::strcmp(name, "ba") == 0)
            return static_cast<std::uint64_t>(o.ba);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        break;
    }
    case 530: {
        const auto& o = *static_cast<const DecodedSUST5*>(inst);
        if (std::strcmp(name, "p") == 0)
            return static_cast<std::uint64_t>(o.p);
        if (std::strcmp(name, "dim") == 0)
            return static_cast<std::uint64_t>(o.dim);
        if (std::strcmp(name, "uai") == 0)
            return static_cast<std::uint64_t>(o.uai);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        if (std::strcmp(name, "rgba") == 0)
            return static_cast<std::uint64_t>(o.rgba);
        if (std::strcmp(name, "clamp") == 0)
            return static_cast<std::uint64_t>(o.clamp);
        if (std::strcmp(name, "d") == 0)
            return static_cast<std::uint64_t>(o.d);
        if (std::strcmp(name, "ba") == 0)
            return static_cast<std::uint64_t>(o.ba);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        break;
    }
    case 531: {
        const auto& o = *static_cast<const DecodedSUST5_0*>(inst);
        if (std::strcmp(name, "p") == 0)
            return static_cast<std::uint64_t>(o.p);
        if (std::strcmp(name, "dim") == 0)
            return static_cast<std::uint64_t>(o.dim);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        if (std::strcmp(name, "rgba") == 0)
            return static_cast<std::uint64_t>(o.rgba);
        if (std::strcmp(name, "clamp") == 0)
            return static_cast<std::uint64_t>(o.clamp);
        if (std::strcmp(name, "d") == 0)
            return static_cast<std::uint64_t>(o.d);
        if (std::strcmp(name, "ba") == 0)
            return static_cast<std::uint64_t>(o.ba);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        break;
    }
    case 532: {
        const auto& o = *static_cast<const DecodedSURED5*>(inst);
        if (std::strcmp(name, "d") == 0)
            return static_cast<std::uint64_t>(o.d);
        if (std::strcmp(name, "ba") == 0)
            return static_cast<std::uint64_t>(o.ba);
        if (std::strcmp(name, "dim") == 0)
            return static_cast<std::uint64_t>(o.dim);
        if (std::strcmp(name, "uai") == 0)
            return static_cast<std::uint64_t>(o.uai);
        if (std::strcmp(name, "op") == 0)
            return static_cast<std::uint64_t>(o.op);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        if (std::strcmp(name, "clamp") == 0)
            return static_cast<std::uint64_t>(o.clamp);
        break;
    }
    case 533: {
        const auto& o = *static_cast<const DecodedSURED5_0*>(inst);
        if (std::strcmp(name, "d") == 0)
            return static_cast<std::uint64_t>(o.d);
        if (std::strcmp(name, "ba") == 0)
            return static_cast<std::uint64_t>(o.ba);
        if (std::strcmp(name, "dim") == 0)
            return static_cast<std::uint64_t>(o.dim);
        if (std::strcmp(name, "op") == 0)
            return static_cast<std::uint64_t>(o.op);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        if (std::strcmp(name, "clamp") == 0)
            return static_cast<std::uint64_t>(o.clamp);
        break;
    }
    case 534: {
        const auto& o = *static_cast<const DecodedLDGSTS7*>(inst);
        if (std::strcmp(name, "e") == 0)
            return static_cast<std::uint64_t>(o.e);
        if (std::strcmp(name, "loc") == 0)
            return static_cast<std::uint64_t>(o.loc);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sp2") == 0)
            return static_cast<std::uint64_t>(o.sp2);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "fc") == 0)
            return static_cast<std::uint64_t>(o.fc);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        if (std::strcmp(name, "input_reg_sz_64_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_64_dist);
        break;
    }
    case 535: {
        const auto& o = *static_cast<const DecodedVIMNMX35*>(inst);
        if (std::strcmp(name, "fmt") == 0)
            return static_cast<std::uint64_t>(o.fmt);
        if (std::strcmp(name, "relu") == 0)
            return static_cast<std::uint64_t>(o.relu);
        break;
    }
    case 536: {
        const auto& o = *static_cast<const DecodedIADD6*>(inst);
        if (std::strcmp(name, "X") == 0)
            return static_cast<std::uint64_t>(o.X);
        if (std::strcmp(name, "xor") == 0)
            return static_cast<std::uint64_t>(o.xor_);
        break;
    }
    case 537: {
        const auto& o = *static_cast<const DecodedVABSDIFF5*>(inst);
        if (std::strcmp(name, "fmt") == 0)
            return static_cast<std::uint64_t>(o.fmt);
        break;
    }
    case 538: {
        const auto& o = *static_cast<const DecodedVABSDIFF45*>(inst);
        if (std::strcmp(name, "fmt") == 0)
            return static_cast<std::uint64_t>(o.fmt);
        if (std::strcmp(name, "red") == 0)
            return static_cast<std::uint64_t>(o.red);
        break;
    }
    case 539: {
        const auto& o = *static_cast<const DecodedIMNMX4*>(inst);
        if (std::strcmp(name, "fmt") == 0)
            return static_cast<std::uint64_t>(o.fmt);
        break;
    }
    case 540: {
        const auto& o = *static_cast<const DecodedSCATTER6*>(inst);
        if (std::strcmp(name, "mode") == 0)
            return static_cast<std::uint64_t>(o.mode);
        if (std::strcmp(name, "elsize") == 0)
            return static_cast<std::uint64_t>(o.elsize);
        if (std::strcmp(name, "idxtype") == 0)
            return static_cast<std::uint64_t>(o.idxtype);
        if (std::strcmp(name, "extract") == 0)
            return static_cast<std::uint64_t>(o.extract);
        if (std::strcmp(name, "idxtype_extract") == 0)
            return static_cast<std::uint64_t>(o.idxtype_extract);
        if (std::strcmp(name, "idxsize") == 0)
            return static_cast<std::uint64_t>(o.idxsize);
        if (std::strcmp(name, "sparse") == 0)
            return static_cast<std::uint64_t>(o.sparse);
        break;
    }
    case 541: {
        const auto& o = *static_cast<const DecodedBITEXTRACT4*>(inst);
        if (std::strcmp(name, "datasize") == 0)
            return static_cast<std::uint64_t>(o.datasize);
        if (std::strcmp(name, "bitsel") == 0)
            return static_cast<std::uint64_t>(o.bitsel);
        break;
    }
    case 542: {
        const auto& o = *static_cast<const DecodedGATHER7*>(inst);
        if (std::strcmp(name, "datasize") == 0)
            return static_cast<std::uint64_t>(o.datasize);
        if (std::strcmp(name, "idxsize") == 0)
            return static_cast<std::uint64_t>(o.idxsize);
        if (std::strcmp(name, "num") == 0)
            return static_cast<std::uint64_t>(o.num);
        break;
    }
    case 543: {
        const auto& o = *static_cast<const DecodedGENMETADATA6_0*>(inst);
        if (std::strcmp(name, "func") == 0)
            return static_cast<std::uint64_t>(o.func);
        if (std::strcmp(name, "fmt") == 0)
            return static_cast<std::uint64_t>(o.fmt);
        if (std::strcmp(name, "idxsize") == 0)
            return static_cast<std::uint64_t>(o.idxsize);
        if (std::strcmp(name, "num") == 0)
            return static_cast<std::uint64_t>(o.num);
        break;
    }
    case 544: {
        const auto& o = *static_cast<const DecodedGENMETADATA6_1*>(inst);
        if (std::strcmp(name, "func") == 0)
            return static_cast<std::uint64_t>(o.func);
        if (std::strcmp(name, "fmt") == 0)
            return static_cast<std::uint64_t>(o.fmt);
        if (std::strcmp(name, "idxsize") == 0)
            return static_cast<std::uint64_t>(o.idxsize);
        if (std::strcmp(name, "num") == 0)
            return static_cast<std::uint64_t>(o.num);
        if (std::strcmp(name, "seq") == 0)
            return static_cast<std::uint64_t>(o.seq);
        if (std::strcmp(name, "sortidx") == 0)
            return static_cast<std::uint64_t>(o.sortidx);
        break;
    }
    case 545: {
        const auto& o = *static_cast<const DecodedVIADDMNMX5*>(inst);
        if (std::strcmp(name, "fmt") == 0)
            return static_cast<std::uint64_t>(o.fmt);
        if (std::strcmp(name, "relu") == 0)
            return static_cast<std::uint64_t>(o.relu);
        break;
    }
    case 546: {
        const auto& o = *static_cast<const DecodedVHMNMX5*>(inst);
        if (std::strcmp(name, "ofmt") == 0)
            return static_cast<std::uint64_t>(o.ofmt);
        if (std::strcmp(name, "ftz") == 0)
            return static_cast<std::uint64_t>(o.ftz);
        if (std::strcmp(name, "nan") == 0)
            return static_cast<std::uint64_t>(o.nan);
        if (std::strcmp(name, "xorsign") == 0)
            return static_cast<std::uint64_t>(o.xorsign);
        if (std::strcmp(name, "iswzA") == 0)
            return static_cast<std::uint64_t>(o.iswzA);
        if (std::strcmp(name, "iswzB") == 0)
            return static_cast<std::uint64_t>(o.iswzB);
        if (std::strcmp(name, "iswzC") == 0)
            return static_cast<std::uint64_t>(o.iswzC);
        break;
    }
    case 547: {
        const auto& o = *static_cast<const DecodedVIMNMX6*>(inst);
        if (std::strcmp(name, "fmt") == 0)
            return static_cast<std::uint64_t>(o.fmt);
        if (std::strcmp(name, "relu") == 0)
            return static_cast<std::uint64_t>(o.relu);
        break;
    }
    case 548: {
        const auto& o = *static_cast<const DecodedFFMA24*>(inst);
        if (std::strcmp(name, "fmz") == 0)
            return static_cast<std::uint64_t>(o.fmz);
        if (std::strcmp(name, "rnd") == 0)
            return static_cast<std::uint64_t>(o.rnd);
        if (std::strcmp(name, "iswzA") == 0)
            return static_cast<std::uint64_t>(o.iswzA);
        if (std::strcmp(name, "negA") == 0)
            return static_cast<std::uint64_t>(o.negA);
        if (std::strcmp(name, "iswzB") == 0)
            return static_cast<std::uint64_t>(o.iswzB);
        if (std::strcmp(name, "iswzC") == 0)
            return static_cast<std::uint64_t>(o.iswzC);
        if (std::strcmp(name, "negC") == 0)
            return static_cast<std::uint64_t>(o.negC);
        break;
    }
    case 549: {
        const auto& o = *static_cast<const DecodedFMUL23*>(inst);
        if (std::strcmp(name, "fmz") == 0)
            return static_cast<std::uint64_t>(o.fmz);
        if (std::strcmp(name, "rnd") == 0)
            return static_cast<std::uint64_t>(o.rnd);
        if (std::strcmp(name, "iswzA") == 0)
            return static_cast<std::uint64_t>(o.iswzA);
        if (std::strcmp(name, "negA") == 0)
            return static_cast<std::uint64_t>(o.negA);
        if (std::strcmp(name, "iswzB") == 0)
            return static_cast<std::uint64_t>(o.iswzB);
        break;
    }
    case 550: {
        const auto& o = *static_cast<const DecodedFADD23*>(inst);
        if (std::strcmp(name, "ftz") == 0)
            return static_cast<std::uint64_t>(o.ftz);
        if (std::strcmp(name, "rnd") == 0)
            return static_cast<std::uint64_t>(o.rnd);
        if (std::strcmp(name, "iswzA") == 0)
            return static_cast<std::uint64_t>(o.iswzA);
        if (std::strcmp(name, "negA") == 0)
            return static_cast<std::uint64_t>(o.negA);
        if (std::strcmp(name, "iswzC") == 0)
            return static_cast<std::uint64_t>(o.iswzC);
        if (std::strcmp(name, "negC") == 0)
            return static_cast<std::uint64_t>(o.negC);
        break;
    }
    case 551: {
        const auto& o = *static_cast<const DecodedFMNMX35*>(inst);
        if (std::strcmp(name, "ftz") == 0)
            return static_cast<std::uint64_t>(o.ftz);
        if (std::strcmp(name, "nan") == 0)
            return static_cast<std::uint64_t>(o.nan);
        break;
    }
    case 552: {
        const auto& o = *static_cast<const DecodedQFMA44*>(inst);
        if (std::strcmp(name, "CDfmt") == 0)
            return static_cast<std::uint64_t>(o.CDfmt);
        if (std::strcmp(name, "Afmt") == 0)
            return static_cast<std::uint64_t>(o.Afmt);
        if (std::strcmp(name, "Bfmt") == 0)
            return static_cast<std::uint64_t>(o.Bfmt);
        if (std::strcmp(name, "SATFINITE") == 0)
            return static_cast<std::uint64_t>(o.SATFINITE_);
        if (std::strcmp(name, "iswzA") == 0)
            return static_cast<std::uint64_t>(o.iswzA);
        if (std::strcmp(name, "iswzB") == 0)
            return static_cast<std::uint64_t>(o.iswzB);
        if (std::strcmp(name, "iswzC") == 0)
            return static_cast<std::uint64_t>(o.iswzC);
        if (std::strcmp(name, "iswzC_as_B") == 0)
            return static_cast<std::uint64_t>(o.iswzC_as_B);
        break;
    }
    case 553: {
        const auto& o = *static_cast<const DecodedQMUL43*>(inst);
        if (std::strcmp(name, "Dfmt") == 0)
            return static_cast<std::uint64_t>(o.Dfmt);
        if (std::strcmp(name, "Afmt") == 0)
            return static_cast<std::uint64_t>(o.Afmt);
        if (std::strcmp(name, "Bfmt") == 0)
            return static_cast<std::uint64_t>(o.Bfmt);
        if (std::strcmp(name, "SATFINITE") == 0)
            return static_cast<std::uint64_t>(o.SATFINITE_);
        if (std::strcmp(name, "iswzA") == 0)
            return static_cast<std::uint64_t>(o.iswzA);
        if (std::strcmp(name, "iswzB") == 0)
            return static_cast<std::uint64_t>(o.iswzB);
        break;
    }
    case 554: {
        const auto& o = *static_cast<const DecodedQADD43*>(inst);
        if (std::strcmp(name, "CDfmt") == 0)
            return static_cast<std::uint64_t>(o.CDfmt);
        if (std::strcmp(name, "Afmt") == 0)
            return static_cast<std::uint64_t>(o.Afmt);
        if (std::strcmp(name, "SATFINITE") == 0)
            return static_cast<std::uint64_t>(o.SATFINITE_);
        if (std::strcmp(name, "iswzA") == 0)
            return static_cast<std::uint64_t>(o.iswzA);
        if (std::strcmp(name, "iswzC") == 0)
            return static_cast<std::uint64_t>(o.iswzC);
        break;
    }
    case 555: {
        const auto& o = *static_cast<const DecodedCREDUX2*>(inst);
        if (std::strcmp(name, "op") == 0)
            return static_cast<std::uint64_t>(o.op);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "NaN") == 0)
            return static_cast<std::uint64_t>(o.NaN);
        break;
    }
    case 556: {
        const auto& o = *static_cast<const DecodedSUATOM5*>(inst);
        if (std::strcmp(name, "d") == 0)
            return static_cast<std::uint64_t>(o.d);
        if (std::strcmp(name, "ba") == 0)
            return static_cast<std::uint64_t>(o.ba);
        if (std::strcmp(name, "dim") == 0)
            return static_cast<std::uint64_t>(o.dim);
        if (std::strcmp(name, "op") == 0)
            return static_cast<std::uint64_t>(o.op);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        if (std::strcmp(name, "clamp") == 0)
            return static_cast<std::uint64_t>(o.clamp);
        break;
    }
    case 557: {
        const auto& o = *static_cast<const DecodedSURED3*>(inst);
        if (std::strcmp(name, "d") == 0)
            return static_cast<std::uint64_t>(o.d);
        if (std::strcmp(name, "ba") == 0)
            return static_cast<std::uint64_t>(o.ba);
        if (std::strcmp(name, "dim") == 0)
            return static_cast<std::uint64_t>(o.dim);
        if (std::strcmp(name, "op") == 0)
            return static_cast<std::uint64_t>(o.op);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        if (std::strcmp(name, "clamp") == 0)
            return static_cast<std::uint64_t>(o.clamp);
        break;
    }
    case 558: {
        const auto& o = *static_cast<const DecodedVHMNMX6*>(inst);
        if (std::strcmp(name, "ofmt") == 0)
            return static_cast<std::uint64_t>(o.ofmt);
        if (std::strcmp(name, "ftz") == 0)
            return static_cast<std::uint64_t>(o.ftz);
        if (std::strcmp(name, "nan") == 0)
            return static_cast<std::uint64_t>(o.nan);
        if (std::strcmp(name, "xorsign") == 0)
            return static_cast<std::uint64_t>(o.xorsign);
        if (std::strcmp(name, "iswzA") == 0)
            return static_cast<std::uint64_t>(o.iswzA);
        if (std::strcmp(name, "iswzC") == 0)
            return static_cast<std::uint64_t>(o.iswzC);
        break;
    }
    case 559: {
        const auto& o = *static_cast<const DecodedSULD4*>(inst);
        if (std::strcmp(name, "p") == 0)
            return static_cast<std::uint64_t>(o.p);
        if (std::strcmp(name, "dim") == 0)
            return static_cast<std::uint64_t>(o.dim);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        if (std::strcmp(name, "rgba") == 0)
            return static_cast<std::uint64_t>(o.rgba);
        if (std::strcmp(name, "clamp") == 0)
            return static_cast<std::uint64_t>(o.clamp);
        if (std::strcmp(name, "d") == 0)
            return static_cast<std::uint64_t>(o.d);
        if (std::strcmp(name, "ba") == 0)
            return static_cast<std::uint64_t>(o.ba);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        break;
    }
    case 560: {
        const auto& o = *static_cast<const DecodedSUST3*>(inst);
        if (std::strcmp(name, "p") == 0)
            return static_cast<std::uint64_t>(o.p);
        if (std::strcmp(name, "dim") == 0)
            return static_cast<std::uint64_t>(o.dim);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        if (std::strcmp(name, "rgba") == 0)
            return static_cast<std::uint64_t>(o.rgba);
        if (std::strcmp(name, "clamp") == 0)
            return static_cast<std::uint64_t>(o.clamp);
        if (std::strcmp(name, "d") == 0)
            return static_cast<std::uint64_t>(o.d);
        if (std::strcmp(name, "ba") == 0)
            return static_cast<std::uint64_t>(o.ba);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        break;
    }
    case 561: {
        const auto& o = *static_cast<const DecodedSUQUERY5*>(inst);
        if (std::strcmp(name, "ba") == 0)
            return static_cast<std::uint64_t>(o.ba);
        if (std::strcmp(name, "dim") == 0)
            return static_cast<std::uint64_t>(o.dim);
        break;
    }
    case 562: {
        const auto& o = *static_cast<const DecodedUTCBAR1*>(inst);
        if (std::strcmp(name, "cluster_sz") == 0)
            return static_cast<std::uint64_t>(o.cluster_sz);
        if (std::strcmp(name, "flush") == 0)
            return static_cast<std::uint64_t>(o.flush);
        if (std::strcmp(name, "one") == 0)
            return static_cast<std::uint64_t>(o.one);
        break;
    }
    case 564: {
        const auto& o = *static_cast<const DecodedUSTGR4*>(inst);
        if (std::strcmp(name, "e") == 0)
            return static_cast<std::uint64_t>(o.e);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "cop2") == 0)
            return static_cast<std::uint64_t>(o.cop2);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "one") == 0)
            return static_cast<std::uint64_t>(o.one);
        break;
    }
    case 565: {
        const auto& o = *static_cast<const DecodedUREDGR4*>(inst);
        if (std::strcmp(name, "e") == 0)
            return static_cast<std::uint64_t>(o.e);
        if (std::strcmp(name, "op") == 0)
            return static_cast<std::uint64_t>(o.op);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "cop2") == 0)
            return static_cast<std::uint64_t>(o.cop2);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "one") == 0)
            return static_cast<std::uint64_t>(o.one);
        break;
    }
    case 566: {
        const auto& o = *static_cast<const DecodedUTCATOMSWS5*>(inst);
        if (std::strcmp(name, "cluster_sz") == 0)
            return static_cast<std::uint64_t>(o.cluster_sz);
        if (std::strcmp(name, "op") == 0)
            return static_cast<std::uint64_t>(o.op);
        if (std::strcmp(name, "one") == 0)
            return static_cast<std::uint64_t>(o.one);
        break;
    }
    case 567: {
        const auto& o = *static_cast<const DecodedUTCBAR4*>(inst);
        if (std::strcmp(name, "cluster_sz") == 0)
            return static_cast<std::uint64_t>(o.cluster_sz);
        if (std::strcmp(name, "paramtype") == 0)
            return static_cast<std::uint64_t>(o.paramtype);
        if (std::strcmp(name, "wakeup") == 0)
            return static_cast<std::uint64_t>(o.wakeup);
        if (std::strcmp(name, "multicast") == 0)
            return static_cast<std::uint64_t>(o.multicast);
        if (std::strcmp(name, "one") == 0)
            return static_cast<std::uint64_t>(o.one);
        break;
    }
    case 568: {
        const auto& o = *static_cast<const DecodedUTCATOMSWS4*>(inst);
        if (std::strcmp(name, "cluster_sz") == 0)
            return static_cast<std::uint64_t>(o.cluster_sz);
        if (std::strcmp(name, "op") == 0)
            return static_cast<std::uint64_t>(o.op);
        if (std::strcmp(name, "align") == 0)
            return static_cast<std::uint64_t>(o.align);
        if (std::strcmp(name, "one") == 0)
            return static_cast<std::uint64_t>(o.one);
        break;
    }
    case 569: {
        const auto& o = *static_cast<const DecodedUTCHMMA14_0*>(inst);
        if (std::strcmp(name, "cluster_sz") == 0)
            return static_cast<std::uint64_t>(o.cluster_sz);
        if (std::strcmp(name, "ws") == 0)
            return static_cast<std::uint64_t>(o.ws);
        if (std::strcmp(name, "reuse_a") == 0)
            return static_cast<std::uint64_t>(o.reuse_a);
        if (std::strcmp(name, "keep_a") == 0)
            return static_cast<std::uint64_t>(o.keep_a);
        if (std::strcmp(name, "reuse_b") == 0)
            return static_cast<std::uint64_t>(o.reuse_b);
        if (std::strcmp(name, "keep_b") == 0)
            return static_cast<std::uint64_t>(o.keep_b);
        if (std::strcmp(name, "buffer") == 0)
            return static_cast<std::uint64_t>(o.buffer);
        if (std::strcmp(name, "one") == 0)
            return static_cast<std::uint64_t>(o.one);
        break;
    }
    case 570: {
        const auto& o = *static_cast<const DecodedUTCHMMA14_1*>(inst);
        if (std::strcmp(name, "cluster_sz") == 0)
            return static_cast<std::uint64_t>(o.cluster_sz);
        if (std::strcmp(name, "ws") == 0)
            return static_cast<std::uint64_t>(o.ws);
        if (std::strcmp(name, "ashift") == 0)
            return static_cast<std::uint64_t>(o.ashift);
        if (std::strcmp(name, "reuse_a") == 0)
            return static_cast<std::uint64_t>(o.reuse_a);
        if (std::strcmp(name, "keep_a") == 0)
            return static_cast<std::uint64_t>(o.keep_a);
        if (std::strcmp(name, "reuse_b") == 0)
            return static_cast<std::uint64_t>(o.reuse_b);
        if (std::strcmp(name, "keep_b") == 0)
            return static_cast<std::uint64_t>(o.keep_b);
        if (std::strcmp(name, "buffer") == 0)
            return static_cast<std::uint64_t>(o.buffer);
        if (std::strcmp(name, "one") == 0)
            return static_cast<std::uint64_t>(o.one);
        break;
    }
    case 571: {
        const auto& o = *static_cast<const DecodedUTCIMMA13_0*>(inst);
        if (std::strcmp(name, "cluster_sz") == 0)
            return static_cast<std::uint64_t>(o.cluster_sz);
        if (std::strcmp(name, "ws") == 0)
            return static_cast<std::uint64_t>(o.ws);
        if (std::strcmp(name, "reuse_a") == 0)
            return static_cast<std::uint64_t>(o.reuse_a);
        if (std::strcmp(name, "keep_a") == 0)
            return static_cast<std::uint64_t>(o.keep_a);
        if (std::strcmp(name, "reuse_b") == 0)
            return static_cast<std::uint64_t>(o.reuse_b);
        if (std::strcmp(name, "keep_b") == 0)
            return static_cast<std::uint64_t>(o.keep_b);
        if (std::strcmp(name, "buffer") == 0)
            return static_cast<std::uint64_t>(o.buffer);
        if (std::strcmp(name, "one") == 0)
            return static_cast<std::uint64_t>(o.one);
        break;
    }
    case 572: {
        const auto& o = *static_cast<const DecodedUTCIMMA13_1*>(inst);
        if (std::strcmp(name, "cluster_sz") == 0)
            return static_cast<std::uint64_t>(o.cluster_sz);
        if (std::strcmp(name, "ws") == 0)
            return static_cast<std::uint64_t>(o.ws);
        if (std::strcmp(name, "ashift") == 0)
            return static_cast<std::uint64_t>(o.ashift);
        if (std::strcmp(name, "reuse_a") == 0)
            return static_cast<std::uint64_t>(o.reuse_a);
        if (std::strcmp(name, "keep_a") == 0)
            return static_cast<std::uint64_t>(o.keep_a);
        if (std::strcmp(name, "reuse_b") == 0)
            return static_cast<std::uint64_t>(o.reuse_b);
        if (std::strcmp(name, "keep_b") == 0)
            return static_cast<std::uint64_t>(o.keep_b);
        if (std::strcmp(name, "buffer") == 0)
            return static_cast<std::uint64_t>(o.buffer);
        if (std::strcmp(name, "one") == 0)
            return static_cast<std::uint64_t>(o.one);
        break;
    }
    case 573: {
        const auto& o = *static_cast<const DecodedUTCOMMA14_0*>(inst);
        if (std::strcmp(name, "cluster_sz") == 0)
            return static_cast<std::uint64_t>(o.cluster_sz);
        if (std::strcmp(name, "scale_vector_sz") == 0)
            return static_cast<std::uint64_t>(o.scale_vector_sz);
        if (std::strcmp(name, "reuse_a") == 0)
            return static_cast<std::uint64_t>(o.reuse_a);
        if (std::strcmp(name, "keep_a") == 0)
            return static_cast<std::uint64_t>(o.keep_a);
        if (std::strcmp(name, "one") == 0)
            return static_cast<std::uint64_t>(o.one);
        break;
    }
    case 574: {
        const auto& o = *static_cast<const DecodedUTCOMMA14_1*>(inst);
        if (std::strcmp(name, "cluster_sz") == 0)
            return static_cast<std::uint64_t>(o.cluster_sz);
        if (std::strcmp(name, "scale_vector_sz") == 0)
            return static_cast<std::uint64_t>(o.scale_vector_sz);
        if (std::strcmp(name, "reuse_a") == 0)
            return static_cast<std::uint64_t>(o.reuse_a);
        if (std::strcmp(name, "keep_a") == 0)
            return static_cast<std::uint64_t>(o.keep_a);
        if (std::strcmp(name, "one") == 0)
            return static_cast<std::uint64_t>(o.one);
        break;
    }
    case 575: {
        const auto& o = *static_cast<const DecodedUTCQMMA13_0*>(inst);
        if (std::strcmp(name, "cluster_sz") == 0)
            return static_cast<std::uint64_t>(o.cluster_sz);
        if (std::strcmp(name, "ws") == 0)
            return static_cast<std::uint64_t>(o.ws);
        if (std::strcmp(name, "reuse_a") == 0)
            return static_cast<std::uint64_t>(o.reuse_a);
        if (std::strcmp(name, "keep_a") == 0)
            return static_cast<std::uint64_t>(o.keep_a);
        if (std::strcmp(name, "reuse_b") == 0)
            return static_cast<std::uint64_t>(o.reuse_b);
        if (std::strcmp(name, "keep_b") == 0)
            return static_cast<std::uint64_t>(o.keep_b);
        if (std::strcmp(name, "buffer") == 0)
            return static_cast<std::uint64_t>(o.buffer);
        if (std::strcmp(name, "one") == 0)
            return static_cast<std::uint64_t>(o.one);
        break;
    }
    case 576: {
        const auto& o = *static_cast<const DecodedUTCQMMA13_1*>(inst);
        if (std::strcmp(name, "cluster_sz") == 0)
            return static_cast<std::uint64_t>(o.cluster_sz);
        if (std::strcmp(name, "ws") == 0)
            return static_cast<std::uint64_t>(o.ws);
        if (std::strcmp(name, "ashift") == 0)
            return static_cast<std::uint64_t>(o.ashift);
        if (std::strcmp(name, "reuse_a") == 0)
            return static_cast<std::uint64_t>(o.reuse_a);
        if (std::strcmp(name, "keep_a") == 0)
            return static_cast<std::uint64_t>(o.keep_a);
        if (std::strcmp(name, "reuse_b") == 0)
            return static_cast<std::uint64_t>(o.reuse_b);
        if (std::strcmp(name, "keep_b") == 0)
            return static_cast<std::uint64_t>(o.keep_b);
        if (std::strcmp(name, "buffer") == 0)
            return static_cast<std::uint64_t>(o.buffer);
        if (std::strcmp(name, "one") == 0)
            return static_cast<std::uint64_t>(o.one);
        break;
    }
    case 577: {
        const auto& o = *static_cast<const DecodedUTCATOMSWS3*>(inst);
        if (std::strcmp(name, "cluster_sz") == 0)
            return static_cast<std::uint64_t>(o.cluster_sz);
        if (std::strcmp(name, "op") == 0)
            return static_cast<std::uint64_t>(o.op);
        if (std::strcmp(name, "one") == 0)
            return static_cast<std::uint64_t>(o.one);
        break;
    }
    case 578: {
        const auto& o = *static_cast<const DecodedUTCSTSWS2*>(inst);
        if (std::strcmp(name, "cluster_sz") == 0)
            return static_cast<std::uint64_t>(o.cluster_sz);
        if (std::strcmp(name, "one") == 0)
            return static_cast<std::uint64_t>(o.one);
        break;
    }
    case 579: {
        const auto& o = *static_cast<const DecodedUTCLDSWS2*>(inst);
        if (std::strcmp(name, "cluster_sz") == 0)
            return static_cast<std::uint64_t>(o.cluster_sz);
        if (std::strcmp(name, "one") == 0)
            return static_cast<std::uint64_t>(o.one);
        break;
    }
    case 580: {
        const auto& o = *static_cast<const DecodedUTCSHIFT4*>(inst);
        if (std::strcmp(name, "cluster_sz") == 0)
            return static_cast<std::uint64_t>(o.cluster_sz);
        if (std::strcmp(name, "mode") == 0)
            return static_cast<std::uint64_t>(o.mode);
        if (std::strcmp(name, "one") == 0)
            return static_cast<std::uint64_t>(o.one);
        break;
    }
    case 581: {
        const auto& o = *static_cast<const DecodedUTCCP6*>(inst);
        if (std::strcmp(name, "dst") == 0)
            return static_cast<std::uint64_t>(o.dst);
        if (std::strcmp(name, "src") == 0)
            return static_cast<std::uint64_t>(o.src);
        if (std::strcmp(name, "cluster_sz") == 0)
            return static_cast<std::uint64_t>(o.cluster_sz);
        if (std::strcmp(name, "mode") == 0)
            return static_cast<std::uint64_t>(o.mode);
        if (std::strcmp(name, "src_fmt") == 0)
            return static_cast<std::uint64_t>(o.src_fmt);
        if (std::strcmp(name, "one") == 0)
            return static_cast<std::uint64_t>(o.one);
        break;
    }
    case 582: {
        const auto& o = *static_cast<const DecodedSTT5*>(inst);
        if (std::strcmp(name, "size") == 0)
            return static_cast<std::uint64_t>(o.size);
        break;
    }
    case 583: {
        const auto& o = *static_cast<const DecodedSTTM5*>(inst);
        if (std::strcmp(name, "layout") == 0)
            return static_cast<std::uint64_t>(o.layout);
        if (std::strcmp(name, "num") == 0)
            return static_cast<std::uint64_t>(o.num);
        if (std::strcmp(name, "expand") == 0)
            return static_cast<std::uint64_t>(o.expand);
        break;
    }
    case 584: {
        const auto& o = *static_cast<const DecodedLDT5*>(inst);
        if (std::strcmp(name, "size") == 0)
            return static_cast<std::uint64_t>(o.size);
        break;
    }
    case 585: {
        const auto& o = *static_cast<const DecodedLDTM5*>(inst);
        if (std::strcmp(name, "layout") == 0)
            return static_cast<std::uint64_t>(o.layout);
        if (std::strcmp(name, "num") == 0)
            return static_cast<std::uint64_t>(o.num);
        if (std::strcmp(name, "pack") == 0)
            return static_cast<std::uint64_t>(o.pack);
        break;
    }
    case 586: {
        const auto& o = *static_cast<const DecodedTEX7*>(inst);
        if (std::strcmp(name, "b") == 0)
            return static_cast<std::uint64_t>(o.b);
        if (std::strcmp(name, "rm16") == 0)
            return static_cast<std::uint64_t>(o.rm16);
        if (std::strcmp(name, "lodlc") == 0)
            return static_cast<std::uint64_t>(o.lodlc);
        if (std::strcmp(name, "aoffi") == 0)
            return static_cast<std::uint64_t>(o.aoffi);
        if (std::strcmp(name, "dc") == 0)
            return static_cast<std::uint64_t>(o.dc);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "div") == 0)
            return static_cast<std::uint64_t>(o.div);
        if (std::strcmp(name, "nodep") == 0)
            return static_cast<std::uint64_t>(o.nodep);
        if (std::strcmp(name, "scr") == 0)
            return static_cast<std::uint64_t>(o.scr);
        if (std::strcmp(name, "f16rm") == 0)
            return static_cast<std::uint64_t>(o.f16rm);
        if (std::strcmp(name, "ndv") == 0)
            return static_cast<std::uint64_t>(o.ndv);
        break;
    }
    case 587: {
        const auto& o = *static_cast<const DecodedTLD47*>(inst);
        if (std::strcmp(name, "comp") == 0)
            return static_cast<std::uint64_t>(o.comp);
        if (std::strcmp(name, "b") == 0)
            return static_cast<std::uint64_t>(o.b);
        if (std::strcmp(name, "rm16") == 0)
            return static_cast<std::uint64_t>(o.rm16);
        if (std::strcmp(name, "toff") == 0)
            return static_cast<std::uint64_t>(o.toff);
        if (std::strcmp(name, "dc") == 0)
            return static_cast<std::uint64_t>(o.dc);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "nodep") == 0)
            return static_cast<std::uint64_t>(o.nodep);
        if (std::strcmp(name, "scr") == 0)
            return static_cast<std::uint64_t>(o.scr);
        if (std::strcmp(name, "f16rm") == 0)
            return static_cast<std::uint64_t>(o.f16rm);
        break;
    }
    case 588: {
        const auto& o = *static_cast<const DecodedTLD7*>(inst);
        if (std::strcmp(name, "b") == 0)
            return static_cast<std::uint64_t>(o.b);
        if (std::strcmp(name, "rm16") == 0)
            return static_cast<std::uint64_t>(o.rm16);
        if (std::strcmp(name, "lodlc") == 0)
            return static_cast<std::uint64_t>(o.lodlc);
        if (std::strcmp(name, "aoffi") == 0)
            return static_cast<std::uint64_t>(o.aoffi);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "ms") == 0)
            return static_cast<std::uint64_t>(o.ms);
        if (std::strcmp(name, "cl") == 0)
            return static_cast<std::uint64_t>(o.cl);
        if (std::strcmp(name, "nodep") == 0)
            return static_cast<std::uint64_t>(o.nodep);
        if (std::strcmp(name, "scr") == 0)
            return static_cast<std::uint64_t>(o.scr);
        if (std::strcmp(name, "f16rm") == 0)
            return static_cast<std::uint64_t>(o.f16rm);
        break;
    }
    case 589: {
        const auto& o = *static_cast<const DecodedTXD7*>(inst);
        if (std::strcmp(name, "b") == 0)
            return static_cast<std::uint64_t>(o.b);
        if (std::strcmp(name, "rm16") == 0)
            return static_cast<std::uint64_t>(o.rm16);
        if (std::strcmp(name, "lc") == 0)
            return static_cast<std::uint64_t>(o.lc);
        if (std::strcmp(name, "aoffi") == 0)
            return static_cast<std::uint64_t>(o.aoffi);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "nodep") == 0)
            return static_cast<std::uint64_t>(o.nodep);
        if (std::strcmp(name, "f16rm") == 0)
            return static_cast<std::uint64_t>(o.f16rm);
        break;
    }
    case 590: {
        const auto& o = *static_cast<const DecodedUTCMXQMMA14_0*>(inst);
        if (std::strcmp(name, "cluster_sz") == 0)
            return static_cast<std::uint64_t>(o.cluster_sz);
        if (std::strcmp(name, "reuse_a") == 0)
            return static_cast<std::uint64_t>(o.reuse_a);
        if (std::strcmp(name, "keep_a") == 0)
            return static_cast<std::uint64_t>(o.keep_a);
        if (std::strcmp(name, "one") == 0)
            return static_cast<std::uint64_t>(o.one);
        break;
    }
    case 591: {
        const auto& o = *static_cast<const DecodedUTCMXQMMA14_1*>(inst);
        if (std::strcmp(name, "cluster_sz") == 0)
            return static_cast<std::uint64_t>(o.cluster_sz);
        if (std::strcmp(name, "reuse_a") == 0)
            return static_cast<std::uint64_t>(o.reuse_a);
        if (std::strcmp(name, "keep_a") == 0)
            return static_cast<std::uint64_t>(o.keep_a);
        if (std::strcmp(name, "one") == 0)
            return static_cast<std::uint64_t>(o.one);
        break;
    }
    case 592: {
        const auto& o = *static_cast<const DecodedUTCQMMA14_0*>(inst);
        if (std::strcmp(name, "cluster_sz") == 0)
            return static_cast<std::uint64_t>(o.cluster_sz);
        if (std::strcmp(name, "reuse_a") == 0)
            return static_cast<std::uint64_t>(o.reuse_a);
        if (std::strcmp(name, "keep_a") == 0)
            return static_cast<std::uint64_t>(o.keep_a);
        if (std::strcmp(name, "one") == 0)
            return static_cast<std::uint64_t>(o.one);
        break;
    }
    case 593: {
        const auto& o = *static_cast<const DecodedUTCQMMA14_1*>(inst);
        if (std::strcmp(name, "cluster_sz") == 0)
            return static_cast<std::uint64_t>(o.cluster_sz);
        if (std::strcmp(name, "reuse_a") == 0)
            return static_cast<std::uint64_t>(o.reuse_a);
        if (std::strcmp(name, "keep_a") == 0)
            return static_cast<std::uint64_t>(o.keep_a);
        if (std::strcmp(name, "one") == 0)
            return static_cast<std::uint64_t>(o.one);
        break;
    }
    case 594: {
        const auto& o = *static_cast<const DecodedSPMETADATA6*>(inst);
        if (std::strcmp(name, "mode") == 0)
            return static_cast<std::uint64_t>(o.mode);
        if (std::strcmp(name, "elsize") == 0)
            return static_cast<std::uint64_t>(o.elsize);
        if (std::strcmp(name, "idxsize") == 0)
            return static_cast<std::uint64_t>(o.idxsize);
        break;
    }
    case 595: {
        const auto& o = *static_cast<const DecodedHFMA2_MMA4*>(inst);
        if (std::strcmp(name, "ofmt") == 0)
            return static_cast<std::uint64_t>(o.ofmt);
        if (std::strcmp(name, "fmz") == 0)
            return static_cast<std::uint64_t>(o.fmz);
        if (std::strcmp(name, "satrelu") == 0)
            return static_cast<std::uint64_t>(o.satrelu);
        break;
    }
    case 596: {
        const auto& o = *static_cast<const DecodedHFMA2_MMA5_0*>(inst);
        if (std::strcmp(name, "ofmt") == 0)
            return static_cast<std::uint64_t>(o.ofmt);
        if (std::strcmp(name, "fmz") == 0)
            return static_cast<std::uint64_t>(o.fmz);
        if (std::strcmp(name, "satrelu") == 0)
            return static_cast<std::uint64_t>(o.satrelu);
        break;
    }
    case 597: {
        const auto& o = *static_cast<const DecodedHFMA2_MMA5_1*>(inst);
        if (std::strcmp(name, "ofmt") == 0)
            return static_cast<std::uint64_t>(o.ofmt);
        if (std::strcmp(name, "fmz") == 0)
            return static_cast<std::uint64_t>(o.fmz);
        if (std::strcmp(name, "satrelu") == 0)
            return static_cast<std::uint64_t>(o.satrelu);
        break;
    }
    case 598: {
        const auto& o = *static_cast<const DecodedHFMA2_MMA5_2*>(inst);
        if (std::strcmp(name, "ofmt") == 0)
            return static_cast<std::uint64_t>(o.ofmt);
        if (std::strcmp(name, "fmz") == 0)
            return static_cast<std::uint64_t>(o.fmz);
        if (std::strcmp(name, "satrelu") == 0)
            return static_cast<std::uint64_t>(o.satrelu);
        break;
    }
    case 599: {
        const auto& o = *static_cast<const DecodedBMMA5*>(inst);
        if (std::strcmp(name, "size") == 0)
            return static_cast<std::uint64_t>(o.size);
        if (std::strcmp(name, "op") == 0)
            return static_cast<std::uint64_t>(o.op);
        if (std::strcmp(name, "accum") == 0)
            return static_cast<std::uint64_t>(o.accum);
        if (std::strcmp(name, "row_A") == 0)
            return static_cast<std::uint64_t>(o.row_A);
        if (std::strcmp(name, "col_B") == 0)
            return static_cast<std::uint64_t>(o.col_B);
        break;
    }
    case 600: {
        const auto& o = *static_cast<const DecodedHFMA2_MMA6_0*>(inst);
        if (std::strcmp(name, "ofmt") == 0)
            return static_cast<std::uint64_t>(o.ofmt);
        if (std::strcmp(name, "fmz") == 0)
            return static_cast<std::uint64_t>(o.fmz);
        if (std::strcmp(name, "satrelu") == 0)
            return static_cast<std::uint64_t>(o.satrelu);
        break;
    }
    case 601: {
        const auto& o = *static_cast<const DecodedHFMA2_MMA6_1*>(inst);
        if (std::strcmp(name, "ofmt") == 0)
            return static_cast<std::uint64_t>(o.ofmt);
        if (std::strcmp(name, "fmz") == 0)
            return static_cast<std::uint64_t>(o.fmz);
        if (std::strcmp(name, "satrelu") == 0)
            return static_cast<std::uint64_t>(o.satrelu);
        break;
    }
    case 602: {
        const auto& o = *static_cast<const DecodedRED3*>(inst);
        if (std::strcmp(name, "e") == 0)
            return static_cast<std::uint64_t>(o.e);
        if (std::strcmp(name, "op") == 0)
            return static_cast<std::uint64_t>(o.op);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        break;
    }
    case 603: {
        const auto& o = *static_cast<const DecodedWARPGROUP0*>(inst);
        if (std::strcmp(name, "mode") == 0)
            return static_cast<std::uint64_t>(o.mode);
        break;
    }
    case 604: {
        const auto& o = *static_cast<const DecodedWARPGROUP2*>(inst);
        if (std::strcmp(name, "mode") == 0)
            return static_cast<std::uint64_t>(o.mode);
        if (std::strcmp(name, "le") == 0)
            return static_cast<std::uint64_t>(o.le);
        break;
    }
    case 605: {
        const auto& o = *static_cast<const DecodedULDC5_0*>(inst);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        break;
    }
    case 606: {
        const auto& o = *static_cast<const DecodedULDC5_1*>(inst);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        break;
    }
    case 607: {
        const auto& o = *static_cast<const DecodedULDC5_2*>(inst);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        break;
    }
    case 608: {
        const auto& o = *static_cast<const DecodedTEX10*>(inst);
        if (std::strcmp(name, "b") == 0)
            return static_cast<std::uint64_t>(o.b);
        if (std::strcmp(name, "f16rm") == 0)
            return static_cast<std::uint64_t>(o.f16rm);
        if (std::strcmp(name, "lodlc") == 0)
            return static_cast<std::uint64_t>(o.lodlc);
        if (std::strcmp(name, "aoffi") == 0)
            return static_cast<std::uint64_t>(o.aoffi);
        if (std::strcmp(name, "dc") == 0)
            return static_cast<std::uint64_t>(o.dc);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "ndv") == 0)
            return static_cast<std::uint64_t>(o.ndv);
        if (std::strcmp(name, "nodep") == 0)
            return static_cast<std::uint64_t>(o.nodep);
        if (std::strcmp(name, "scr") == 0)
            return static_cast<std::uint64_t>(o.scr);
        break;
    }
    case 609: {
        const auto& o = *static_cast<const DecodedTLD410*>(inst);
        if (std::strcmp(name, "comp") == 0)
            return static_cast<std::uint64_t>(o.comp);
        if (std::strcmp(name, "b") == 0)
            return static_cast<std::uint64_t>(o.b);
        if (std::strcmp(name, "f16rm") == 0)
            return static_cast<std::uint64_t>(o.f16rm);
        if (std::strcmp(name, "toff") == 0)
            return static_cast<std::uint64_t>(o.toff);
        if (std::strcmp(name, "dc") == 0)
            return static_cast<std::uint64_t>(o.dc);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "nodep") == 0)
            return static_cast<std::uint64_t>(o.nodep);
        if (std::strcmp(name, "scr") == 0)
            return static_cast<std::uint64_t>(o.scr);
        break;
    }
    case 610: {
        const auto& o = *static_cast<const DecodedTLD10*>(inst);
        if (std::strcmp(name, "b") == 0)
            return static_cast<std::uint64_t>(o.b);
        if (std::strcmp(name, "f16rm") == 0)
            return static_cast<std::uint64_t>(o.f16rm);
        if (std::strcmp(name, "lodlc") == 0)
            return static_cast<std::uint64_t>(o.lodlc);
        if (std::strcmp(name, "aoffi") == 0)
            return static_cast<std::uint64_t>(o.aoffi);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "ms") == 0)
            return static_cast<std::uint64_t>(o.ms);
        if (std::strcmp(name, "cl") == 0)
            return static_cast<std::uint64_t>(o.cl);
        if (std::strcmp(name, "nodep") == 0)
            return static_cast<std::uint64_t>(o.nodep);
        if (std::strcmp(name, "scr") == 0)
            return static_cast<std::uint64_t>(o.scr);
        break;
    }
    case 611: {
        const auto& o = *static_cast<const DecodedTMML8_0*>(inst);
        if (std::strcmp(name, "lod") == 0)
            return static_cast<std::uint64_t>(o.lod);
        if (std::strcmp(name, "ndv") == 0)
            return static_cast<std::uint64_t>(o.ndv);
        if (std::strcmp(name, "nodep") == 0)
            return static_cast<std::uint64_t>(o.nodep);
        if (std::strcmp(name, "b") == 0)
            return static_cast<std::uint64_t>(o.b);
        break;
    }
    case 612: {
        const auto& o = *static_cast<const DecodedTMML8_1*>(inst);
        if (std::strcmp(name, "lod") == 0)
            return static_cast<std::uint64_t>(o.lod);
        if (std::strcmp(name, "ndv") == 0)
            return static_cast<std::uint64_t>(o.ndv);
        if (std::strcmp(name, "nodep") == 0)
            return static_cast<std::uint64_t>(o.nodep);
        break;
    }
    case 613: {
        const auto& o = *static_cast<const DecodedTMML9*>(inst);
        if (std::strcmp(name, "b") == 0)
            return static_cast<std::uint64_t>(o.b);
        if (std::strcmp(name, "lod") == 0)
            return static_cast<std::uint64_t>(o.lod);
        if (std::strcmp(name, "ndv") == 0)
            return static_cast<std::uint64_t>(o.ndv);
        if (std::strcmp(name, "nodep") == 0)
            return static_cast<std::uint64_t>(o.nodep);
        break;
    }
    case 614: {
        const auto& o = *static_cast<const DecodedTXD10*>(inst);
        if (std::strcmp(name, "b") == 0)
            return static_cast<std::uint64_t>(o.b);
        if (std::strcmp(name, "f16rm") == 0)
            return static_cast<std::uint64_t>(o.f16rm);
        if (std::strcmp(name, "lc") == 0)
            return static_cast<std::uint64_t>(o.lc);
        if (std::strcmp(name, "aoffi") == 0)
            return static_cast<std::uint64_t>(o.aoffi);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "nodep") == 0)
            return static_cast<std::uint64_t>(o.nodep);
        break;
    }
    case 615: {
        const auto& o = *static_cast<const DecodedTXQ7_0*>(inst);
        if (std::strcmp(name, "nodep") == 0)
            return static_cast<std::uint64_t>(o.nodep);
        if (std::strcmp(name, "b") == 0)
            return static_cast<std::uint64_t>(o.b);
        break;
    }
    case 616: {
        const auto& o = *static_cast<const DecodedTXQ7_1*>(inst);
        if (std::strcmp(name, "nodep") == 0)
            return static_cast<std::uint64_t>(o.nodep);
        break;
    }
    case 617: {
        const auto& o = *static_cast<const DecodedTXQ8*>(inst);
        if (std::strcmp(name, "b") == 0)
            return static_cast<std::uint64_t>(o.b);
        if (std::strcmp(name, "nodep") == 0)
            return static_cast<std::uint64_t>(o.nodep);
        break;
    }
    case 618: {
        const auto& o = *static_cast<const DecodedFOOTPRINT8_0*>(inst);
        if (std::strcmp(name, "mode") == 0)
            return static_cast<std::uint64_t>(o.mode);
        if (std::strcmp(name, "lodctrl") == 0)
            return static_cast<std::uint64_t>(o.lodctrl);
        if (std::strcmp(name, "lodlc") == 0)
            return static_cast<std::uint64_t>(o.lodlc);
        if (std::strcmp(name, "ndv") == 0)
            return static_cast<std::uint64_t>(o.ndv);
        if (std::strcmp(name, "nodep") == 0)
            return static_cast<std::uint64_t>(o.nodep);
        if (std::strcmp(name, "b") == 0)
            return static_cast<std::uint64_t>(o.b);
        if (std::strcmp(name, "scr") == 0)
            return static_cast<std::uint64_t>(o.scr);
        break;
    }
    case 619: {
        const auto& o = *static_cast<const DecodedFOOTPRINT8_1*>(inst);
        if (std::strcmp(name, "scr") == 0)
            return static_cast<std::uint64_t>(o.scr);
        if (std::strcmp(name, "mode") == 0)
            return static_cast<std::uint64_t>(o.mode);
        if (std::strcmp(name, "lodctrl") == 0)
            return static_cast<std::uint64_t>(o.lodctrl);
        if (std::strcmp(name, "lodlc") == 0)
            return static_cast<std::uint64_t>(o.lodlc);
        if (std::strcmp(name, "ndv") == 0)
            return static_cast<std::uint64_t>(o.ndv);
        if (std::strcmp(name, "nodep") == 0)
            return static_cast<std::uint64_t>(o.nodep);
        break;
    }
    case 620: {
        const auto& o = *static_cast<const DecodedFOOTPRINT9*>(inst);
        if (std::strcmp(name, "b") == 0)
            return static_cast<std::uint64_t>(o.b);
        if (std::strcmp(name, "mode") == 0)
            return static_cast<std::uint64_t>(o.mode);
        if (std::strcmp(name, "lodctrl") == 0)
            return static_cast<std::uint64_t>(o.lodctrl);
        if (std::strcmp(name, "lodlc") == 0)
            return static_cast<std::uint64_t>(o.lodlc);
        if (std::strcmp(name, "ndv") == 0)
            return static_cast<std::uint64_t>(o.ndv);
        if (std::strcmp(name, "nodep") == 0)
            return static_cast<std::uint64_t>(o.nodep);
        if (std::strcmp(name, "scr") == 0)
            return static_cast<std::uint64_t>(o.scr);
        break;
    }
    case 621: {
        const auto& o = *static_cast<const DecodedCCTLT2*>(inst);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        break;
    }
    case 622: {
        const auto& o = *static_cast<const DecodedHGMMA7_0*>(inst);
        if (std::strcmp(name, "size") == 0)
            return static_cast<std::uint64_t>(o.size);
        if (std::strcmp(name, "dstfmt") == 0)
            return static_cast<std::uint64_t>(o.dstfmt);
        if (std::strcmp(name, "srcfmt") == 0)
            return static_cast<std::uint64_t>(o.srcfmt);
        if (std::strcmp(name, "negB") == 0)
            return static_cast<std::uint64_t>(o.negB);
        if (std::strcmp(name, "tnspB") == 0)
            return static_cast<std::uint64_t>(o.tnspB);
        break;
    }
    case 623: {
        const auto& o = *static_cast<const DecodedHGMMA7_1*>(inst);
        if (std::strcmp(name, "size") == 0)
            return static_cast<std::uint64_t>(o.size);
        if (std::strcmp(name, "dstfmt") == 0)
            return static_cast<std::uint64_t>(o.dstfmt);
        if (std::strcmp(name, "srcfmt") == 0)
            return static_cast<std::uint64_t>(o.srcfmt);
        if (std::strcmp(name, "negA") == 0)
            return static_cast<std::uint64_t>(o.negA);
        if (std::strcmp(name, "tnspA") == 0)
            return static_cast<std::uint64_t>(o.tnspA);
        break;
    }
    case 624: {
        const auto& o = *static_cast<const DecodedHGMMA9_0*>(inst);
        if (std::strcmp(name, "sp") == 0)
            return static_cast<std::uint64_t>(o.sp);
        if (std::strcmp(name, "spformat") == 0)
            return static_cast<std::uint64_t>(o.spformat);
        if (std::strcmp(name, "size") == 0)
            return static_cast<std::uint64_t>(o.size);
        if (std::strcmp(name, "dstfmt") == 0)
            return static_cast<std::uint64_t>(o.dstfmt);
        if (std::strcmp(name, "srcfmt") == 0)
            return static_cast<std::uint64_t>(o.srcfmt);
        if (std::strcmp(name, "negB") == 0)
            return static_cast<std::uint64_t>(o.negB);
        if (std::strcmp(name, "tnspB") == 0)
            return static_cast<std::uint64_t>(o.tnspB);
        break;
    }
    case 625: {
        const auto& o = *static_cast<const DecodedHGMMA9_1*>(inst);
        if (std::strcmp(name, "sp") == 0)
            return static_cast<std::uint64_t>(o.sp);
        if (std::strcmp(name, "spformat") == 0)
            return static_cast<std::uint64_t>(o.spformat);
        if (std::strcmp(name, "size") == 0)
            return static_cast<std::uint64_t>(o.size);
        if (std::strcmp(name, "dstfmt") == 0)
            return static_cast<std::uint64_t>(o.dstfmt);
        if (std::strcmp(name, "srcfmt") == 0)
            return static_cast<std::uint64_t>(o.srcfmt);
        if (std::strcmp(name, "negA") == 0)
            return static_cast<std::uint64_t>(o.negA);
        if (std::strcmp(name, "tnspA") == 0)
            return static_cast<std::uint64_t>(o.tnspA);
        break;
    }
    case 626: {
        const auto& o = *static_cast<const DecodedIGMMA7_0*>(inst);
        if (std::strcmp(name, "size") == 0)
            return static_cast<std::uint64_t>(o.size);
        if (std::strcmp(name, "srcfmtA") == 0)
            return static_cast<std::uint64_t>(o.srcfmtA);
        if (std::strcmp(name, "srcfmtB") == 0)
            return static_cast<std::uint64_t>(o.srcfmtB);
        if (std::strcmp(name, "sat") == 0)
            return static_cast<std::uint64_t>(o.sat);
        break;
    }
    case 627: {
        const auto& o = *static_cast<const DecodedIGMMA7_1*>(inst);
        if (std::strcmp(name, "size") == 0)
            return static_cast<std::uint64_t>(o.size);
        if (std::strcmp(name, "srcfmtA") == 0)
            return static_cast<std::uint64_t>(o.srcfmtA);
        if (std::strcmp(name, "srcfmtB") == 0)
            return static_cast<std::uint64_t>(o.srcfmtB);
        if (std::strcmp(name, "sat") == 0)
            return static_cast<std::uint64_t>(o.sat);
        break;
    }
    case 628: {
        const auto& o = *static_cast<const DecodedIGMMA9_0*>(inst);
        if (std::strcmp(name, "sp") == 0)
            return static_cast<std::uint64_t>(o.sp);
        if (std::strcmp(name, "spformat") == 0)
            return static_cast<std::uint64_t>(o.spformat);
        if (std::strcmp(name, "size") == 0)
            return static_cast<std::uint64_t>(o.size);
        if (std::strcmp(name, "srcfmtA") == 0)
            return static_cast<std::uint64_t>(o.srcfmtA);
        if (std::strcmp(name, "srcfmtB") == 0)
            return static_cast<std::uint64_t>(o.srcfmtB);
        if (std::strcmp(name, "sat") == 0)
            return static_cast<std::uint64_t>(o.sat);
        break;
    }
    case 629: {
        const auto& o = *static_cast<const DecodedIGMMA9_1*>(inst);
        if (std::strcmp(name, "sp") == 0)
            return static_cast<std::uint64_t>(o.sp);
        if (std::strcmp(name, "spformat") == 0)
            return static_cast<std::uint64_t>(o.spformat);
        if (std::strcmp(name, "size") == 0)
            return static_cast<std::uint64_t>(o.size);
        if (std::strcmp(name, "srcfmtA") == 0)
            return static_cast<std::uint64_t>(o.srcfmtA);
        if (std::strcmp(name, "srcfmtB") == 0)
            return static_cast<std::uint64_t>(o.srcfmtB);
        if (std::strcmp(name, "sat") == 0)
            return static_cast<std::uint64_t>(o.sat);
        break;
    }
    case 630: {
        const auto& o = *static_cast<const DecodedBGMMA7_0*>(inst);
        if (std::strcmp(name, "size") == 0)
            return static_cast<std::uint64_t>(o.size);
        if (std::strcmp(name, "op") == 0)
            return static_cast<std::uint64_t>(o.op);
        if (std::strcmp(name, "accum") == 0)
            return static_cast<std::uint64_t>(o.accum);
        break;
    }
    case 631: {
        const auto& o = *static_cast<const DecodedBGMMA7_1*>(inst);
        if (std::strcmp(name, "size") == 0)
            return static_cast<std::uint64_t>(o.size);
        if (std::strcmp(name, "op") == 0)
            return static_cast<std::uint64_t>(o.op);
        if (std::strcmp(name, "accum") == 0)
            return static_cast<std::uint64_t>(o.accum);
        break;
    }
    case 632: {
        const auto& o = *static_cast<const DecodedQGMMA7_0*>(inst);
        if (std::strcmp(name, "size") == 0)
            return static_cast<std::uint64_t>(o.size);
        if (std::strcmp(name, "dstfmt") == 0)
            return static_cast<std::uint64_t>(o.dstfmt);
        if (std::strcmp(name, "srcfmtA") == 0)
            return static_cast<std::uint64_t>(o.srcfmtA);
        if (std::strcmp(name, "srcfmtB") == 0)
            return static_cast<std::uint64_t>(o.srcfmtB);
        if (std::strcmp(name, "negB") == 0)
            return static_cast<std::uint64_t>(o.negB);
        break;
    }
    case 633: {
        const auto& o = *static_cast<const DecodedQGMMA7_1*>(inst);
        if (std::strcmp(name, "size") == 0)
            return static_cast<std::uint64_t>(o.size);
        if (std::strcmp(name, "dstfmt") == 0)
            return static_cast<std::uint64_t>(o.dstfmt);
        if (std::strcmp(name, "srcfmtA") == 0)
            return static_cast<std::uint64_t>(o.srcfmtA);
        if (std::strcmp(name, "srcfmtB") == 0)
            return static_cast<std::uint64_t>(o.srcfmtB);
        if (std::strcmp(name, "negA") == 0)
            return static_cast<std::uint64_t>(o.negA);
        break;
    }
    case 634: {
        const auto& o = *static_cast<const DecodedQGMMA9_0*>(inst);
        if (std::strcmp(name, "sp") == 0)
            return static_cast<std::uint64_t>(o.sp);
        if (std::strcmp(name, "spformat") == 0)
            return static_cast<std::uint64_t>(o.spformat);
        if (std::strcmp(name, "size") == 0)
            return static_cast<std::uint64_t>(o.size);
        if (std::strcmp(name, "dstfmt") == 0)
            return static_cast<std::uint64_t>(o.dstfmt);
        if (std::strcmp(name, "srcfmtA") == 0)
            return static_cast<std::uint64_t>(o.srcfmtA);
        if (std::strcmp(name, "srcfmtB") == 0)
            return static_cast<std::uint64_t>(o.srcfmtB);
        if (std::strcmp(name, "negB") == 0)
            return static_cast<std::uint64_t>(o.negB);
        break;
    }
    case 635: {
        const auto& o = *static_cast<const DecodedQGMMA9_1*>(inst);
        if (std::strcmp(name, "sp") == 0)
            return static_cast<std::uint64_t>(o.sp);
        if (std::strcmp(name, "spformat") == 0)
            return static_cast<std::uint64_t>(o.spformat);
        if (std::strcmp(name, "size") == 0)
            return static_cast<std::uint64_t>(o.size);
        if (std::strcmp(name, "dstfmt") == 0)
            return static_cast<std::uint64_t>(o.dstfmt);
        if (std::strcmp(name, "srcfmtA") == 0)
            return static_cast<std::uint64_t>(o.srcfmtA);
        if (std::strcmp(name, "srcfmtB") == 0)
            return static_cast<std::uint64_t>(o.srcfmtB);
        if (std::strcmp(name, "negA") == 0)
            return static_cast<std::uint64_t>(o.negA);
        break;
    }
    case 636: {
        const auto& o = *static_cast<const DecodedULDC4*>(inst);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        break;
    }
    case 637: {
        const auto& o = *static_cast<const DecodedRED4*>(inst);
        if (std::strcmp(name, "e") == 0)
            return static_cast<std::uint64_t>(o.e);
        if (std::strcmp(name, "op") == 0)
            return static_cast<std::uint64_t>(o.op);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        if (std::strcmp(name, "input_reg_sz_32_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_32_dist);
        if (std::strcmp(name, "input_reg_sz_64_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_64_dist);
        break;
    }
    case 638: {
        const auto& o = *static_cast<const DecodedRED5*>(inst);
        if (std::strcmp(name, "e") == 0)
            return static_cast<std::uint64_t>(o.e);
        if (std::strcmp(name, "op") == 0)
            return static_cast<std::uint64_t>(o.op);
        if (std::strcmp(name, "cop") == 0)
            return static_cast<std::uint64_t>(o.cop);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        if (std::strcmp(name, "sem") == 0)
            return static_cast<std::uint64_t>(o.sem);
        if (std::strcmp(name, "sco") == 0)
            return static_cast<std::uint64_t>(o.sco);
        if (std::strcmp(name, "private") == 0)
            return static_cast<std::uint64_t>(o.private_);
        if (std::strcmp(name, "input_reg_sz_64_dist") == 0)
            return static_cast<std::uint64_t>(o.input_reg_sz_64_dist);
        break;
    }
    case 639: {
        const auto& o = *static_cast<const DecodedHGMMA6*>(inst);
        if (std::strcmp(name, "size") == 0)
            return static_cast<std::uint64_t>(o.size);
        if (std::strcmp(name, "dstfmt") == 0)
            return static_cast<std::uint64_t>(o.dstfmt);
        if (std::strcmp(name, "srcfmt") == 0)
            return static_cast<std::uint64_t>(o.srcfmt);
        if (std::strcmp(name, "negA") == 0)
            return static_cast<std::uint64_t>(o.negA);
        if (std::strcmp(name, "negB") == 0)
            return static_cast<std::uint64_t>(o.negB);
        if (std::strcmp(name, "tnspA") == 0)
            return static_cast<std::uint64_t>(o.tnspA);
        if (std::strcmp(name, "tnspB") == 0)
            return static_cast<std::uint64_t>(o.tnspB);
        break;
    }
    case 640: {
        const auto& o = *static_cast<const DecodedHGMMA8*>(inst);
        if (std::strcmp(name, "sp") == 0)
            return static_cast<std::uint64_t>(o.sp);
        if (std::strcmp(name, "spformat") == 0)
            return static_cast<std::uint64_t>(o.spformat);
        if (std::strcmp(name, "size") == 0)
            return static_cast<std::uint64_t>(o.size);
        if (std::strcmp(name, "dstfmt") == 0)
            return static_cast<std::uint64_t>(o.dstfmt);
        if (std::strcmp(name, "srcfmt") == 0)
            return static_cast<std::uint64_t>(o.srcfmt);
        if (std::strcmp(name, "negA") == 0)
            return static_cast<std::uint64_t>(o.negA);
        if (std::strcmp(name, "negB") == 0)
            return static_cast<std::uint64_t>(o.negB);
        if (std::strcmp(name, "tnspA") == 0)
            return static_cast<std::uint64_t>(o.tnspA);
        if (std::strcmp(name, "tnspB") == 0)
            return static_cast<std::uint64_t>(o.tnspB);
        break;
    }
    case 641: {
        const auto& o = *static_cast<const DecodedIGMMA6*>(inst);
        if (std::strcmp(name, "size") == 0)
            return static_cast<std::uint64_t>(o.size);
        if (std::strcmp(name, "srcfmtA") == 0)
            return static_cast<std::uint64_t>(o.srcfmtA);
        if (std::strcmp(name, "srcfmtB") == 0)
            return static_cast<std::uint64_t>(o.srcfmtB);
        if (std::strcmp(name, "sat") == 0)
            return static_cast<std::uint64_t>(o.sat);
        break;
    }
    case 642: {
        const auto& o = *static_cast<const DecodedIGMMA8*>(inst);
        if (std::strcmp(name, "sp") == 0)
            return static_cast<std::uint64_t>(o.sp);
        if (std::strcmp(name, "spformat") == 0)
            return static_cast<std::uint64_t>(o.spformat);
        if (std::strcmp(name, "size") == 0)
            return static_cast<std::uint64_t>(o.size);
        if (std::strcmp(name, "srcfmtA") == 0)
            return static_cast<std::uint64_t>(o.srcfmtA);
        if (std::strcmp(name, "srcfmtB") == 0)
            return static_cast<std::uint64_t>(o.srcfmtB);
        if (std::strcmp(name, "sat") == 0)
            return static_cast<std::uint64_t>(o.sat);
        break;
    }
    case 643: {
        const auto& o = *static_cast<const DecodedBGMMA6*>(inst);
        if (std::strcmp(name, "size") == 0)
            return static_cast<std::uint64_t>(o.size);
        if (std::strcmp(name, "op") == 0)
            return static_cast<std::uint64_t>(o.op);
        if (std::strcmp(name, "accum") == 0)
            return static_cast<std::uint64_t>(o.accum);
        break;
    }
    case 644: {
        const auto& o = *static_cast<const DecodedQGMMA6*>(inst);
        if (std::strcmp(name, "size") == 0)
            return static_cast<std::uint64_t>(o.size);
        if (std::strcmp(name, "dstfmt") == 0)
            return static_cast<std::uint64_t>(o.dstfmt);
        if (std::strcmp(name, "srcfmtA") == 0)
            return static_cast<std::uint64_t>(o.srcfmtA);
        if (std::strcmp(name, "srcfmtB") == 0)
            return static_cast<std::uint64_t>(o.srcfmtB);
        if (std::strcmp(name, "negA") == 0)
            return static_cast<std::uint64_t>(o.negA);
        if (std::strcmp(name, "negB") == 0)
            return static_cast<std::uint64_t>(o.negB);
        break;
    }
    case 645: {
        const auto& o = *static_cast<const DecodedQGMMA8*>(inst);
        if (std::strcmp(name, "sp") == 0)
            return static_cast<std::uint64_t>(o.sp);
        if (std::strcmp(name, "spformat") == 0)
            return static_cast<std::uint64_t>(o.spformat);
        if (std::strcmp(name, "size") == 0)
            return static_cast<std::uint64_t>(o.size);
        if (std::strcmp(name, "dstfmt") == 0)
            return static_cast<std::uint64_t>(o.dstfmt);
        if (std::strcmp(name, "srcfmtA") == 0)
            return static_cast<std::uint64_t>(o.srcfmtA);
        if (std::strcmp(name, "srcfmtB") == 0)
            return static_cast<std::uint64_t>(o.srcfmtB);
        if (std::strcmp(name, "negA") == 0)
            return static_cast<std::uint64_t>(o.negA);
        if (std::strcmp(name, "negB") == 0)
            return static_cast<std::uint64_t>(o.negB);
        break;
    }
    case 646: {
        const auto& o = *static_cast<const DecodedULDC6*>(inst);
        if (std::strcmp(name, "sz") == 0)
            return static_cast<std::uint64_t>(o.sz);
        break;
    }
    case 647: {
        const auto& o = *static_cast<const DecodedWARPGROUPSET1*>(inst);
        if (std::strcmp(name, "mode") == 0)
            return static_cast<std::uint64_t>(o.mode);
        break;
    }
    case 648: {
        const auto& o = *static_cast<const DecodedWARPGROUPSET2*>(inst);
        if (std::strcmp(name, "mode") == 0)
            return static_cast<std::uint64_t>(o.mode);
        break;
    }
    }
    return std::nullopt;
}

}  // namespace semu::shape
