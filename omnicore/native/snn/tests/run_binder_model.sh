#!/usr/bin/env bash
# Real C11/JNI + Android API contract model; no Android runtime or AOSP build claim.
set -euo pipefail
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
AOSP81=${OCRS_AOSP81_ROOT:-"$ROOT/../../aosp81"}
TMP=$(mktemp -d)
trap 'rm -rf -- "$TMP"' EXIT
export PYTHONDONTWRITEBYTECODE=1
PYTHONPATH="$AOSP81" python3 - "$ROOT" "$TMP/staged" <<'PY'
from pathlib import Path
import sys
from xml.etree import ElementTree as ET
from snn_overlay import stage_snn, SNN_FILES
root, dest = map(Path, sys.argv[1:])
stage_snn(root, dest)
assert {str(p.relative_to(dest)) for p in dest.rglob('*') if p.is_file()} == set(SNN_FILES)
ns = '{http://schemas.android.com/apk/res/android}'
manifest = ET.parse(dest/'android/AndroidManifest.xml').getroot()
permission = manifest.find('permission')
assert manifest.get(ns+'sharedUserId') is None and not manifest.findall('uses-permission')
assert permission.get(ns+'protectionLevel') == 'signature'
app = manifest.find('application')
assert app.get(ns+'allowBackup') == 'false'
service = app.find('service')
assert service.get(ns+'permission') == permission.get(ns+'name')
assert service.get(ns+'process') == ':engine' and service.get(ns+'exported') == 'true'
assert service.find('intent-filter') is None
print('PASS curated 16-file overlay, signature permission and separate service process')
PY
# Minimal GNU Make contract model executes the actual header-generation rule.
# Full AOSP Kati/Ninja, SDK, AIDL and linker are intentionally not emulated.
: > "$TMP/empty.mk"
cat > "$TMP/model.mk" <<MAKE
my-dir = $TMP/staged
local-generated-sources-dir = \$(if \$(filter SHARED_LIBRARIES,\$(LOCAL_MODULE_CLASS)),$TMP/gen,\$(error missing module class))
CLEAR_VARS := $TMP/empty.mk
BUILD_SHARED_LIBRARY := $TMP/empty.mk
BUILD_PACKAGE := $TMP/empty.mk
include $TMP/staged/Android.mk
MAKE
make --no-print-directory -f "$TMP/model.mk" "$TMP/gen/weights.inc"
printf '8809b0de1fd282a8b2ced545e6987007e79d5b9f777509451d2aa4295fa33b74  %s\n' "$TMP/gen/weights.inc" | sha256sum -c -
JDK=$(dirname "$(dirname "$(readlink -f "$(command -v javac)")")")
mkdir -p "$TMP/classes"
clang -std=c11 -Wall -Wextra -Werror -fsanitize=undefined -fsanitize-trap=all -I"$TMP/gen" -I"$TMP/staged/src" -I"$JDK/include" -I"$JDK/include/linux" -shared -fPIC -pthread \
    "$TMP/staged/src/snn.c" "$TMP/staged/src/fabric.c" "$TMP/staged/src/fabric_jni.c" -o "$TMP/libocr_fabric_jni.so"
python3 "$ROOT/tests/build_android_model.py" "$TMP/model"
mapfile -t MODEL < <(find "$TMP/model" -name '*.java' -type f | sort)
javac --release 8 -Xlint:all,-options -Werror -d "$TMP/classes" "${MODEL[@]}" \
    "$TMP/staged/java/org/omnicore/snn/NativeFabric.java" "$TMP/staged/android/src/org/omnicore/snn/"*.java \
    "$ROOT/tests/SessionTest.java" "$ROOT/tests/ServiceModelTest.java"
java -cp "$TMP/classes" org.omnicore.snn.SessionTest
java -Xcheck:jni -Djava.library.path="$TMP" -cp "$TMP/classes" org.omnicore.snn.ServiceModelTest
printf 'PASS staged native build, Java 8 compatibility, UBSan trap and JNI checks\n'
