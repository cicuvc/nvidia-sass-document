"""Read-only pointer arrays for the CPU Triton driver.

Only addresses returned by data_ptr() on live CPU tensors are eligible.
All access to a pointee goes through its PyTorch storage, including views.
No integer supplied by a test is ever dereferenced by the host.
"""

import struct
import weakref

from semu.tools.pytest_capture import Snapshot


class PointerTables:
    def __init__(self):
        self.observed = weakref.WeakValueDictionary()
        self.targets = weakref.WeakKeyDictionary()

    def observe(self, func, args, result):
        import torch

        if func is torch.Tensor.data_ptr and result and args[0].device.type == "cpu":
            self.observed[result] = args[0].untyped_storage()
            return
        if (func is not torch.tensor or not args or not isinstance(args[0], (tuple, list))
                or result.device.type != "cpu" or result.ndim != 1 or result.dtype != torch.int64):
            return

        # Associate the table with its backing storage so sliced table
        # parameters and repeated launches see the same pointees. Hold them
        # alive until the table dies, including temporary source views.
        targets = []
        for address in args[0]:
            if type(address) is not int:
                return
            if not address:
                targets.append(None)
                continue
            storage = self.observed.get(address)
            if storage is None:
                return
            delta = address - storage.data_ptr()
            if not 0 <= delta < storage.nbytes():
                return
            view = torch.empty(0, dtype=torch.uint8)
            view.set_(storage, delta, (storage.nbytes() - delta,), (1,))
            targets.append(view)
        if any(t is not None for t in targets):
            self.targets[result.untyped_storage()] = targets


class HostSnapshot(Snapshot):
    def __init__(self, tables=None):
        super().__init__(host_only=True)
        self.tables = tables
        self.read_only = {}

    def pointer(self, arg, declaration, *, alignment=256):
        ptr = super().pointer(arg, declaration, alignment=alignment)
        if self.tables is None or not ptr.offset:
            return ptr
        if not hasattr(arg, "untyped_storage"):
            arg = arg.base
        storage = arg.untyped_storage()
        refs = self.tables.targets.get(storage)
        if not refs:
            return ptr
        base, _ = self.buffers[arg.device, storage.data_ptr()]
        if base in self.read_only:
            return ptr
        if storage.nbytes() != len(refs) * 8:
            raise ValueError("pointer table was resized")
        self.read_only[base] = storage.nbytes()
        for index, target in enumerate(refs):
            pos = base + 8 * index
            address, = struct.unpack_from("<Q", self.arena.before, pos)
            if (target is not None and target.untyped_storage().nbytes() !=
                    target.storage_offset() + target.numel()):
                raise ValueError("pointer table pointee was resized")
            if address != (target.data_ptr() if target is not None else 0):
                raise ValueError("pointer table or pointee changed after registration")
            mapped = self.pointer(target, "indirect argument")
            for image in (self.arena.before, self.arena.expected):
                struct.pack_into("<Q", image, pos, mapped.offset)
        return ptr

    def restore(self, data):
        import numpy as np

        # Validate before modifying any user storage. Returning simulator
        # offsets in a host pointer table would corrupt its next use.
        for offset, size in self.read_only.items():
            if data[offset:offset + size] != self.arena.before[offset:offset + size]:
                raise ValueError("offline pointer tables are read-only")
        for offset, view in self.buffers.values():
            if offset not in self.read_only:
                view.numpy()[:] = np.frombuffer(data, dtype=np.uint8, count=view.numel(), offset=offset)
