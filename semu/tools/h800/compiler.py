"""Offline Hopper compilation. The diagnostic only carries finished cubins."""
import ctypes as ct
import subprocess


def compile_cuda(library, text):
    """Use NVRTC's embedded device headers. No toolkit or compiler on the worker."""
    api = ct.CDLL(library)
    prog = ct.c_void_p()

    def check(status):
        if status:
            raise RuntimeError(f"NVRTC error {status}")

    def get(kind):
        length = ct.c_size_t()
        check(getattr(api, f"nvrtcGet{kind}Size")(prog, ct.byref(length)))
        data = ct.create_string_buffer(length.value)
        check(getattr(api, f"nvrtcGet{kind}")(prog, data))
        return data.raw

    check(api.nvrtcCreateProgram(ct.byref(prog), text.encode(), b"semu.cu", 0, None, None))
    try:
        flags = (ct.c_char_p * 2)(b"--gpu-architecture=sm_90a", b"--std=c++17")
        if api.nvrtcCompileProgram(prog, len(flags), flags):
            raise RuntimeError(get("ProgramLog").decode(errors="replace"))
        return get("CUBIN")
    finally:
        check(api.nvrtcDestroyProgram(ct.byref(prog)))


def assemble_ptx(path, source, ptxas):
    path.write_text(source)
    blob = path.with_suffix(".cubin")
    subprocess.run([ptxas, "-arch=sm_90a", path, "-o", blob], check=True)
    return blob.read_bytes()
