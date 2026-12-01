"""Deterministic shell integration test: model AOSP host commands, execute real wrapper."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


class BuildProductOutTest(unittest.TestCase):
    def test_selected_product_output_not_hardcoded(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scripts = root / 'scripts'
            scripts.mkdir()
            shutil.copyfile(Path(__file__).resolve().parents[1] / 'build_generic.sh', scripts / 'build_generic.sh')
            # External source/overlay contracts are outside this shell test.
            for name in ('preflight.py', 'install_overlay.py'):
                (scripts / name).write_text('import sys\nassert "--aosp" in sys.argv and "--lock" in sys.argv\n')
            (scripts / 'verify_generic_build.py').write_text(
                'import sys\nfrom pathlib import Path\n'
                'p = Path(sys.argv[2])\n'
                'assert (p / "selected-product").read_text() == "current"\n'
                'print("MODEL_IMAGE_CHECK")\n')
            aosp = root / 'aosp'
            (aosp / 'build').mkdir(parents=True)
            lock = aosp / 'manifest.lock.xml'
            lock.write_text('<manifest/>')
            (aosp / 'build/envsetup.sh').write_text(
                'lunch() { [[ "$1" == omnicore_emulator_x86_64-eng ]]; }\n'
                'get_abs_build_var() { [[ "$1" == PRODUCT_OUT ]] && printf "%s\\n" "$PWD/out/target/product/custom_x86_64"; }\n'
                'm() { mkdir -p out/target/product/custom_x86_64; printf current > out/target/product/custom_x86_64/selected-product; }\n')
            result = subprocess.run(['bash', str(scripts / 'build_generic.sh'), str(aosp), str(lock)],
                                    env={**os.environ, 'OMNICORE_BUILD_JOBS': '1'},
                                    capture_output=True, text=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn('MODEL_IMAGE_CHECK', (aosp / 'out/omnicore-evidence/image-sanity.json').read_text())


if __name__ == '__main__':
    unittest.main()
