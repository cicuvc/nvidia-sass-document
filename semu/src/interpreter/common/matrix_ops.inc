// Warp matrix collectives
SEMU_OP(MOVM, do_matrix(ws, mask, inst, pc, fault))
SEMU_OP(LDSM, do_matrix(ws, mask, inst, pc, fault))
SEMU_OP(STSM, do_matrix(ws, mask, inst, pc, fault))
SEMU_OP(IMMA, do_matrix(ws, mask, inst, pc, fault))
SEMU_OP(DMMA, do_matrix(ws, mask, inst, pc, fault))
SEMU_OP(BMMA, do_matrix(ws, mask, inst, pc, fault))
SEMU_OP(MXQMMA, do_matrix(ws, mask, inst, pc, fault))

// Hopper warpgroup collectives
SEMU_OP(WARPGROUP, do_matrix(ws, mask, inst, pc, fault))
SEMU_OP(WARPGROUPSET, do_matrix(ws, mask, inst, pc, fault))
SEMU_OP(HGMMA, do_matrix(ws, mask, inst, pc, fault))
SEMU_OP(IGMMA, do_matrix(ws, mask, inst, pc, fault))
SEMU_OP(BGMMA, do_matrix(ws, mask, inst, pc, fault))
SEMU_OP(QGMMA, do_matrix(ws, mask, inst, pc, fault))

// Blackwell tensor memory, allocation, and completion
SEMU_OP(LDTM, do_matrix(ws, mask, inst, pc, fault))
SEMU_OP(STTM, do_matrix(ws, mask, inst, pc, fault))
SEMU_OP(UTCLDSWS, do_matrix(ws, mask, inst, pc, fault))
SEMU_OP(UTCSTSWS, do_matrix(ws, mask, inst, pc, fault))
SEMU_OP(UTCATOMSWS, do_matrix(ws, mask, inst, pc, fault))
SEMU_OP(UTCBAR, do_matrix(ws, mask, inst, pc, fault))
SEMU_OP(UTCCP, do_matrix(ws, mask, inst, pc, fault))
SEMU_OP(UTCSHIFT, do_matrix(ws, mask, inst, pc, fault))

// Blackwell tcgen05 matrix arithmetic
SEMU_OP(UTCHMMA, do_matrix(ws, mask, inst, pc, fault))
SEMU_OP(UTCIMMA, do_matrix(ws, mask, inst, pc, fault))
SEMU_OP(UTCQMMA, do_matrix(ws, mask, inst, pc, fault))
SEMU_OP(UTCMXQMMA, do_matrix(ws, mask, inst, pc, fault))
SEMU_OP(UTCOMMA, do_matrix(ws, mask, inst, pc, fault))
