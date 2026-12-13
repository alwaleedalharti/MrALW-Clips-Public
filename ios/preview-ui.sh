#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
xcodebuild -project MrALWClip.xcodeproj -scheme MrALWClip -configuration Debug \
  -sdk iphonesimulator -destination 'generic/platform=iOS Simulator' -derivedDataPath build/simulator \
  CODE_SIGNING_ALLOWED=NO build > build/simulator-build.log 2>&1 || { tail -100 build/simulator-build.log; exit 1; }
SIM=$(xcrun simctl list devices available -j | python3 -c 'import json,sys; a=[(runtime,d) for runtime,ds in json.load(sys.stdin)["devices"].items() if "iOS-26-2" in runtime for d in ds if "iPhone" in d["name"]]; a.sort(key=lambda pair: ("SE" not in pair[1]["name"], pair[1]["name"])); assert a, "iOS 26.2 iPhone simulator is required"; print(a[0][1]["udid"])')
xcrun simctl list devices available | sed -n '/iOS 26.2/,/iOS /p'
printf 'UI verification uses iOS 26.2, device %s\n' "$SIM"
xcrun simctl boot "$SIM"
xcrun simctl bootstatus "$SIM" -b
trap 'xcrun simctl shutdown "$SIM" >/dev/null 2>&1 || true' EXIT
xcrun simctl install "$SIM" build/simulator/Build/Products/Debug-iphonesimulator/MrALWClip.app
mkdir -p build/previews
xcrun simctl ui "$SIM" appearance dark
xcrun simctl launch "$SIM" com.mralw.clip --ui-preview
sleep 2
xcrun simctl io "$SIM" screenshot build/previews/ios-dark.png
xcrun simctl terminate "$SIM" com.mralw.clip
xcrun simctl ui "$SIM" appearance light
xcrun simctl launch "$SIM" com.mralw.clip --ui-preview
sleep 2
xcrun simctl io "$SIM" screenshot build/previews/ios-light.png
xcrun simctl terminate "$SIM" com.mralw.clip
xcrun simctl launch "$SIM" com.mralw.clip --ui-preview --ui-settings --ui-large
sleep 2
xcrun simctl io "$SIM" screenshot build/previews/ios-large-text.png
xcrun simctl terminate "$SIM" com.mralw.clip
xcrun simctl launch "$SIM" com.mralw.clip --ui-preview --ui-large --ui-reduced
sleep 2
xcrun simctl io "$SIM" screenshot build/previews/ios-large-reduced.png
xcrun simctl terminate "$SIM" com.mralw.clip
xcodebuild -project MrALWClip.xcodeproj -scheme MrALWClip -configuration Debug \
  -destination "platform=iOS Simulator,id=$SIM" -derivedDataPath build/simulator \
  -resultBundlePath build/InteractionTests.xcresult -parallel-testing-enabled NO \
  CODE_SIGNING_ALLOWED=NO test > build/ui-tests.log 2>&1 || {
  python3 -c 'from pathlib import Path; print("\n".join(line for line in Path("build/ui-tests.log").read_text().splitlines() if "error:" in line or ("Test Case" in line and "failed" in line) or "History target:" in line))'
  tail -160 build/ui-tests.log; exit 1;
}
tail -30 build/ui-tests.log
