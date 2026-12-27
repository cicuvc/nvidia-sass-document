"""Standalone CUDA Driver API adapter shared by the B200 and SM90 collectors."""
import ctypes as ct
import hashlib
import struct


class CudaError(RuntimeError):
    def __init__(self, op, code, message):
        self.op = op
        self.code = code
        super().__init__(f"{op}: CUDA {code} ({message})")


def relocate(data, offsets, base):
    buf = bytearray(data)
    for pos in offsets:
        offset, = struct.unpack_from("<Q", buf, pos)
        if offset:
            struct.pack_into("<Q", buf, pos, base + offset)
    return bytes(buf)


class Driver:
    def __init__(self, ordinal):
        self.api = ct.CDLL("libcuda.so.1")
        self.call("cuInit", 0)
        self.device = ct.c_int()
        self.call("cuDeviceGet", ct.byref(self.device), ordinal)
        name = ct.create_string_buffer(256)
        self.call("cuDeviceGetName", name, len(name), self.device)
        version = ct.c_int()
        self.call("cuDriverGetVersion", ct.byref(version))
        uuid = ct.create_string_buffer(16)
        self.call("cuDeviceGetUuid_v2", uuid, self.device)
        self.info = dict(name=name.value.decode(), device=ordinal, driver=version.value,
                         uuid_hash=hashlib.sha256(uuid.raw).hexdigest()[:16], cc=[self.attr(75), self.attr(76)],
                         sm_count=self.attr(16), ecc=self.attr(32), optin_shared=self.attr(97))

    def call(self, op, *args):
        status = getattr(self.api, op)(*args)
        if status:
            error = ct.c_char_p()
            self.api.cuGetErrorString(status, ct.byref(error))
            message = (error.value or b"unknown").decode(errors="replace")
            raise CudaError(op, status, message)

    def attr(self, key):
        value = ct.c_int()
        self.call("cuDeviceGetAttribute", ct.byref(value), key, self.device)
        return value.value

    def start(self):
        context = ct.c_void_p()
        self.call("cuDevicePrimaryCtxRetain", ct.byref(context), self.device)
        self.call("cuCtxSetCurrent", context)

    def close(self):
        self.call("cuDevicePrimaryCtxRelease_v2", self.device)

    def run(self, case, code, before, repeats, *, validate_map=None):
        # Errors propagate out of the worker. Do not let cleanup overwrite the
        # original CUDA error in a poisoned context. The OS reaps that process.
        desc = case["launch"]
        module, fn = ct.c_void_p(), ct.c_void_p()
        self.call("cuModuleLoadData", ct.byref(module), code)
        self.call("cuModuleGetFunction", ct.byref(fn), module, desc["kernel"].encode())
        shared = case["shared"]
        if shared > 48 * 1024:
            self.call("cuFuncSetAttribute", fn, 8, shared)
        if any(d > 1 for d in desc["cluster"]):
            # All paired kernels declare __cluster_dims__ in CUDA source.
            # Reject a module missing the static constraint before launch.
            for i, want in enumerate(desc["cluster"]):
                dim = ct.c_int()
                self.call("cuFuncGetAttribute", ct.byref(dim), 11 + i, fn)
                if dim.value != want:
                    raise ValueError(f"cluster axis {i} is {dim.value}, expected {want}")

        base = ct.c_uint64()
        size = ct.c_size_t(len(before))
        self.call("cuMemAlloc_v2", ct.byref(base), size)
        raw = relocate(bytes.fromhex(desc["params"]), case["ptrs"], base.value)
        params = ct.create_string_buffer(raw, len(raw))
        length = ct.c_size_t(len(raw))
        # CU_LAUNCH_PARAM_BUFFER_POINTER, CU_LAUNCH_PARAM_BUFFER_SIZE, END.
        # The packed buffer retains the padding and hidden arguments in PTX.
        extra = (ct.c_void_p * 5)(1, ct.addressof(params), 2, ct.addressof(length), 0)
        tensor_map = case["meta"].get("tensor_map")
        image = relocate(before, [tensor_map], base.value) if tensor_map else before
        if tensor_map and validate_map is not None:
            validate_map(self, case, image[tensor_map:tensor_map + 128])
        output = ct.create_string_buffer(len(image))
        results = []
        for _ in range(repeats):
            self.call("cuMemcpyHtoD_v2", base, image, size)
            self.call("cuLaunchKernel", fn, *desc["grid"], *desc["block"],
                      shared, None, None, extra)
            self.call("cuCtxSynchronize")
            self.call("cuMemcpyDtoH_v2", output, base, size)
            data = output.raw
            if tensor_map:
                p = tensor_map
                if data[p:p+8] != image[p:p+8]:
                    raise ValueError("tensor map base was overwritten")
                data = data[:p] + before[p:p+8] + data[p+8:]
            results.append(data)
        self.call("cuMemFree_v2", base)
        self.call("cuModuleUnload", module)
        return b"".join(results)
