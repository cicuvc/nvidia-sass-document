// Alternate UCGABAR spellings are present in the decoder variant pool.
SEMU_OP(UCGABAR_ARV, do_cgabar(ws, mask, inst, pc, fault))
SEMU_OP(UCGABAR_WAIT, do_cgabar(ws, mask, inst, pc, fault))
SEMU_OP(UCGABAR_GET, do_cgabar(ws, mask, inst, pc, fault))
SEMU_OP(UCGABAR_SET, do_cgabar(ws, mask, inst, pc, fault))
SEMU_OP(UCGABARARV, do_cgabar(ws, mask, inst, pc, fault))
SEMU_OP(UCGABARWAIT, do_cgabar(ws, mask, inst, pc, fault))
SEMU_OP(UCGABARGET, do_cgabar(ws, mask, inst, pc, fault))
SEMU_OP(UCGABARSET, do_cgabar(ws, mask, inst, pc, fault))
