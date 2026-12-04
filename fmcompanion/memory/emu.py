"""Run FM's own functions in a CPU emulator (unicorn) over a read-only view of the game.

Pages are copied from the source (live process or memory dump) on first use; every write the emulated code makes stays in the
emulator. Nothing is ever written to FM, nothing is injected. `unicorn` is an optional dependency (pip install unicorn).
"""
import struct
from typing import Optional

try:
    import unicorn as U
    from unicorn import x86_const as X
except ImportError:                                  # optional: callers check `available()`
    U = X = None

TEB, STACK, STOP, SCRATCH = 0x600000000000, 0x610000000000, 0x620000000000, 0x630000000000
HEAP, HEAP_SIZE = 0x640000000000, 0x10000000
_PAGE, _MASK = 0x1000, (1 << 64) - 1
_BLOCK = 0x40000     # game memory is mapped in blocks: thousands of single-page mappings make unicorn quadratically slow
_RVA_ISA_ENABLED = 0x6302FBC                          # __isa_enabled of fm.exe 24.4.2 (bit 5 = AVX2)
# first bytes of the C runtime's memmove (mov rax, rcx; lea r10, [..]) and memset (mov rax, rcx; mov r9, rcx; lea r10, [..])
_RUNTIME = ((bytes.fromhex("488bc14c8d15"), "memmove"), (bytes.fromhex("488bc14c8bc94c8d15"), "memset"))


def available() -> bool:
    return U is not None


class Emulator:
    def __init__(self, src):
        if U is None:
            raise RuntimeError("the emulator needs unicorn (pip install unicorn)")
        self.src = src
        self.base = src.module_range()[0]
        self._pages = {}
        self._dirty = set()
        self._patches = []
        self._replaced = set()
        self.fault = None
        mu = self.mu = U.Uc(U.UC_ARCH_X86, U.UC_MODE_64)
        for addr, size in ((TEB, 0x40000), (STACK, 0x200000), (STOP, _PAGE), (SCRATCH, 0x100000), (HEAP, HEAP_SIZE)):
            mu.mem_map(addr, size)
        array, self.tls = TEB + 0x1000, TEB + 0x20000          # one fake thread: every TLS slot points at one block
        mu.mem_write(TEB + 0x30, struct.pack("<Q", TEB))        # NT_TIB.Self
        mu.mem_write(TEB + 0x48, struct.pack("<Q", 1))          # thread id (critical sections)
        mu.mem_write(TEB + 0x58, struct.pack("<Q", array))
        mu.mem_write(array, struct.pack("<Q", self.tls) * 2048)
        mu.reg_write(X.UC_X86_REG_GS_BASE, TEB)
        mu.hook_add(U.UC_HOOK_MEM_UNMAPPED, self._unmapped)
        # only writes to game memory are tracked (not the emulator's own stack / heap: a Python hook per write is slow)
        for lo, hi in ((0x10000, TEB - 1), (HEAP + HEAP_SIZE, 0x7FFFFFFFFFFF)):
            mu.hook_add(U.UC_HOOK_MEM_WRITE, self._written, None, lo, hi)
        self._top = HEAP
        self._blocks = {}
        self._hook_heap()
        self._plain_maths()
        isa = src.u32(self.base + _RVA_ISA_ENABLED)          # fm.exe's own C runtime: no AVX2 paths
        if isa is not None:
            self._patch(self.base + _RVA_ISA_ENABLED, struct.pack("<I", isa & ~(1 << 5)))
        self.seed(0x853C49E6748FEA9B, 0xDA3E39CB94B95BDB)

    # ---- memory --------------------------------------------------------------------------------------------------------
    def _map(self, page: int) -> bool:
        if page in self._pages or TEB <= page < HEAP + HEAP_SIZE:
            return True
        start = page & ~(_BLOCK - 1)
        offsets = range(0, _BLOCK, _PAGE)
        data = None if any(start + o in self._pages for o in offsets) else self.src.read(start, _BLOCK)
        if data is None or len(data) != _BLOCK:                  # the block is partly unmapped: this page alone
            start, offsets, data = page, (0,), self.src.read(page, _PAGE)
            if data is None:
                return False
        self.mu.mem_map(start, len(data))
        self.mu.mem_write(start, data)
        for o in offsets:
            self._pages[start + o] = data[o:o + _PAGE]
        return True

    def _unmapped(self, mu, access, addr, size, value, _):
        ok = self._map(addr & ~0xFFF) and self._map((addr + max(size, 1) - 1) & ~0xFFF)
        if not ok:
            self.fault = addr
        return ok

    def _written(self, mu, access, addr, size, value, _):
        page = addr & ~0xFFF
        if page in self._pages:
            self._dirty.add(page)

    def reset(self) -> None:
        """Undo every write the emulated code made to game pages and empty the heap."""
        for page in self._dirty:
            self.mu.mem_write(page, self._pages[page])
        self._dirty.clear()
        self._top = HEAP
        self._blocks = {}

    def _patch(self, addr: int, data: bytes) -> None:
        """A change of the emulator's copy that survives `reset` and `refresh`."""
        self._patches.append((addr, bytes(data)))
        self._apply(addr, data)

    def _apply(self, addr: int, data: bytes) -> None:
        self.write(addr, data)
        for page in range(addr & ~0xFFF, addr + len(data), _PAGE):
            self._pages[page] = bytes(self.mu.mem_read(page, _PAGE))

    def refresh(self) -> None:
        """Copy every cached page again (a running game: pages copied at different moments can contradict each other)."""
        self.reset()
        for page in list(self._pages):
            data = self.src.read(page, _PAGE)
            if data is not None:
                self._pages[page] = data
                self.mu.mem_write(page, data)
        for addr, data in self._patches:
            self._apply(addr, data)
        self._dirty.clear()

    def read(self, addr: int, size: int) -> bytes:
        for page in range(addr & ~0xFFF, addr + size, _PAGE):
            self._map(page)
        return bytes(self.mu.mem_read(addr, size))

    def write(self, addr: int, data: bytes) -> None:
        for page in range(addr & ~0xFFF, addr + len(data), _PAGE):
            self._map(page)
            if page in self._pages:
                self._dirty.add(page)
        self.mu.mem_write(addr, data)

    def s16(self, addr: int) -> int:
        return struct.unpack("<h", self.read(addr, 2))[0]

    # ---- heap -----------------------------------------------------------------------------------------------------------
    def _imports(self, wanted: set) -> dict:
        """{name: address} of functions in fm.exe's import address table (already bound to their DLLs)."""
        base, src, out = self.base, self.src, {}
        desc = base + src.u32(base + src.u32(base + 0x3C) + 0x90)
        while True:
            lookup, _, _, name, iat = struct.unpack("<5I", src.read(desc, 20))
            if not name:
                return out
            for i in range(4000):
                entry = src.u64(base + (lookup or iat) + 8 * i)
                if not entry:
                    break
                if not entry >> 63 and (func := src.cstring(base + entry + 2)) in wanted:
                    out[func] = src.u64(base + iat + 8 * i)
            desc += 20

    def _ntdll_exports(self, wanted: set) -> dict:
        """{name: address} of ntdll exports; ntdll is found through fm.exe's imported EnterCriticalSection (an ntdll forward)."""
        src = self.src
        inside = self._imports({"EnterCriticalSection"})["EnterCriticalSection"]
        mod = inside & ~0xFFFF
        while src.read(mod, 2) != b"MZ":
            mod -= 0x10000
        table = mod + src.u32(mod + src.u32(mod + 0x3C) + 0x88)
        funcs, names, ords = (mod + src.u32(table + o) for o in (0x1C, 0x20, 0x24))
        out = {}
        for i in range(src.u32(table + 0x18)):
            name = src.cstring(mod + src.u32(names + 4 * i))
            if name in wanted:
                out[name] = mod + src.u32(funcs + 4 * struct.unpack("<H", src.read(ords + 2 * i, 2))[0])
        return out

    def _plain_maths(self) -> None:
        """Switch the C runtime's maths functions off their FMA3 (AVX) path: clear the flag powf tests at its entry."""
        for addr in self._imports({"powf"}).values():
            head = self.src.read(addr, 0x30) or b""
            k = head.find(bytes.fromhex("833d"))          # cmp dword [rip + disp32], 0
            if k >= 0:
                self._patch(addr + k + 7 + struct.unpack_from("<i", head, k + 2)[0], bytes(4))

    def alloc(self, size: int) -> int:
        size = (max(size, 1) + 15) & ~15
        addr = self._top
        if addr + size > HEAP + HEAP_SIZE:
            raise MemoryError("emulator heap exhausted")
        self._top += size + 16
        self._blocks[addr] = size
        self.mu.mem_write(addr, bytes(size))
        return addr

    def _hook_heap(self) -> None:
        """Windows heap calls go to a bump allocator inside the emulator (the real heap cannot be emulated)."""
        def ret(value):
            mu = self.mu
            rsp = mu.reg_read(X.UC_X86_REG_RSP)
            mu.reg_write(X.UC_X86_REG_RAX, value)
            mu.reg_write(X.UC_X86_REG_RSP, rsp + 8)
            mu.reg_write(X.UC_X86_REG_RIP, struct.unpack("<Q", mu.mem_read(rsp, 8))[0])

        def arg(reg):
            return self.mu.reg_read(reg)

        def realloc():
            old, size = arg(X.UC_X86_REG_R8), arg(X.UC_X86_REG_R9)
            new = self.alloc(size)
            if old:
                self.write(new, self.read(old, min(size, self._blocks.get(old, size))))
            ret(new)

        calls = {"RtlAllocateHeap": lambda: ret(self.alloc(arg(X.UC_X86_REG_R8))), "RtlFreeHeap": lambda: ret(1),
                 "RtlReAllocateHeap": realloc, "RtlSizeHeap": lambda: ret(self._blocks.get(arg(X.UC_X86_REG_R8), 0))}
        # FM's lock-free free lists (SList): in a running game their head and nodes are copied at different moments, so a
        # pop can follow a stale pointer. An empty list (pop 0, push ignored) makes the allocator take a fresh block.
        calls.update({"RtlInterlockedPopEntrySList": lambda: ret(0), "RtlInterlockedPushEntrySList": lambda: ret(0)})
        hooks = {addr: calls[name] for name, addr in self._ntdll_exports(set(calls)).items()}
        # FM 24.4.2's own pool allocator (pool, size) / free: its free lists cannot be rebuilt inside the emulator
        hooks[self.base + 0x18FEF20] = lambda: ret(self.alloc(arg(X.UC_X86_REG_RDX)))
        hooks[self.base + 0x18FF320] = lambda: ret(0)

        def sized_alloc():        # second pool allocator (allocator, size): the block starts with the size if header > 0
            header = struct.unpack("<I", self.read(arg(X.UC_X86_REG_RCX) + 0x30, 4))[0]
            size = arg(X.UC_X86_REG_RDX)
            block = self.alloc(header + size)
            if header:
                self.mu.mem_write(block, struct.pack("<I", size & 0xFFFFFFFF))
            ret(block + header)

        hooks[self.base + 0x1900E40] = sized_alloc      # its free lists are followed live and can be stale
        hooks[self.base + 0x1900EF0] = lambda: ret(0)
        for addr, func in hooks.items():
            self.mu.hook_add(U.UC_HOOK_CODE, lambda mu, a, s, f: f(), func, begin=addr, end=addr)

    # ---- execution ------------------------------------------------------------------------------------------------------
    def seed(self, state: int, inc: int) -> None:
        """Seed the thread's PCG32 generator (TLS +0x160) and set up the thread's static-initialisation epoch."""
        self.mu.mem_write(self.tls + 0x168, struct.pack("<QQ", state & _MASK, (inc | 1) & _MASK))
        self.mu.mem_write(self.tls + 0x3C, b"\x01")
        # MSVC thread-safe statics: initialised guards hold INT_MIN + n, never-built ones 0; this epoch skips the former and
        # lets the engine construct the latter itself
        self.mu.mem_write(self.tls + 0x38, struct.pack("<i", -(1 << 31) + 0x100000))

    def _replace_runtime(self, rip: int) -> Optional[int]:
        """The C runtime's memmove / memset use AVX, which unicorn lacks: replace them by Python. Returns the entry."""
        blob = self.src.read(rip - 0x500, 0x500) or b""
        found = [(blob.rfind(head), name) for head, name in _RUNTIME]
        k, name = max(found)
        entry = rip - 0x500 + k
        if k < 0 or entry in self._replaced:
            return None
        self._replaced.add(entry)

        def stub(mu, addr, size, _):
            dst, second, n = (mu.reg_read(r) for r in (X.UC_X86_REG_RCX, X.UC_X86_REG_RDX, X.UC_X86_REG_R8))
            if n:
                self.write(dst, self.read(second, n) if name == "memmove" else bytes([second & 0xFF]) * n)
            rsp = mu.reg_read(X.UC_X86_REG_RSP)
            mu.reg_write(X.UC_X86_REG_RAX, dst)
            mu.reg_write(X.UC_X86_REG_RSP, rsp + 8)
            mu.reg_write(X.UC_X86_REG_RIP, struct.unpack("<Q", mu.mem_read(rsp, 8))[0])

        self.mu.hook_add(U.UC_HOOK_CODE, stub, begin=entry, end=entry)
        self.mu.ctl_remove_cache(entry, entry + 0x1000)
        return entry

    def call(self, rva: int, *args: int, limit: int = 20_000_000) -> int:
        """Call fm.exe+rva with the Windows x64 convention; returns rax."""
        mu = self.mu
        rsp = ((STACK + 0x1F0000 - 0x200) & ~0xF) - 8
        mu.mem_write(rsp, struct.pack("<Q", STOP))
        for reg, a in zip((X.UC_X86_REG_RCX, X.UC_X86_REG_RDX, X.UC_X86_REG_R8, X.UC_X86_REG_R9), args):
            mu.reg_write(reg, a & _MASK)
        for i, a in enumerate(args[4:]):
            mu.mem_write(rsp + 0x28 + 8 * i, struct.pack("<Q", a & _MASK))
        mu.reg_write(X.UC_X86_REG_RSP, rsp)
        self.fault = None
        pc = self.base + rva
        while True:
            try:
                mu.emu_start(pc, STOP, count=limit)
                break
            except U.UcError as e:
                rip = mu.reg_read(X.UC_X86_REG_RIP)
                if e.errno == U.UC_ERR_INSN_INVALID and self.read(rip, 3) == bytes.fromhex("f30fc7"):     # rdpid reg: processor 0
                    reg = (X.UC_X86_REG_RAX, X.UC_X86_REG_RCX, X.UC_X86_REG_RDX, X.UC_X86_REG_RBX)[self.read(rip + 3, 1)[0] & 3]
                    mu.reg_write(reg, 0)
                    pc = rip + 4
                    continue
                if e.errno == U.UC_ERR_INSN_INVALID:
                    # restart the interrupted routine from its entry: rcx / rdx / r8 are still the arguments there
                    pc = self._replace_runtime(rip)
                    if pc:
                        continue
                where = f"fm.exe+{rip - self.base:#x}" if 0 <= rip - self.base < 0x10000000 else f"{rip:#x}"
                raise RuntimeError(f"emulation failed at {where}: {e} (address {self.fault and hex(self.fault)})") from None
        if mu.reg_read(X.UC_X86_REG_RIP) != STOP:
            raise RuntimeError(f"emulation of fm.exe+{rva:#x} did not return")
        return mu.reg_read(X.UC_X86_REG_RAX)
