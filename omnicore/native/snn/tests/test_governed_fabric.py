import ctypes as C
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from omnicore_host.nano_resources import MiB, NanoGovernor, ResourceDenied
from omnicore_host.native_fabric import NativeFabric, FabricError

ROOT = Path(__file__).resolve().parents[1]

class GovernedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory(); cls.addClassCleanup(tmp.cleanup)
        cls.lib = Path(tmp.name)/'fabric.so'
        subprocess.run(['clang','-std=c11','-Wall','-Wextra','-Werror','-shared','-fPIC','-pthread',
                        str(ROOT/'src/snn.c'),str(ROOT/'src/fabric.c'),'-o',str(cls.lib)],check=True)

    def test_pressure_busy_recovery_and_ffi(self):
        available = [159*MiB]
        governor = NanoGovernor(available=lambda: available[0])
        with NativeFabric(self.lib,governor) as f:
            token = f.submit(0,[0]*16,8192,1_000_000_000)
            with self.assertRaisesRegex(ResourceDenied,'memory_pressure'): f.run(2)
            available[0] = 160*MiB
            with governor.admit():
                with self.assertRaisesRegex(ResourceDenied,'worker_busy'): f.run(2)
            f.run(2)
            self.assertEqual(f.result(0,token).outputs,(0,)*36)
            self.assertEqual(f.result(0,token).status,0)
            f.release(0,token)
            with self.assertRaises(FabricError): f.result(0,token)
        with self.assertRaises(FabricError): f.run(1)

    def test_invalid_input_and_reuse(self):
        with NativeFabric(self.lib,NanoGovernor(available=lambda:160*MiB)) as f:
            for value in (4097,True,-4097):
                with self.assertRaises(ValueError): f.submit(0,[value]*16,8192,1000)
            token=f.submit(0,[0]*16,1,1_000_000_000)
            f.run(1); self.assertEqual(f.result(0,token).status,1); f.release(0,token)

if __name__=='__main__': unittest.main()
