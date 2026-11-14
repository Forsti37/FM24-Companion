"""Read-only access to another process's memory.

`Win32Process` attaches to the running game (Windows only, read-only handle).
`BufferSource` serves synthetic memory for tests and offline replays.
"""
from __future__ import annotations

import ctypes
import struct
import sys
from typing import Iterator, Optional


class MemorySource:
    def regions(self) -> Iterator[tuple[int, int]]:
        raise NotImplementedError

    def read(self, addr: int, size: int) -> Optional[bytes]:
        raise NotImplementedError

    def module_range(self) -> tuple[int, int]:
        """(base, size) of the game's main executable image (vtables live there)."""
        raise NotImplementedError

    # helpers -------------------------------------------------------------------------------
    def u64(self, addr: int) -> Optional[int]:
        b = self.read(addr, 8)
        return struct.unpack("<Q", b)[0] if b and len(b) == 8 else None

    def u32(self, addr: int) -> Optional[int]:
        b = self.read(addr, 4)
        return struct.unpack("<I", b)[0] if b and len(b) == 4 else None

    def in_module(self, value: int) -> bool:
        base, size = self.module_range()
        return base <= value < base + size

    def is_readable(self, addr: int) -> bool:
        return self.read(addr, 1) is not None

    def cstring(self, addr: int, max_len: int = 128, encoding: str = "utf-8") -> Optional[str]:
        raw = self.read(addr, max_len * (2 if encoding == "utf-16-le" else 1))
        if not raw:
            return None
        if encoding == "utf-16-le":
            end = next((i for i in range(0, len(raw) - 1, 2) if raw[i] == 0 and raw[i + 1] == 0), len(raw))
            raw = raw[:end]
        else:
            raw = raw.split(b"\0", 1)[0]
        try:
            s = raw.decode(encoding)
        except UnicodeDecodeError:
            return None
        return s if s and s.isprintable() else None


class BufferSource(MemorySource):
    """In-memory fake process: {base_address: bytes}. First region with `module=True` is the image."""

    def __init__(self, regions: dict[int, bytes | bytearray], module: tuple[int, int]):
        self._regions = sorted((b, bytes(d)) for b, d in regions.items())
        self._module = module

    def regions(self):
        for base, data in self._regions:
            yield base, len(data)

    def read(self, addr, size):
        for base, data in self._regions:
            if base <= addr and addr + size <= base + len(data):
                return data[addr - base: addr - base + size]
        return None

    def module_range(self):
        return self._module


# --------------------------------------------------------------------------------------------
if sys.platform == "win32":
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    psapi = ctypes.WinDLL("psapi", use_last_error=True)

    PROCESS_QUERY_INFORMATION, PROCESS_VM_READ = 0x0400, 0x0010
    MEM_COMMIT, MEM_PRIVATE, MEM_IMAGE = 0x1000, 0x20000, 0x1000000
    PAGE_READWRITE, PAGE_READONLY, PAGE_WRITECOPY, PAGE_GUARD = 0x04, 0x02, 0x08, 0x100
    TH32CS_SNAPPROCESS = 0x2

    class MBI(ctypes.Structure):
        _fields_ = [("BaseAddress", ctypes.c_ulonglong), ("AllocationBase", ctypes.c_ulonglong),
                    ("AllocationProtect", wintypes.DWORD), ("_a1", wintypes.DWORD),
                    ("RegionSize", ctypes.c_ulonglong), ("State", wintypes.DWORD),
                    ("Protect", wintypes.DWORD), ("Type", wintypes.DWORD), ("_a2", wintypes.DWORD)]

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
                    ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.c_void_p),
                    ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
                    ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", ctypes.c_long),
                    ("dwFlags", wintypes.DWORD), ("szExeFile", ctypes.c_wchar * 260)]

    class MODULEINFO(ctypes.Structure):
        _fields_ = [("lpBaseOfDll", ctypes.c_void_p), ("SizeOfImage", wintypes.DWORD),
                    ("EntryPoint", ctypes.c_void_p)]

    k32.OpenProcess.restype = wintypes.HANDLE
    k32.VirtualQueryEx.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.POINTER(MBI), ctypes.c_size_t]
    k32.VirtualQueryEx.restype = ctypes.c_size_t
    k32.ReadProcessMemory.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p,
                                      ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
    k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE

    def find_pid(exe_name: str) -> Optional[int]:
        snap = k32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(entry)
        try:
            ok = k32.Process32FirstW(snap, ctypes.byref(entry))
            while ok:
                if entry.szExeFile.lower() == exe_name.lower():
                    return entry.th32ProcessID
                ok = k32.Process32NextW(snap, ctypes.byref(entry))
        finally:
            k32.CloseHandle(snap)
        return None

    class Win32Process(MemorySource):
        def __init__(self, exe_name: str = "fm.exe", include_readonly: bool = False):
            pid = find_pid(exe_name)
            if pid is None:
                raise RuntimeError(f"{exe_name} is not running — start FM24 and load your save first")
            self.pid = pid
            self.h = k32.OpenProcess(PROCESS_QUERY_INFORMATION | PROCESS_VM_READ, False, pid)
            if not self.h:
                raise RuntimeError(f"OpenProcess failed (error {ctypes.get_last_error()}); "
                                   "try running as the same user as the game")
            self.include_readonly = include_readonly
            self._module = self._main_module()
            self._buf = ctypes.create_string_buffer(1 << 16)
            self._addr = ctypes.addressof(self._buf)
            self._got = ctypes.c_size_t()
            self._got_ref = ctypes.byref(self._got)

        def _main_module(self) -> tuple[int, int]:
            mods = (ctypes.c_void_p * 1024)()
            needed = wintypes.DWORD()
            if not psapi.EnumProcessModules(self.h, mods, ctypes.sizeof(mods), ctypes.byref(needed)):
                raise RuntimeError("EnumProcessModules failed")
            info = MODULEINFO()
            psapi.GetModuleInformation(self.h, ctypes.c_void_p(mods[0]), ctypes.byref(info),
                                       ctypes.sizeof(info))
            return int(info.lpBaseOfDll), int(info.SizeOfImage)

        def module_range(self):
            return self._module

        def regions(self):
            addr, mbi = 0, MBI()
            while k32.VirtualQueryEx(self.h, ctypes.c_void_p(addr), ctypes.byref(mbi), ctypes.sizeof(mbi)):
                prot = mbi.Protect
                ok_prot = prot in (PAGE_READWRITE,) or (self.include_readonly and prot in (PAGE_READONLY, PAGE_WRITECOPY))
                if mbi.State == MEM_COMMIT and mbi.Type == MEM_PRIVATE and ok_prot and not prot & PAGE_GUARD:
                    yield int(mbi.BaseAddress), int(mbi.RegionSize)
                nxt = int(mbi.BaseAddress) + int(mbi.RegionSize)
                if nxt <= addr:
                    break
                addr = nxt

        def read(self, addr, size):
            if addr <= 0 or size <= 0:
                return None
            if size > len(self._buf):
                buf = ctypes.create_string_buffer(size)
                got = ctypes.c_size_t()
                if not k32.ReadProcessMemory(self.h, addr, buf, size, ctypes.byref(got)):
                    return None
                return buf.raw[: got.value] if got.value == size else None
            if not k32.ReadProcessMemory(self.h, addr, self._addr, size, self._got_ref):
                return None
            return ctypes.string_at(self._addr, size) if self._got.value == size else None

        def close(self):
            if self.h:
                k32.CloseHandle(self.h)
                self.h = None
else:  # pragma: no cover
    class Win32Process(MemorySource):  # type: ignore[no-redef]
        def __init__(self, *a, **k):
            raise RuntimeError("Reading game memory needs Windows (FM24 runs there).")
