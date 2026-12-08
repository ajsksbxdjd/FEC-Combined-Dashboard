#!/bin/sh
# Combine the Apple Silicon and Intel builds into ONE "FEC Combined.app" that
# runs natively on every Mac, and put it in a .dmg.
#
#   installer/make_universal_mac.sh ARM64.app X86_64.app OUT_DIR
#
# The two builds can't be merged file by file (their Python libraries differ),
# so the universal app carries both and a small launcher starts the one that
# matches the Mac's chip:
#   FEC Combined.app/Contents/MacOS/FEC Combined            the launcher (this script's output)
#   FEC Combined.app/Contents/Resources/arm64/FEC Combined.app
#   FEC Combined.app/Contents/Resources/x86_64/FEC Combined.app
set -eu
ARM="$1"; X86="$2"; OUT="$3"
APP="$OUT/FEC Combined.app"
rm -rf "$APP"; mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources/arm64" "$APP/Contents/Resources/x86_64"
ditto "$ARM" "$APP/Contents/Resources/arm64/FEC Combined.app"
ditto "$X86" "$APP/Contents/Resources/x86_64/FEC Combined.app"
cp "$ARM/Contents/Resources/icon.icns" "$APP/Contents/Resources/icon.icns" 2>/dev/null \
  || cp "$(dirname "$0")/../backend/assets/icon.icns" "$APP/Contents/Resources/icon.icns"

# The launcher is a small program built for both chips (installer/mac_launcher.c).
# It can't be a shell script: macOS can't tell which chip a script is for, so
# Apple Silicon Macs without Rosetta ask to install Rosetta first.
LAUNCHER="$APP/Contents/MacOS/FEC Combined"
clang -O2 -arch arm64 -arch x86_64 -mmacosx-version-min=11.0 -o "$LAUNCHER" "$(dirname "$0")/mac_launcher.c"
ARCHS=$(lipo -archs "$LAUNCHER")
case "$ARCHS" in *arm64*x86_64*|*x86_64*arm64*) echo "launcher built for: $ARCHS" ;;
  *) echo "launcher is not universal: $ARCHS"; exit 1 ;; esac

VERSION=$(/usr/libexec/PlistBuddy -c "Print :CFBundleShortVersionString" "$ARM/Contents/Info.plist" 2>/dev/null || echo 1.0.0)
cat > "$APP/Contents/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>FEC Combined</string>
  <key>CFBundleDisplayName</key><string>FEC Combined</string>
  <key>CFBundleIdentifier</key><string>org.fec.combined.universal</string>
  <key>CFBundleExecutable</key><string>FEC Combined</string>
  <key>CFBundleIconFile</key><string>icon.icns</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>$VERSION</string>
  <key>CFBundleVersion</key><string>$VERSION</string>
  <key>LSMinimumSystemVersion</key><string>11.0</string>
  <key>NSHighResolutionCapable</key><true/>
</dict></plist>
EOF

# Not signed with an Apple Developer ID (that needs a paid account), so sign
# "ad hoc": Macs then allow it after the one-time "Open Anyway" step.
codesign --force --deep --sign - "$APP"

DMG_DIR="$OUT/dmg"; rm -rf "$DMG_DIR"; mkdir -p "$DMG_DIR"
ditto "$APP" "$DMG_DIR/FEC Combined.app"
ln -s /Applications "$DMG_DIR/Applications"
hdiutil create -volname "FEC Combined" -srcfolder "$DMG_DIR" -ov -format UDZO "$OUT/FEC-Combined-Mac.dmg"
rm -rf "$DMG_DIR"
echo "built $OUT/FEC-Combined-Mac.dmg"
