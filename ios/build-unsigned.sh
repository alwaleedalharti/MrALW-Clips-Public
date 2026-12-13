#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
command -v xcodegen >/dev/null || { echo 'Install XcodeGen on the macOS runner first.'; exit 1; }
xcodegen generate
xcodebuild -project MrALWClip.xcodeproj -scheme MrALWClip \
  -configuration Release -sdk iphoneos -destination 'generic/platform=iOS' \
  -derivedDataPath build CODE_SIGNING_ALLOWED=NO CODE_SIGNING_REQUIRED=NO build
mkdir -p build/package/Payload
cp -R build/Build/Products/Release-iphoneos/MrALWClip.app build/package/Payload/
cd build/package
zip -qry ../MrALWClip-unsigned.ipa Payload
echo 'Built unsigned IPA. Requires compatible signing before installation.'
