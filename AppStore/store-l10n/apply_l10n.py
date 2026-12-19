#!/usr/bin/env python3
"""Localized App Store text for MPV Player Remote (App Store Connect app 6823685362), from locales.json.

    python3 -I AppStore/store-l10n/apply_l10n.py check
    python3 -I AppStore/store-l10n/apply_l10n.py status
    python3 -I AppStore/store-l10n/apply_l10n.py apply --version 1.5 [--locales en-US,en-GB,...] [--name-suffix]
                                                        [--send]

Written 2026-11-24 for 1.4 (proposal.md, baseline-2026-11-24.md: 14 locales). Extended 2026-12-18 for 1.5, when the
app itself was translated into 26 languages (App/Localization): 18 more locales, and the "screens are in English"
lines are gone.

- check: offline. Apple's limits counted in characters (name and subtitle 30, keywords 100, promotional text 170,
  description and What's New 4000), NFC, keyword rules (comma-separated, no spaces next to commas, no empty entry,
  no word twice, no word already in the name or subtitle), no Apple product name in a name or subtitle, no price
  word in a name, subtitle, keywords or promotional text, no other app's name in a name, subtitle or keywords,
  no Apple product name in the promotional text of the locales added for 1.5 (the 1.4 ones keep theirs), no
  "screens are in English" line left anywhere, every description names the app's Enter Address Manually and Try
  the Demo buttons as the app shows them in that language (App/Localization/translations), and no keyword repeated
  across localizations that one storefront searches together (Apple adds their fields up).
- status: GETs only. The iOS versions and app infos, which of them can be edited now, and which of these locales
  each one has.
- apply: a dry run unless --send. Needs --version (an existing iOS version in an editable state; this script never
  creates a version and never submits anything). Refuses while that version isn't editable or there isn't exactly
  one app info that isn't live. Then:
    1. app info: PATCH the locales it has (en-US gets its subtitle); POST the new ones with name, subtitle and the
       en-US privacy policy URL. If App Store Connect refuses a POST with HTTP 409 (an app info in review does that),
       that locale goes "version-first": step 2 creates its version localization, Apple then adds the locale to the
       app info with en-US's name, and step 3 PATCHes the name and subtitle on.
    2. version: PATCH the locales it has, read again after step 1 (App Store Connect adds an empty version
       localization for each locale step 1 adds to the app info); POST the new ones (description, keywords,
       promotional text, What's New, support URL). A new version starts with an empty promotional text, so it is
       always written. A version localization without a support URL (the empty ones of step 1) gets en-US's.
    3. app info again, for the version-first locales.
    Every write is read back and compared; the states of all versions and app infos are printed at the end to show
    nothing else moved.
  --locales limits it to the locales the user approved (en-US is never added unless listed).
  --name-suffix uses a locale's "nameWithSuffix" (proposal.md, optional names) instead of "MPV Player Remote".

Calls the API only through ~/.appstoreconnect/asc.py. The text is Claude's and not checked by a native speaker.
"""
import json, os, re, subprocess, sys, tempfile, unicodedata

APP = "6823685362"
HERE = os.path.dirname(os.path.abspath(__file__))
APP_STRINGS = os.path.join(HERE, "..", "..", "App", "Localization", "translations")
ASC = os.path.expanduser("~/.appstoreconnect/asc.py")
TEXT = os.path.join(HERE, "locales.json")
BRAND = "MPV Player Remote"
EDITABLE = {"PREPARE_FOR_SUBMISSION", "DEVELOPER_REJECTED", "REJECTED", "METADATA_REJECTED", "INVALID_BINARY"}
LIVE_INFO = {"READY_FOR_DISTRIBUTION"}
INFO_FIELDS = ("name", "subtitle")
VERSION_FIELDS = ("description", "keywords", "promotionalText", "whatsNew")
LIMITS = {"name": 30, "subtitle": 30, "keywords": 100, "promotionalText": 170, "description": 4000,
          "whatsNew": 4000}
ENGLISH = {"en-US", "en-GB", "en-CA", "en-AU"}
# Apple product names: 5.2.5 rejections (Cingle Mac, MPV Tiger) for these in a name or subtitle.
APPLE_PRODUCTS = {"apple", "iphone", "ipad", "ipados", "ios", "mac", "macs", "macos", "macbook", "imac", "watch",
                  "watchos", "tvos", "siri", "airplay", "airpods", "homepod", "facetime", "icloud", "アップル",
                  "アイフォン", "マック", "애플", "아이폰", "맥", "맥북", "苹果", "蘋果", "айфон", "айфона", "макбук", "мак",
                  "आईफोन", "मैक", "آيفون", "ايفون", "ماك", "ไอโฟน", "אייפון", "מק"}
# Other apps (2.3.7): never in a name, subtitle or keywords.
OTHER_APPS = {"iina", "vlc", "infuse", "outplayer", "plex", "kodi", "jellyfin", "emby", "elmedia", "movist",
              "potplayer", "mplayer", "nplayer", "remotemouse", "unified"}
# Price words: never in a name, subtitle, keywords or promotional text (2.3.7). The description may state the price.
# (Headroom's list, Scripts/store_l10n.py, added 2026-12-18.) "free up" isn't a price: English "free" counts only when
# "up" doesn't follow. PRICE_STEMS count in any ending (бесплатная, gratuitamente, darmowe, purchases…).
PRICE_WORDS = ("nothing to buy", "price", "discount", "gratis", "gratuit", "gratuite", "gratuito", "gratuita", "grátis",
               "kostenlos", "umsonst", "бесплатно", "безкоштовно", "ücretsiz", "bedava", "fiyat", "無料", "タダ", "免费",
               "免費", "무료", "مجاني", "مجانا", "مجانية", "मुफ्त", "मुफ़्त", "फ्री", "percuma", "ฟรี", "miễn phí",
               "gratuită", "za darmo", "חינם", "prix", "precio", "preço", "preis", "prezzo", "prijs", "cena", "цена",
               "ціна", "سعر", "कीमत", "価格", "가격", "价格", "價格", "harga", "ราคา", "giá", "pris", "preț", "sale",
               "cheap", "$", "€", "£", "¥", "₹", "₩", "₺", "₽", "₴", "zł")
PRICE_STEMS = ("бесплатн", "безкоштовн", "gratuit", "darmow", "bezpłatn", "kostenl", "kostnadsfri", "ücretsiz",
               "percuma", "gratisan", "purchas", "trial")
NO_SPACE_SCRIPT = re.compile(r"[฀-๿぀-ヿ㐀-鿿가-힯豈-﫿]")
# Arabic vowel marks and tatweel: «مجانًا» is «مجانا» to a reader, and to search.
ARABIC_MARKS = re.compile("[\u0640\u064B-\u0652\u0670]")
# Locales added for 1.5: their promotional text names no Apple product either (the 1.4 ones, already live, do).
ADDED_FOR_1_5 = {"ar-SA", "da", "en-AU", "es-ES", "he", "hi", "id", "it", "ms", "nl-NL", "no", "pl", "pt-PT", "ro",
                 "sv", "th", "uk", "vi"}
# The app's language for each store locale (App/Localization/translations; English is the source).
APP_LANGUAGE = {"ar-SA": "ar", "de-DE": "de", "es-ES": "es", "es-MX": "es", "fr-FR": "fr", "fr-CA": "fr",
                "nl-NL": "nl", "no": "nb", "pt-PT": "pt-BR"}
# The buttons the descriptions tell people to tap, by their English keys in the app.
BUTTONS = ("Enter Address Manually", "Try the Demo")
# Until 1.5 the app was English-only and these closed the descriptions; now none may be left.
ENGLISH_SCREENS = {
    "es-MX": "Las pantallas de la app están en inglés.",
    "pt-BR": "As telas do app estão em inglês.",
    "de-DE": "Die Oberfläche der App ist auf Englisch.",
    "fr-FR": "Les écrans de l’app sont en anglais.",
    "fr-CA": "Les écrans de l’app sont en anglais.",
    "ru": "Интерфейс приложения на английском языке.",
    "tr": "Uygulamanın ekranları İngilizcedir.",
    "ja": "アプリの画面は英語です。",
    "ko": "앱 화면은 영어로 되어 있습니다.",
    "zh-Hans": "App 界面为英文。",
    "zh-Hant": "App 介面為英文。",
}
# Storefronts and the English localization each searches next to its own (Apple's "App Store localizations" table;
# only the locales this app has; the 1.5 ones from Headroom's SHARED_STOREFRONTS). A local keyword that repeats a word
# of that English localization (its keywords, name or subtitle) is a wasted slot there, since Apple adds the fields
# up. Duplicates between two local languages (es-MX and pt-BR both searched in the US, say) are allowed: each one's
# home store needs it. en-AU is "local" in Australia, next to en-GB.
STOREFRONTS = {
    "United States": ("en-US", ["es-MX", "fr-FR", "pt-BR", "ru", "ko", "zh-Hans", "zh-Hant", "ar-SA", "vi"]),
    "Japan": ("en-US", ["ja"]),
    "Türkiye": ("en-GB", ["tr"]),
    "Mexico and Latin America": ("en-GB", ["es-MX"]),
    "Brazil": ("en-GB", ["pt-BR"]),
    "Korea": ("en-GB", ["ko"]),
    "China mainland and Singapore": ("en-GB", ["zh-Hans"]),
    "Taiwan, Hong Kong, Macau": ("en-GB", ["zh-Hant"]),
    "Russia and Ukraine": ("en-GB", ["ru", "uk"]),
    "Switzerland": ("en-GB", ["de-DE", "fr-FR", "it"]),
    "Canada": ("en-CA", ["fr-CA"]),
    "Australia": ("en-GB", ["en-AU"]),
    "Spain": ("en-GB", ["es-ES"]),
    "Portugal": ("en-GB", ["pt-PT"]),
    "Belgium": ("en-GB", ["nl-NL", "fr-FR"]),
    "Germany and Austria": ("en-GB", ["de-DE"]),
    "France": ("en-GB", ["fr-FR"]),
    "Italy": ("en-GB", ["it"]),
    "Netherlands": ("en-GB", ["nl-NL"]),
    "Sweden": ("en-GB", ["sv"]),
    "Denmark": ("en-GB", ["da"]),
    "Norway": ("en-GB", ["no"]),
    "Poland": ("en-GB", ["pl"]),
    "Romania": ("en-GB", ["ro"]),
    "Arabic storefronts": ("en-GB", ["ar-SA"]),
    "Israel": ("en-GB", ["he"]),
    "India": ("en-GB", ["hi"]),
    "Indonesia": ("en-GB", ["id"]),
    "Malaysia": ("en-GB", ["ms"]),
    "Thailand": ("en-GB", ["th"]),
    "Vietnam": ("en-GB", ["vi"]),
}
CJK = re.compile(r"[぀-ヿ㐀-鿿가-힯]")

DRY = "--send" not in sys.argv


def arg(flag):
    return sys.argv[sys.argv.index(flag) + 1] if flag in sys.argv and sys.argv.index(flag) + 1 < len(sys.argv) else None


def fold(word):
    return "".join(c for c in unicodedata.normalize("NFD", word.lower()) if not unicodedata.combining(c))


def words(text):
    return {fold(w) for w in re.findall(r"[^\W_]+", text)}


def in_title(keyword, title):
    """A keyword is wasted if Apple already has it from the name or subtitle."""
    k = fold(keyword)
    return k in words(title) or (bool(CJK.search(keyword)) and k in fold(title))


def price_words(text):
    t = ARABIC_MARKS.sub("", text.casefold())
    hits = [p for p in PRICE_WORDS
            if (p in t if (not re.match(r"\w", p) or NO_SPACE_SCRIPT.search(p))
                else re.search(rf"(?<![^\W_]){re.escape(p)}(?![^\W_])", t))]
    if re.search(r"\bfree\b(?!\s+up)", t):
        hits.append("free")
    hits += [m.group(0) for stem in PRICE_STEMS for m in re.finditer(rf"(?<![^\W_]){re.escape(stem)}\w*", t)]
    return sorted(set(hits))


def apple_products(text):
    return sorted((words(text) & APPLE_PRODUCTS) | {p for p in APPLE_PRODUCTS if NO_SPACE_SCRIPT.search(p) and p in text})


def app_buttons(loc):
    """The app's own labels for BUTTONS in the language it shows to this locale's users."""
    lang = APP_LANGUAGE.get(loc, loc)
    if lang.startswith("en"):
        return list(BUTTONS)
    with open(os.path.join(APP_STRINGS, lang, "ui.json"), encoding="utf-8") as f:
        ui = json.load(f)
    return [ui[b] for b in BUTTONS]


def load():
    with open(TEXT, encoding="utf-8") as f:
        data = json.load(f)
    return {k: v for k, v in data.items() if not k.startswith("_")}


def name_of(f, suffix):
    return f["appInfo"].get("nameWithSuffix") if suffix and f["appInfo"].get("nameWithSuffix") else f["appInfo"]["name"]


def texts():
    t = load()
    problems = []
    for loc, f in t.items():
        info, ver = f["appInfo"], f["version"]
        for part, fields in (("appInfo", info), ("version", ver)):
            for k, v in fields.items():
                if not isinstance(v, str):
                    continue
                lim = LIMITS.get("name" if k == "nameWithSuffix" else k)
                if lim and len(v) > lim:
                    problems.append(f"{loc} {k}: {len(v)} > {lim} characters")
                if not unicodedata.is_normalized("NFC", v):
                    problems.append(f"{loc} {k}: not NFC")
                if v != v.strip():
                    problems.append(f"{loc} {k}: leading or trailing space")
        missing = [k for k in VERSION_FIELDS if not ver.get(k)] + [k for k in INFO_FIELDS if not info.get(k)]
        if missing:
            problems.append(f"{loc}: empty {missing}")
        if info["name"] != BRAND:
            problems.append(f"{loc} name is {info['name']!r}, not {BRAND!r} (suffixes go in nameWithSuffix)")
        if info.get("nameWithSuffix") and not info["nameWithSuffix"].startswith(BRAND + ":"):
            problems.append(f"{loc} nameWithSuffix doesn't start with '{BRAND}:'")
        for k in ("name", "nameWithSuffix", "subtitle"):
            v = info.get(k) or ""
            if apple_products(v):
                problems.append(f"{loc} {k} names an Apple product: {apple_products(v)}")
            if price_words(v):
                problems.append(f"{loc} {k} has a price word: {price_words(v)}")
            if words(v) & OTHER_APPS:
                problems.append(f"{loc} {k} names another app: {sorted(words(v) & OTHER_APPS)}")
        for k in ("keywords", "promotionalText"):
            if price_words(ver[k]):
                problems.append(f"{loc} {k} has a price word: {price_words(ver[k])}")
        if loc in ADDED_FOR_1_5 and apple_products(ver["promotionalText"]):
            problems.append(f"{loc} promotionalText names an Apple product: {apple_products(ver['promotionalText'])}")
        kw = ver["keywords"].split(",")
        if "" in kw or any(w != w.strip() for w in kw):
            problems.append(f"{loc} keywords: a space next to a comma, or an empty entry")
        folded = [fold(w) for w in kw]
        if len(folded) != len(set(folded)):
            problems.append(f"{loc} keywords: a word twice: {sorted({w for w in folded if folded.count(w) > 1})}")
        if {fold(w) for w in kw} & OTHER_APPS:
            problems.append(f"{loc} keywords name another app")
        for title in {info["name"] + " " + info["subtitle"],
                      (info.get("nameWithSuffix") or info["name"]) + " " + info["subtitle"]}:
            clash = [w for w in kw if in_title(w, title)]
            if clash:
                problems.append(f"{loc} keywords already in the name or subtitle: {clash}")
        for k in VERSION_FIELDS:
            left = [line for line in ENGLISH_SCREENS.values() if line in ver[k]]
            if left:
                problems.append(f"{loc} {k} still says the app is in English: {left}")
        missing = [b for b in app_buttons(loc) if b not in ver["description"]]
        if missing:
            problems.append(f"{loc} description doesn't name the app's buttons as the app shows them: {missing}")
        if loc not in ENGLISH and any(b in ver["description"] for b in BUTTONS):
            problems.append(f"{loc} description names a button in English")
    for store, (base, others) in STOREFRONTS.items():
        if base not in t:
            continue
        b = t[base]
        taken = words(b["appInfo"]["name"] + " " + b["appInfo"]["subtitle"]) | {
            fold(w) for w in b["version"]["keywords"].split(",")}
        for loc in others:
            if loc in t:
                dup = [w for w in t[loc]["version"]["keywords"].split(",") if fold(w) in taken]
                if dup:
                    problems.append(f"{store}: {loc} keywords repeat {base}'s words, searched there too: {dup}")
    if problems:
        raise SystemExit("Text problems:\n  " + "\n  ".join(problems))
    return t


def check():
    t = texts()
    for loc, f in t.items():
        i, v = f["appInfo"], f["version"]
        print(f"  {loc:7} name {len(i['name']):2}/30"
              + (f" (suffix {len(i['nameWithSuffix']):2}/30)" if i.get("nameWithSuffix") else " " * 15)
              + f"  subtitle {len(i['subtitle']):2}/30  keywords {len(v['keywords']):3}/100"
              f"  promo {len(v['promotionalText']):3}/170  description {len(v['description']):4}/4000"
              f"  whatsNew {len(v['whatsNew']):3}/4000")
    print(f"{len(t)} locales. All limits and rules pass.")


# --- App Store Connect, through asc.py only ---------------------------------------------------------------------

def asc(method, path, body=None):
    args = ["python3", "-I", ASC, method, path]
    tmp = None
    if body is not None:
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
            json.dump(body, f, ensure_ascii=False)
            tmp = f.name
        args.append(tmp)
    try:
        r = subprocess.run(args, capture_output=True, text=True)
    finally:
        if tmp:
            os.unlink(tmp)
    if r.returncode != 0:
        status = r.stderr.split("\n", 1)[0].replace("HTTP ", "").strip()
        return None, status, r.stderr
    out = r.stdout.strip()
    return (json.loads(out) if out.startswith("{") else {}), "200", ""


def get(path):
    data, status, err = asc("GET", path)
    if data is None:
        raise SystemExit(f"GET {path} failed (HTTP {status}):\n{err}")
    return data


def write(method, path, body):
    if DRY:
        attrs = body["data"].get("attributes", {})
        short = {k: (v if len(v) < 60 else v[:57] + "…") for k, v in attrs.items()}
        print(f"    (dry run) {method} {path} {json.dumps(short, ensure_ascii=False)}")
        return "dry"
    data, status, err = asc(method, path, body)
    if data is None:
        if status == "409" and method == "POST":
            return "409"
        raise SystemExit(f"{method} {path} failed (HTTP {status}):\n{err}")
    return "ok"


def versions():
    return get(f"/v1/apps/{APP}/appStoreVersions?limit=50")["data"]


def app_infos():
    return get(f"/v1/apps/{APP}/appInfos")["data"]


def localizations(path):
    return {d["attributes"]["locale"]: d for d in get(path + "?limit=50")["data"]}


def states():
    for v in versions():
        a = v["attributes"]
        print(f"  version {a['platform']} {a['versionString']:5} {a['appStoreState']:24} {v['id']}")
    for i in app_infos():
        print(f"  app info {i['attributes']['state']:24} {i['id']}")


def status():
    t = load()
    print("iOS versions and app infos:")
    states()
    for i in app_infos():
        have = localizations(f"/v1/appInfos/{i['id']}/appInfoLocalizations")
        print(f"  app info {i['id'][:8]} ({i['attributes']['state']}) has {sorted(have)}")
        for loc in ("en-US",):
            if loc in have:
                a = have[loc]["attributes"]
                print(f"    {loc}: name {a['name']!r}, subtitle {a.get('subtitle')!r}")
    editable = [v for v in versions() if v["attributes"]["appStoreState"] in EDITABLE]
    for v in editable:
        have = localizations(f"/v1/appStoreVersions/{v['id']}/appStoreVersionLocalizations")
        print(f"  {v['attributes']['versionString']} ({v['attributes']['appStoreState']}) has {sorted(have)}; "
              f"of locales.json, missing {sorted(set(t) - set(have))}")
    if not editable:
        print("No editable iOS version: nothing can be written until the next version is created in App Store "
              "Connect (this script never creates one).")
    infos = [i for i in app_infos() if i["attributes"]["state"] not in LIVE_INFO]
    print(f"App info for the next version: {infos[0]['id']} ({infos[0]['attributes']['state']})" if infos else
          "No app info for a next version yet (it appears when the version is created).")


def apply():
    number = arg("--version")
    if not number:
        raise SystemExit("apply needs --version X.Y (an existing, editable iOS version). Nothing written.")
    t = texts()
    chosen = arg("--locales")
    if chosen:
        unknown = set(chosen.split(",")) - set(t)
        if unknown:
            raise SystemExit(f"Not in locales.json: {sorted(unknown)}. Nothing written.")
        t = {loc: f for loc, f in t.items() if loc in chosen.split(",")}
    suffix = "--name-suffix" in sys.argv
    target = next((v for v in versions() if v["attributes"]["platform"] == "IOS"
                   and v["attributes"]["versionString"] == number), None)
    if target is None:
        raise SystemExit(f"No iOS version {number}. This script never creates one. Nothing written.")
    vstate = target["attributes"]["appStoreState"]
    if vstate not in EDITABLE:
        raise SystemExit(f"iOS {number} is {vstate}, not editable. Nothing written.")
    infos = [i for i in app_infos() if i["attributes"]["state"] not in LIVE_INFO]
    if len(infos) != 1:
        raise SystemExit(f"Expected one app info that isn't live, found "
                         f"{[(i['id'], i['attributes']['state']) for i in infos]}. Nothing written.")
    info = infos[0]
    info_path = f"/v1/appInfos/{info['id']}/appInfoLocalizations"
    ver_path = f"/v1/appStoreVersions/{target['id']}/appStoreVersionLocalizations"
    print(("DRY RUN (add --send to write). " if DRY else "") +
          f"iOS {number} {target['id']} ({vstate}); app info {info['id']} ({info['attributes']['state']})")

    have_info = localizations(info_path)
    privacy = have_info["en-US"]["attributes"]["privacyPolicyUrl"] if "en-US" in have_info else None
    have_ver = localizations(ver_path)
    support = have_ver["en-US"]["attributes"]["supportUrl"] if "en-US" in have_ver else None
    if not privacy or not support:
        raise SystemExit("en-US has no privacy policy URL or support URL to copy. Nothing written.")

    want_info = {loc: {"name": name_of(f, suffix), "subtitle": f["appInfo"]["subtitle"]} for loc, f in t.items()}
    want_ver = {loc: {k: f["version"][k] for k in VERSION_FIELDS} for loc, f in t.items()}

    def put_info(loc, have):
        fields = want_info[loc]
        if loc in have:
            change = {k: v for k, v in fields.items() if have[loc]["attributes"].get(k) != v}
            if not change:
                print(f"  app info {loc}: already this")
                return "ok"
            print(f"  app info PATCH {loc}: {sorted(change)}")
            return write("PATCH", f"/v1/appInfoLocalizations/{have[loc]['id']}",
                         {"data": {"type": "appInfoLocalizations", "id": have[loc]["id"], "attributes": change}})
        print(f"  app info POST {loc}: {fields['name']} / {fields['subtitle']}")
        return write("POST", "/v1/appInfoLocalizations",
                     {"data": {"type": "appInfoLocalizations",
                               "attributes": dict(fields, locale=loc, privacyPolicyUrl=privacy),
                               "relationships": {"appInfo": {"data": {"type": "appInfos", "id": info["id"]}}}}})

    print("1. App info")
    later = [loc for loc in t if put_info(loc, have_info) == "409"]
    if later:
        print(f"  HTTP 409 for {later}: these go version-first (step 3).")

    print("2. Version")
    # Adding a locale to the app info makes App Store Connect add an empty version localization for it too
    # (seen 2026-11-26 on 1.4), so a POST for it would be refused: read them again and PATCH those instead.
    if not DRY:
        have_ver = localizations(ver_path)
    for loc, fields in want_ver.items():
        if loc in have_ver:
            change = {k: v for k, v in fields.items() if have_ver[loc]["attributes"].get(k) != v}
            # The empty ones App Store Connect adds (above) come without a support URL, which submission needs.
            if not have_ver[loc]["attributes"].get("supportUrl"):
                change["supportUrl"] = support
            if not change:
                print(f"  version {loc}: already this")
                continue
            print(f"  version PATCH {loc}: {sorted(change)}")
            write("PATCH", f"/v1/appStoreVersionLocalizations/{have_ver[loc]['id']}",
                  {"data": {"type": "appStoreVersionLocalizations", "id": have_ver[loc]["id"], "attributes": change}})
        else:
            print(f"  version POST {loc}")
            write("POST", "/v1/appStoreVersionLocalizations",
                  {"data": {"type": "appStoreVersionLocalizations",
                            "attributes": dict(fields, locale=loc, supportUrl=support),
                            "relationships": {"appStoreVersion": {"data": {"type": "appStoreVersions",
                                                                           "id": target["id"]}}}}})

    if later:
        print("3. App info, version-first locales")
        now = localizations(info_path) if not DRY else {}
        for loc in later:
            if loc not in now:
                raise SystemExit(f"{loc} still isn't on app info {info['id']} after its version localization. "
                                 "Stopped; nothing else written.")
            put_info(loc, now)

    if DRY:
        print("Dry run: nothing written.")
        return
    compare("app info", want_info, {l: d["attributes"] for l, d in localizations(info_path).items()})
    compare(f"iOS {number}", {loc: dict(fields, supportUrl=support) for loc, fields in want_ver.items()},
            {l: d["attributes"] for l, d in localizations(ver_path).items()})
    print("States now (nothing is submitted by this script):")
    states()


def compare(label, want, got):
    wrong = {loc: [k for k, v in fields.items() if got.get(loc, {}).get(k) != v] for loc, fields in want.items()}
    wrong = {loc: ks for loc, ks in wrong.items() if ks}
    if wrong:
        print(f"{label}: read back DIFFERS: {wrong}")
        sys.exit(1)
    print(f"{label}: all {len(want)} locales read back identical.")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    {"check": check, "status": status, "apply": apply}.get(cmd, lambda: sys.exit(__doc__))()
