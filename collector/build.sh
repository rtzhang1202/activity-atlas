#!/usr/bin/env bash
# =============================================================================
# AtlasCollector — reproducible pure-SDK manual Android build script
# (follows KeyPilot's zero-Gradle pipeline: aapt2 + two-stage javac + d8 + apksigner)
#
# Pipeline:
#   1. gen_icons.py (deterministic M3 adaptive launcher icons)
#   2. aapt2 compile + link (generates R.java + base.apk)
#   3. javac Stage 1: compile generated R.java -> out/r_classes
#   4. javac Stage 2: compile app Java sources against android.jar + out/r_classes -> out/classes
#   5. d8: dex out/r_classes + out/classes -> out/dex/classes.dex
#   6. inject classes.dex -> zipalign -> keystore -> apksigner (v1+v2+v3)
#   7. verification: apksigner verify + aapt2 badging + dexdump + ZERO-ROOT audit + sha256
#
# Output: release/AtlasCollector.apk (signed v1+v2+v3)
# Run:    bash build.sh
# =============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cygpath -m "$SCRIPT_DIR" 2>/dev/null || echo "$SCRIPT_DIR")"

SDK="${ANDROID_SDK_ROOT:-${ANDROID_HOME:-C:/Users/25451/AppData/Local/Android/Sdk}}"
BT="$SDK/build-tools/37.0.0"
ANDROID_JAR="$SDK/platforms/android-37.0/android.jar"

JAVA_HOME="${JAVA_HOME:-C:/Program Files/Android/Android Studio/jbr}"
JAVA="$JAVA_HOME/bin/java.exe"
JAVAC="$JAVA_HOME/bin/javac.exe"
JAR="$JAVA_HOME/bin/jar.exe"
KEYTOOL="$JAVA_HOME/bin/keytool.exe"

AAPT2="$BT/aapt2.exe"
ZIPALIGN="$BT/zipalign.exe"
DEXDUMP="$BT/dexdump.exe"
D8_JAR="$BT/lib/d8.jar"
APKSIGNER_JAR="$BT/lib/apksigner.jar"

PY="${PYTHON:-C:/Users/25451/AppData/Local/Programs/Python/Python312/python.exe}"

KS="$ROOT/keystore/atlascollector.jks"
KS_ALIAS="atlascollector"
KS_PASS="atlascollector_release_key"

APP_SRC="$ROOT/app/src/main"
OUT="$ROOT/out"
RELEASE="$ROOT/release"

for f in "$ANDROID_JAR" "$AAPT2" "$ZIPALIGN" "$DEXDUMP" "$D8_JAR" "$APKSIGNER_JAR" \
         "$JAVA" "$JAVAC" "$JAR" "$KEYTOOL" "$PY"; do
  [ -e "$f" ] || { echo "MISSING: $f" >&2; exit 1; }
done

# ---- 1. adaptive launcher icons ----
echo "== [1/8] generating launcher icons"
"$PY" "$ROOT/scripts/gen_icons.py"

# ---- 2. clean output dirs ----
echo "== [2/8] clean out/"
rm -rf "$OUT"
mkdir -p "$OUT/gen" "$OUT/r_classes" "$OUT/classes" "$OUT/dex" "$RELEASE"

# ---- 3. aapt2 compile + link (also emitting R.java) ----
echo "== [3/8] aapt2 compile + link"
"$AAPT2" compile --dir "$APP_SRC/res" -o "$OUT/res.zip"
"$AAPT2" link -o "$OUT/base.apk" \
  --manifest "$APP_SRC/AndroidManifest.xml" \
  -I "$ANDROID_JAR" \
  --java "$OUT/gen" \
  --min-sdk-version 26 --target-sdk-version 37 \
  --version-code 1 --version-name 0.1.0 \
  "$OUT/res.zip"

# ---- 4. javac two-stage compilation ----
echo "== [4/8] javac Stage 1 (generated R.java -> out/r_classes)"
( cd "$ROOT" \
  && find out/gen -name '*.java' | sed 's/^/"/; s/$/"/' > out/r_sources.txt \
  && "$JAVAC" -encoding UTF-8 --release 17 \
       -classpath "$ANDROID_JAR" \
       -d "$OUT/r_classes" \
       @out/r_sources.txt )

echo "== [4/8] javac Stage 2 (app sources -> out/classes)"
( cd "$ROOT" \
  && find app/src/main/java -name '*.java' | sed 's/^/"/; s/$/"/' > out/app_sources.txt \
  && "$JAVAC" -encoding UTF-8 --release 17 -Xlint:unchecked \
       -classpath "$ANDROID_JAR;$OUT/r_classes" \
       -d "$OUT/classes" \
       @out/app_sources.txt )

# ---- 5. d8 ----
echo "== [5/8] d8 (r_classes + app classes)"
"$JAR" cf "$OUT/app-classes.jar" -C "$OUT/r_classes" .
"$JAR" uf "$OUT/app-classes.jar" -C "$OUT/classes" .
"$JAVA" -cp "$D8_JAR" com.android.tools.r8.D8 \
  --release --min-api 26 \
  --lib "$ANDROID_JAR" \
  --output "$OUT/dex" \
  "$OUT/app-classes.jar"

# ---- 6. inject classes.dex + zipalign ----
echo "== [6/8] add classes.dex & zipalign"
"$PY" - "$OUT/base.apk" "$OUT/dex/classes.dex" <<'PYEOF'
import sys, zipfile
apk, dex = sys.argv[1], sys.argv[2]
with zipfile.ZipFile(apk, "a", compression=zipfile.ZIP_DEFLATED) as z:
    z.write(dex, "classes.dex")
print("classes.dex injected into", apk)
PYEOF

"$ZIPALIGN" -f 4 "$OUT/base.apk" "$OUT/aligned.apk"

# ---- 7. keystore + apksigner (v1+v2+v3) ----
echo "== [7/8] keystore & apksigner (v1+v2+v3)"
mkdir -p "$ROOT/keystore"
if [ ! -f "$KS" ]; then
  echo "  generating new keystore: $KS"
  "$KEYTOOL" -genkeypair -v -keystore "$KS" -alias "$KS_ALIAS" \
    -keyalg RSA -keysize 2048 -validity 10000 \
    -storepass "$KS_PASS" -keypass "$KS_PASS" \
    -dname "CN=AtlasCollector, OU=ActivityAtlas, O=rtzhang, C=CN"
fi

"$JAVA" -jar "$APKSIGNER_JAR" sign \
  --v1-signing-enabled true \
  --v2-signing-enabled true \
  --v3-signing-enabled true \
  --ks "$KS" --ks-key-alias "$KS_ALIAS" \
  --ks-pass "pass:$KS_PASS" --key-pass "pass:$KS_PASS" \
  --out "$RELEASE/AtlasCollector.apk" \
  "$OUT/aligned.apk"

"$JAVA" -jar "$APKSIGNER_JAR" verify --verbose "$RELEASE/AtlasCollector.apk"

# ---- 8. verification: aapt2 badging + dexdump + ZERO-ROOT audit + sha256 ----
echo "== [8/8] aapt2 badging, dexdump & zero-root audit"
"$AAPT2" dump badging "$RELEASE/AtlasCollector.apk" > "$OUT/badging.txt" || true
grep -E "package:|application-label|application-icon|sdkVersion|targetSdkVersion|launchable-activity|uses-permission" \
  "$OUT/badging.txt" || true

"$PY" - "$RELEASE/AtlasCollector.apk" "$OUT/dex_check" <<'PYEOF'
import sys, zipfile, os
apk, dest = sys.argv[1], sys.argv[2]
os.makedirs(dest, exist_ok=True)
with zipfile.ZipFile(apk) as z:
    z.extract("classes.dex", dest)
print("classes.dex size:", os.path.getsize(os.path.join(dest, "classes.dex")), "bytes")
PYEOF

"$DEXDUMP" "$OUT/dex_check/classes.dex" > "$OUT/dexdump.txt"
grep "Class descriptor" "$OUT/dexdump.txt" | sed "s/.*'\(.*\)'.*/\1/" > "$OUT/dex_classes.txt"

REQUIRED_CLASSES=(
  "Lio/github/rtzhang/atlascollector/ui/MainActivity;"
  "Lio/github/rtzhang/atlascollector/ui/CaptureSheetActivity;"
  "Lio/github/rtzhang/atlascollector/ui/AtlasTheme;"
  "Lio/github/rtzhang/atlascollector/service/AtlasAccessibilityService;"
  "Lio/github/rtzhang/atlascollector/service/FloatingCapsuleController;"
  "Lio/github/rtzhang/atlascollector/service/PermissionHelper;"
  "Lio/github/rtzhang/atlascollector/data/EntryStore;"
  "Lio/github/rtzhang/atlascollector/data/ExportManager;"
  "Lio/github/rtzhang/atlascollector/data/ExportFileProvider;"
  "Lio/github/rtzhang/atlascollector/model/CollectedEntry;"
  "Lio/github/rtzhang/atlascollector/model/ForegroundSnapshot;"
)

for cls in "${REQUIRED_CLASSES[@]}"; do
  if grep -q "^${cls}$" "$OUT/dex_classes.txt"; then
    echo "  OK   class in dex: $cls"
  else
    echo "  FAIL missing class: $cls" >&2
    exit 1
  fi
done

# Hard constraint: ZERO root / ZERO su / ZERO shell calls in app source or dex
if grep -rnE "Runtime\.getRuntime\(\)|ProcessBuilder|\"su\"|/system/bin/sh|/system/xbin/su|XposedBridge" "$APP_SRC/java"; then
  echo "  FAIL forbidden root/shell reference found in Java source!" >&2
  exit 1
else
  echo "  OK   zero-root source audit passed (0 su/shell/ProcessBuilder/Runtime.exec hits)"
fi

if grep -qE "Ljava/lang/ProcessBuilder;|Ljava/lang/Runtime;->exec" "$OUT/dexdump.txt"; then
  echo "  FAIL forbidden ProcessBuilder/Runtime.exec found in classes.dex!" >&2
  exit 1
else
  echo "  OK   zero-root dex audit passed (0 ProcessBuilder/Runtime.exec hits)"
fi

SHA=$(sha256sum "$RELEASE/AtlasCollector.apk" | awk '{print $1}')
echo "$SHA  AtlasCollector.apk" > "$RELEASE/AtlasCollector.apk.sha256"
echo "  APK   : $RELEASE/AtlasCollector.apk"
echo "  SHA256: $SHA"
echo "== build complete =="
