"""Materialize exactly the system-image SNN service build inputs, not tests or generated binaries."""
from pathlib import Path
import shutil

SNN_FILES = (
    'Android.mk', 'android/AndroidManifest.xml',
    'android/src/org/omnicore/snn/IOmniSnn.aidl',
    'android/src/org/omnicore/snn/SessionController.java',
    'android/src/org/omnicore/snn/NativeBackend.java',
    'android/src/org/omnicore/snn/OmniSnnService.java',
    'java/org/omnicore/snn/NativeFabric.java',
    'src/snn.c', 'src/snn.h', 'src/r3mem.h', 'src/priority.h',
    'src/fabric.c', 'src/fabric.h', 'src/fabric_jni.c',
    'src/checkpoint.inc', 'src/generate_weights.py',
)


def stage_snn(source: Path, destination: Path) -> None:
    """Destination is a new path in a private temporary directory owned by caller."""
    if source.is_symlink() or not source.is_dir():
        raise ValueError('invalid_snn_source_root')
    root = source.resolve(strict=True)
    files = []
    for name in SNN_FILES:
        path = root
        for component in Path(name).parts:
            path /= component
            if path.is_symlink():
                raise ValueError('symlink_snn_source:' + name)
        if not path.is_file():
            raise ValueError('missing_snn_source:' + name)
        files.append((path, destination/name))
    destination.mkdir()
    try:
        for path, target in files:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
            if target.read_bytes() != path.read_bytes():
                raise ValueError('snn_source_copy_mismatch:' + str(path))
    except BaseException:
        shutil.rmtree(destination)
        raise
