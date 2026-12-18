#!/usr/bin/env python3
"""MPV Remote's translations: source strings, checks and the String Catalogs.
Adapted from Headroom's pipeline (same layout and commands).

    python3 -I App/Localization/l10n.py source <derived-data>   # called by export.sh
    python3 -I App/Localization/l10n.py missing [lang …]        # what each language still needs
    python3 -I App/Localization/l10n.py check [lang …]          # placeholders, plural forms, gaps
    python3 -I App/Localization/l10n.py build                   # rewrite the .xcstrings

Layout (all under App/Localization/):
    source/ui.json                      every interface string the compiler found, iPhone and Watch
    source/infoplist.json               Info.plist strings shown to people (iPhone only)
    translations/<lang>/ui.json         {key: text} or {key: {"one": …, "other": …}}
    translations/<lang>/infoplist.json  {Info.plist key: text}

A language ships once it has a folder under translations/. The catalogs are generated from these; edit the
JSON, not the catalogs:
    App/Common/Localizable.xcstrings    one catalog for both apps (Common is in both targets)
    App/MPVRemote/InfoPlist.xcstrings   the Local Network prompt
"""
from __future__ import annotations

import glob
import json
import os
import re
import sys
from collections import Counter

APP = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
HERE = os.path.join(APP, "Localization")
SOURCE = os.path.join(HERE, "source")
TRANSLATIONS = os.path.join(HERE, "translations")
CATALOGS = {"ui": os.path.join(APP, "Common", "Localizable.xcstrings"),
            "infoplist": os.path.join(APP, "MPVRemote", "InfoPlist.xcstrings")}
TARGETS = ("MPVRemote", "MPVRemoteWatch")

# .lproj codes: Headroom's 26 (English plus these 25). Only those with a folder under translations/ ship.
ALL_LANGUAGES = [
    "ar", "da", "de", "es", "fr", "he", "hi", "id", "it", "ja", "ko", "ms", "nb", "nl", "pl",
    "pt-BR", "ro", "ru", "sv", "th", "tr", "uk", "vi", "zh-Hans", "zh-Hant",
]
LANGUAGES = [l for l in ALL_LANGUAGES if os.path.isdir(os.path.join(TRANSLATIONS, l))]

# Keys that are the same in every language: an example address, the blank line under the pairing code
# boxes and the hidden code field's empty placeholder. Marked shouldTranslate false.
NOT_TRANSLATED = {"192.168.1.20", " ", ""}

# CLDR plural categories each language may use. "other" is always required.
PLURALS = {
    "en": {"one", "other"},
    "ar": {"zero", "one", "two", "few", "many", "other"},
    "he": {"one", "two", "other"},
    "ru": {"one", "few", "many", "other"}, "uk": {"one", "few", "many", "other"},
    "pl": {"one", "few", "many", "other"}, "ro": {"one", "few", "other"},
    "fr": {"one", "many", "other"}, "es": {"one", "many", "other"}, "it": {"one", "many", "other"},
    "pt-BR": {"one", "many", "other"},
    "de": {"one", "other"}, "nl": {"one", "other"}, "sv": {"one", "other"}, "da": {"one", "other"},
    "nb": {"one", "other"}, "hi": {"one", "other"}, "tr": {"one", "other"},
    "ja": {"other"}, "ko": {"other"}, "zh-Hans": {"other"}, "zh-Hant": {"other"},
    "id": {"other"}, "ms": {"other"}, "th": {"other"}, "vi": {"other"},
}
ONE_NOT_ONLY_1 = {"ru", "uk", "fr", "pt-BR", "hi"}

PLACEHOLDER = re.compile(
    r"%(?:(\d+)\$)?[-+ 0#']*\d*(?:\.\d+)?(hh|h|ll|l|q|z|t|j|L)?([@dDiuUxXoOfFeEgGcCsSaAp%])"
)


def load(path, default=None):
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2, sort_keys=isinstance(data, dict))
        f.write("\n")


def placeholders(text):
    """The argument types a format string takes, in argument order."""
    found, position = {}, 0
    for match in PLACEHOLDER.finditer(text):
        index, _, conversion = match.groups()
        if conversion == "%":
            continue
        kind = ("object" if conversion == "@" else "number" if conversion in "fFeEgGaA"
                else "integer" if conversion in "dDiuUxXoOcC" else conversion)
        if index:
            found[int(index)] = kind
        else:
            position += 1
            found[position] = kind
    return [found[i] for i in sorted(found)]


def is_plural_key(key):
    return placeholders(key) == ["integer"]


# MARK: - source

def command_source(derived_data):
    """Collects the interface strings from the compiler's .stringsdata files, for both apps."""
    files = []
    for target in TARGETS:
        files += glob.glob(os.path.join(derived_data, "Build", "Intermediates.noindex", "MPVRemote.build", "*",
                                        f"{target}.build", "Objects-normal", "*", "*.stringsdata"))
    if not files:
        sys.exit(f"No extracted strings for {TARGETS} under {derived_data}")
    strings = {}
    for path in files:
        data = load(path)
        source = os.path.relpath(data.get("source", ""), APP)
        for table, entries in data.get("tables", {}).items():
            if table != "Localizable":
                print(f"note: {source} uses table {table}; only Localizable is translated", file=sys.stderr)
                continue
            for entry in entries:
                key = entry["key"]
                item = strings.setdefault(key, {"key": key, "comment": "", "where": []})
                if entry.get("comment") and not item["comment"]:
                    item["comment"] = entry["comment"]
                line = entry.get("location", {}).get("startingLine")
                where = f"{source}:{line}" if line else source
                if where not in item["where"]:
                    item["where"].append(where)
    for item in strings.values():
        item["where"].sort()
    ordered = sorted(strings.values(), key=lambda s: (s["where"][0] if s["where"] else "", s["key"]))
    save(os.path.join(SOURCE, "ui.json"), ordered)
    print(f"{len(ordered)} interface strings → App/Localization/source/ui.json")


# MARK: - translations

def translations(lang, part):
    merged = {}
    if lang == "en" and part == "infoplist":
        # Info.plist keys are identifiers, not English text: without this the catalog has no English entry and
        # the key itself would ship as the English prompt.
        merged.update(load(os.path.join(SOURCE, "infoplist.json"), {}))
    for path in sorted(glob.glob(os.path.join(TRANSLATIONS, lang, f"{part}*.json"))):
        merged.update(load(path, {}))
    return merged


def source_keys():
    ui = [s["key"] for s in load(os.path.join(SOURCE, "ui.json"), [])]
    infoplist = list(load(os.path.join(SOURCE, "infoplist.json"), {}).keys())
    return {"ui": ui, "infoplist": infoplist}


def needs_translation(part, key):
    return not (part == "ui" and key in NOT_TRANSLATED)


def command_missing(langs, verbose=True):
    keys = source_keys()
    total = 0
    for lang in langs or LANGUAGES:
        gaps = {part: [k for k in keys[part] if needs_translation(part, k) and k not in translations(lang, part)]
                for part in keys}
        count = sum(len(v) for v in gaps.values())
        total += count
        print(f"{lang:8} {count:5} missing" + "".join(f"  {part} {len(v)}" for part, v in gaps.items() if v))
        if langs and verbose:
            for part, missing in gaps.items():
                for key in missing:
                    print(f"    [{part}] {key}")
    return total


def problems_in(lang, key, value):
    """Why a translation can't ship, if it can't."""
    expected = placeholders(key) if not key.startswith("NS") else []
    forms = value if isinstance(value, dict) else {"other": value}
    if isinstance(value, dict):
        if not is_plural_key(key):
            return ["plural forms on a key without exactly one integer placeholder"]
        allowed = PLURALS.get(lang, {"one", "other"})
        if "other" not in forms:
            return ["plural forms without \"other\""]
        extra = set(forms) - allowed
        if extra:
            return [f"plural forms {sorted(extra)} aren't used in {lang}"]
    issues = []
    for form, text in forms.items():
        if not isinstance(text, str) or not text.strip():
            issues.append(f"{form}: empty")
            continue
        got = placeholders(text)
        if isinstance(value, dict) and form in {"zero", "one", "two"} and got == []:
            if form == "one" and lang in ONE_NOT_ONLY_1:
                issues.append(f"one: in {lang} it also covers other numbers, so keep the placeholder")
            continue
        if Counter(got) != Counter(expected) or (got != expected and not re.search(r"%\d+\$", text)):
            issues.append(f"{form}: placeholders {got} don't match {expected}")
    return issues


def command_check(langs=()):
    keys = source_keys()
    failures = 0
    for lang in (list(langs) or ["en"] + LANGUAGES):
        for part in keys:
            table = translations(lang, part)
            known = set(keys[part])
            for key, value in table.items():
                if key not in known:
                    print(f"{lang} [{part}] unused: {key!r}")
                    continue
                for issue in problems_in(lang, key, value):
                    failures += 1
                    print(f"{lang} [{part}] {key!r}: {issue}")
    for lang in (list(langs) or ["en"] + LANGUAGES):
        table = translations(lang, "infoplist")
        for key in keys["infoplist"]:
            text = table.get(key)
            if isinstance(text, str) and text.strip() and text.strip() != key:
                continue
            failures += 1
            print(f"{lang} [infoplist] {key!r}: no real text (would ship {text or key!r})")
    targets = [l for l in langs if l != "en"]
    missing = command_missing(targets, verbose=False) if failures == 0 and (targets or not langs) else 0
    if failures or missing:
        sys.exit(f"{failures} problems, {missing} missing translations")
    print("All translations present and well-formed.")


# MARK: - build

def unit(text):
    return {"stringUnit": {"state": "translated", "value": text}}


def localization(value):
    if isinstance(value, dict):
        return {"variations": {"plural": {form: unit(text) for form, text in value.items()}}}
    return unit(value)


def catalog(keys, part, comments=None, manual=False):
    strings = {}
    for key in keys:
        entry = {}
        if comments and comments.get(key):
            entry["comment"] = comments[key]
        if manual:
            entry["extractionState"] = "manual"
        if not needs_translation(part, key):
            entry["shouldTranslate"] = False
            strings[key] = entry
            continue
        localizations = {}
        for lang in ["en"] + LANGUAGES:
            value = translations(lang, part).get(key)
            if value is None or (lang != "en" and problems_in(lang, key, value)):
                continue
            localizations[lang] = localization(value)
        if localizations:
            entry["localizations"] = dict(sorted(localizations.items()))
        strings[key] = entry
    return {"sourceLanguage": "en", "strings": dict(sorted(strings.items())), "version": "1.0"}


def write_catalog(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2, separators=(",", " : "))
        f.write("\n")
    translated = sum(len(s.get("localizations", {})) for s in data["strings"].values())
    print(f"{os.path.relpath(path, APP)}: {len(data['strings'])} strings, {translated} localizations")


def command_build():
    ui = load(os.path.join(SOURCE, "ui.json"), [])
    comments = {s["key"]: s.get("comment", "") for s in ui}
    keys = source_keys()
    write_catalog(CATALOGS["ui"], catalog(keys["ui"], "ui", comments))
    write_catalog(CATALOGS["infoplist"], catalog(keys["infoplist"], "infoplist", manual=True))


def main(argv):
    if len(argv) < 2:
        sys.exit(__doc__)
    command, rest = argv[1], argv[2:]
    if command == "source":
        command_source(rest[0])
    elif command == "missing":
        command_missing(rest)
    elif command == "check":
        command_check(rest)
    elif command == "build":
        command_build()
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv)
