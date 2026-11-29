"""Trusted host adapter for the native SNN fabric; no remote library paths."""
from __future__ import annotations
import ctypes as C
from dataclasses import dataclass
from pathlib import Path
import threading
from .nano_resources import NanoGovernor


class FabricError(RuntimeError):
    pass


class _Frame(C.Structure):
    _fields_ = [('status', C.c_int32), ('work', C.c_uint32), ('macs', C.c_uint32), ('outputs', C.c_int32 * 36)]


@dataclass(frozen=True)
class Frame:
    status: int
    work: int
    macs: int
    outputs: tuple[int, ...]


def _check(code: int) -> None:
    if code != 0:
        raise FabricError(f'native_fabric:{code}')


def _uint(value: int, maximum: int, minimum: int = 0) -> int:
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError('invalid_fabric_argument')
    return value


class NativeFabric:
    """Context-managed single-owner ABI, with shared host governor admission.

    The library path is trusted deployment configuration. Use the SAME governor
    instance as other local workers to share the slot. No process-level jail.
    """
    def __init__(self, library: Path, governor: NanoGovernor):
        if not library.is_absolute():
            raise ValueError('absolute_library_path_required')
        self._lock = threading.Lock()
        self._governor = governor
        self._lib = C.CDLL(str(library))
        p, u, q = C.c_void_p, C.c_uint32, C.c_uint64
        functions = {'create':([],p), 'destroy':([p],None),
            'acquire':([p,u,C.POINTER(q),C.POINTER(C.POINTER(C.c_int32))],C.c_int),
            'submit':([p,u,q,u,q],C.c_int), 'run':([p,q,u],C.c_int),
            'result':([p,u,q,C.POINTER(C.POINTER(_Frame))],C.c_int),
            'release':([p,u,q],C.c_int)}
        for name,(args,result) in functions.items():
            fn = getattr(self._lib,'ocr_fabric_'+name)
            fn.argtypes,fn.restype = args,result
        self._handle = self._lib.ocr_fabric_create()
        if not self._handle:
            raise FabricError('allocation_failed')

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def _open(self):
        if not self._handle:
            raise FabricError('fabric_closed')
        return self._handle

    def close(self):
        with self._lock:
            if self._handle:
                self._lib.ocr_fabric_destroy(self._handle)
                self._handle = None

    def submit(self, lane: int, inputs, limit: int, budget_ns: int) -> int:
        _uint(lane,27); _uint(limit,100000,1); _uint(budget_ns,1_000_000_000,1)
        if not isinstance(inputs,(tuple,list)) or len(inputs)!=16:
            raise ValueError('expected_16_q12_values')
        values = tuple(inputs)
        if len(values)!=16 or any(type(x) is not int or not -4096<=x<=4096 for x in values):
            raise ValueError('invalid_q12_values')
        with self._lock:
            handle = self._open(); token = C.c_uint64(); ptr = C.POINTER(C.c_int32)()
            _check(self._lib.ocr_fabric_acquire(handle,lane,C.byref(token),C.byref(ptr)))
            try:
                if not ptr or not token.value:
                    raise FabricError('invalid_native_lease')
                for i,x in enumerate(values): ptr[i]=x
                _check(self._lib.ocr_fabric_submit(handle,lane,token.value,limit,budget_ns))
            except BaseException:
                _check(self._lib.ocr_fabric_release(handle,lane,token.value))
                raise
            return token.value

    def run(self, workers: int = 1):
        _uint(workers,2,1)
        with self._lock:
            handle = self._open()
            with self._governor.admit() as available:
                _check(self._lib.ocr_fabric_run(handle,_uint(available,2**64-1),workers))

    def result(self, lane: int, token: int) -> Frame:
        _uint(lane,27); _uint(token,2**64-1,1)
        with self._lock:
            ptr = C.POINTER(_Frame)()
            _check(self._lib.ocr_fabric_result(self._open(),lane,token,C.byref(ptr)))
            if not ptr: raise FabricError('invalid_native_result')
            f = ptr.contents
            return Frame(f.status,f.work,f.macs,tuple(f.outputs))

    def release(self, lane: int, token: int):
        _uint(lane,27); _uint(token,2**64-1,1)
        with self._lock:
            _check(self._lib.ocr_fabric_release(self._open(),lane,token))
