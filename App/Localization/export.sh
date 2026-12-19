#!/bin/zsh
# Collects every string the iPhone and Watch apps show, in English, as the source for the translations:
#
#   App/Localization/export.sh
#
# Writes App/Localization/source/ui.json (found by the compiler through xcodebuild -exportLocalizations),
# then lists what each language is still missing. Add those to App/Localization/translations/<lang>/ and run
# `python3 -I App/Localization/l10n.py build`.
set -euo pipefail
cd "$(dirname "$0")/.."
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

echo "Exporting interface strings…"
xcodebuild -exportLocalizations -project MPVRemote.xcodeproj -scheme MPVRemote \
  -localizationPath "$work/export" -exportLanguage en -derivedDataPath "$work/dd" -quiet
python3 -I Localization/l10n.py source "$work/dd"
python3 -I Localization/l10n.py missing
