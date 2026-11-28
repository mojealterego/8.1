import ctypes as C
import random
import sys
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, os.environ.get("OCRS_HOST_ROOT", str(ROOT.parents[1] / "host")))
Q = 4096
CLOCK = C.CFUNCTYPE(C.c_uint64, C.c_void_p)

class State(C.Structure):
    _fields_ = [('tick', C.c_uint64), ('potential', C.c_int32*68), ('refractory', C.c_uint8*68), ('feedback', C.c_int32*16)]

class Result(C.Structure):
    _fields_ = [('status', C.c_int32), ('work', C.c_uint32), ('macs', C.c_uint32), ('outputs', C.c_int32*36)]

class NativeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory(); cls.addClassCleanup(tmp.cleanup)
        subprocess.run([sys.executable, str(ROOT / "src/generate_weights.py")], check=True)
        lib = Path(tmp.name)/'snn.so'
        subprocess.run(['clang','-std=c11','-Wall','-Wextra','-Werror','-fsanitize=undefined','-fsanitize-trap=all','-shared','-fPIC',str(ROOT/'src/snn.c'),'-o',str(lib)],check=True)
        cls.lib = C.CDLL(str(lib))
        cls.run_frame = cls.lib.ocr_snn_step
        cls.run_frame.argtypes = [C.POINTER(State), C.POINTER(C.c_int32), C.c_uint32, C.c_uint64, CLOCK, C.c_void_p, C.POINTER(Result)]
        cls.run_frame.restype = C.c_int32

    def step(self, state, inputs, limit=8192, clock=None):
        r = Result(); cb = CLOCK(clock or (lambda _: 0))
        code = self.run_frame(C.byref(state),(C.c_int32*16)(*inputs),limit,1000,cb,None,C.byref(r))
        self.assertEqual(code,r.status)
        return r

    def test_zero_and_work_accounting(self):
        state = State(); r = self.step(state,[0]*16)
        self.assertEqual((r.status,state.tick,r.macs), (0,1,0))
        self.assertEqual(list(r.outputs),[0]*36)
        self.assertGreater(r.work,0)

    def test_budget_rollback(self):
        state = State(); self.step(state,[1000]*16)
        before = bytes(state)
        r = self.step(state,[-3000]*16,limit=150)
        self.assertEqual(r.status,1); self.assertEqual(bytes(state),before)
        self.assertEqual(list(r.outputs),[0]*36)
        self.assertGreater(r.macs,0)

    def test_clock_abort_and_recovery(self):
        state = State(); before = bytes(state); values=iter(range(0,10000,100))
        self.assertEqual(self.step(state,[4096]*16,clock=lambda _:next(values)).status,2)
        self.assertEqual(bytes(state),before)
        self.assertEqual(self.step(state,[4096]*16).status,0)

    def test_regressing_clock(self):
        state=State(); values=iter([10,9])
        self.assertEqual(self.step(state,[0]*16,clock=lambda _:next(values)).status,2)
        self.assertEqual(state.tick,0)

    def test_invalid_input_and_state(self):
        state=State(); self.assertEqual(self.step(state,[4097]*16).status,3)
        self.assertEqual(state.tick,0)
        state.refractory[5]=2; before=bytes(state)
        self.assertEqual(self.step(state,[0]*16).status,3); self.assertEqual(bytes(state),before)

    def test_tick_overflow(self):
        state=State(); state.tick=2**64-1
        self.assertEqual(self.step(state,[0]*16).status,3); self.assertEqual(state.tick,2**64-1)

    def test_differential(self):
        from omnicore_host.neuromorphic import OmegaXNeuromorphicVArch
        ref=OmegaXNeuromorphicVArch(cache_capacity=0,clock=lambda:0)
        state=State(); rng=random.Random(81)
        for i in range(200):
            inputs=[rng.randint(-4096,4096) for _ in range(16)] if i%5 else [0]*16
            r=self.step(state,inputs); expected=ref.execute_frame([x/Q for x in inputs]); snap=ref.snapshot()
            self.assertEqual(r.status,0)
            self.assertEqual((state.tick,r.work,r.macs),(expected.tick,expected.work,expected.macs))
            self.assertEqual(list(r.outputs),[round(x*Q) for row in expected.outputs for x in row])
            self.assertEqual(list(zip(state.potential,state.refractory)),[pair for row in snap.membranes for pair in row])
            self.assertEqual(tuple(state.feedback),snap.feedback)

if __name__=='__main__': unittest.main()
