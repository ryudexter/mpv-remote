# MPV Remote

Control mpv on your computer from your iPhone and Apple Watch, over Wi-Fi.
Coming to the App Store as **MPV Player Remote** —
[support](SUPPORT.md) · [privacy policy](PRIVACY.md).

Two parts that talk to each other:

| | |
|---|---|
| `App/` | The iPhone app (SwiftUI, iOS 26+) and its Apple Watch app (watchOS 10+), which comes inside it. Open `App/MPVRemote.xcodeproj` in Xcode. |
| `Companion/` | A small program that runs on the Mac next to mpv. It talks to mpv over mpv's local IPC socket and serves the phone app. |
| `Shared/` | The message format both sides use, so they can't drift apart. |

## Running it

### On the Mac: an mpv script

The quickest start is [MPV Player Tiger Version](https://github.com/ryudexter/mpv-macos-setup),
the Mac player this app is made with, coming to the Mac App Store with this
script built in. Any other mpv works too, with the script below.

The companion ships as an mpv script, a folder holding `main.lua` and the
helper program. The signed, notarized build is on the
[Releases page](https://github.com/ryudexter/mpv-remote/releases/latest):
[download `mpv-remote.zip`](https://github.com/ryudexter/mpv-remote/releases/latest/download/mpv-remote.zip),
unzip it and move the `mpv-remote` folder into `~/.config/mpv/scripts/`. To
build and install it from source instead:

```bash
./Companion/package.sh install
```

That builds it and copies it to `~/.config/mpv/scripts/mpv-remote/`. From then
on it starts whenever mpv starts and quits when mpv does. It switches on mpv's
IPC socket by itself, or reuses one mpv already has (like the
`/tmp/mpv-single.sock` of the `mpv-open` launcher), so `mpv.conf` needs no
changes. When a phone asks to pair, the 4-digit code appears over the video
and as a notification. Its log is `~/Library/Logs/MPV Remote/companion.log`.

The code is only four digits, so the companion rations guesses: a few wrong
codes lock that phone's address out for a while, and the code changes (and
guessing pauses for longer each time) when too many are wrong overall. It also
shows the code less and less often while nobody pairs. If a second mpv window
finds the port taken, its helper waits and takes over when the first one quits.

Options go in `~/.config/mpv/script-opts/mpv-remote.conf`: `port=` and `name=`
(how the Mac appears on the phone).

`./Companion/package.sh` on its own builds `build/mpv-remote.zip` for others to
download, signed and notarized when a Developer ID certificate and the
`mpv-remote` notarytool profile exist (`Companion/save-notary-login.sh` saves
that profile from an App Store Connect API key).

Other ways to run the companion, one at a time since they share a port:

- In a terminal: `swift run --package-path Companion mpv-remote --socket /tmp/mpvsocket`
- As a login item that waits for mpv to come and go:
  `./Companion/login-item.sh install /tmp/mpvsocket` (and `uninstall`)

### On the iPhone

Run the app from Xcode. It finds the Mac on the network by itself; tap it and
enter the code. After that the phone reconnects without asking. Each time it
connects, a pixel-art tick (made with Pixel Lab, the same as Cingle Remote's)
comes out of the Dynamic Island or the notch, sparkles and goes back in
(`ConnectedTick.swift`). *Try the Demo*
on the first screen runs a pretend player with no Mac at all — which is also
how App Review can try the app.

To run the app on a real iPhone, pick your team under *Signing & Capabilities*
(the bundle identifier is `com.ryudexter.mpvremote`).

### On the Apple Watch

The Watch app (`App/MPVRemoteWatch`, bundle identifier
`com.ryudexter.mpvremote.watchkitapp`) comes with the iPhone app and installs
with it. Its screen is Cingle Remote's Watch remote, tinted in the iPhone
app's purple: a pad under the computer's name, with what's playing along its
top and Previous, Play/Pause and Next along its bottom. Tap the pad to play or
pause, swipe sideways to skip 10 seconds (a long drag keeps skipping), and
swipe up or down, or turn the Digital Crown, for volume. A short screen
introduces these the first time the app opens. The button in the top-left
corner has Full Screen, Mute, and the subtitle and audio tracks.

It uses whichever computer the iPhone is set up with, and never pairs itself.
watchOS doesn't let apps open the companion's WebSocket, so the Watch sends
its commands to the iPhone app over WatchConnectivity, and the iPhone forwards
them (`WatchRelay.swift`; the messages are `WatchMessage` in `Shared`). The
iPhone app doesn't need to be open: iOS starts it in the background for the
Watch. The Watch checks in when it opens and every 15 seconds while it's open;
the iPhone connects to the computer on the first check-in and stays connected
for 25 seconds after each message, then lets the connection go. Commands that
arrive while it's still connecting are sent once the companion accepts it. The
iPhone sends the Watch what's playing whenever it changes, except the
position's steady tick, which the Watch works out itself. `App/Common` holds
the formatting both apps share.

It has run in the Watch and iPhone simulators, against the companion's server
and in Demo Mode, including with the iPhone app in the background; not yet on
a real Watch.

### Languages

Since 1.5 the iPhone and Watch apps are in 26 languages: English, Arabic,
Chinese (Simplified and Traditional), Danish, Dutch, French, German, Hebrew,
Hindi, Indonesian, Italian, Japanese, Korean, Malay, Norwegian, Polish,
Portuguese, Romanian, Russian, Spanish, Swedish, Thai, Turkish, Ukrainian and
Vietnamese. The demo's made-up series is translated too. The Mac script stays
in English.

The String Catalogs (`App/Common/Localizable.xcstrings` for both apps,
`App/MPVRemote/InfoPlist.xcstrings` for the Local Network prompt) are
generated: the translations live in `App/Localization/translations/<language>/`.
After adding or changing text in the apps:

```bash
App/Localization/export.sh                  # English source strings, and what each language is missing
python3 -I App/Localization/l10n.py check   # every language complete, placeholders intact
python3 -I App/Localization/l10n.py build   # writes both catalogs
```

The translations are Claude's and haven't been read by native speakers. The
App Store text, in 32 store locales, is in `AppStore/store-l10n/`.

## Tests

`swift test --package-path Shared` runs the tests for the logic both apps and
the companion share: address parsing, pairing rationing, the pairing list and
the message format's compatibility with older versions.

## TestFlight

Once:

1. Sign in to Xcode with your developer Apple ID (*Settings → Accounts*) and
   pick your team under *Signing & Capabilities*.
2. In [App Store Connect](https://appstoreconnect.apple.com), *Apps → + → New App*:
   iOS, any name, bundle ID `com.ryudexter.mpvremote`, any SKU. (The bundle ID
   only appears in that list after Xcode has registered it — building once with
   your team selected does that.)
3. Under *TestFlight → Internal Testing*, make a group and add yourself.

Then, for every build:

```bash
./App/testflight.sh
```

Install the TestFlight app on your iPhone; builds arrive there after Apple
processes them. Internal testers need no review; inviting people outside your
team does go through a short Beta App Review.

### App Store art

`AppStore/` holds the iPhone screenshots, in the large (1320×2868) and medium
(1179×2556) sizes, the Watch screenshots (416×496, from the Apple Watch
Series 12 (46mm) simulator), and the creative assets in `creative-assets/`:
the product-page header (21:9, 3840×1646), the search results art (3:2,
3840×2560) and a Watch-led header (`header-watch-…`) kept in the asset library
to swap in or test against the header. App Store Connect takes one header and
one search results asset per language, so there's no slot for a second.
The iPhone screenshots and creative assets are generated from the raw
screenshots and the Watch ones, as is the app icon. `make-icon.swift` draws MPV
Player Tiger Version's Mac icon too (`laptop` instead of `remote`), so the two
apps keep matching icons:

```bash
swift App/Tools/make-icon.swift remote App/MPVRemote/Assets.xcassets/AppIcon.appiconset/AppIcon.png
swift App/Tools/make-store-art.swift <raw-screenshots-dir> AppStore/screenshots/watch-416x496 App/MPVRemote/Assets.xcassets/AppIcon.appiconset/AppIcon.png AppStore
```

The raw screenshots come from the iPhone 18 Pro Max simulator
(`xcrun simctl io booted screenshot …`, after
`xcrun simctl status_bar booted override --time 09:41 --batteryState discharging --batteryLevel 100`),
named as in the `shots` list at the top of `make-store-art.swift`. The phone
is connected to a stand-in Mac rather than in Demo Mode, so they show
"MacBook Pro" and a picture: `ScreenshotCompanion` runs the companion's own
server with the demo series, sending a frame `make-demo-frame.swift` draws
(an aurora, for "The Northern Lights"):

```bash
swift App/Tools/make-demo-frame.swift /tmp/frame.jpg
HOME=/tmp/shots CFFIXED_USER_HOME=/tmp/shots swift run --package-path App/Tools/ScreenshotCompanion screenshot-companion /tmp/frame.jpg --port 7656 --at 1452
```

Tap *MacBook Pro* and enter the code it prints. The spare home folder keeps
the simulator out of the real companion's `paired-devices.json`.

## How it fits together

```
iPhone app  ──WebSocket (Wi-Fi, Bonjour _mpvremote._tcp, port 7655)──▶  companion  ──JSON IPC (Unix socket)──▶  mpv
    ▲
    └──WatchConnectivity──  Apple Watch app
```

- **Pairing.** A phone proves itself once with the code the companion prints and
  receives a random token. Five wrong codes in a row and the code changes.
  Paired phones are listed in `~/Library/Application Support/MPV Remote/paired-devices.json`;
  delete that file to unpair everything.
- **Fixed commands only.** The phone sends commands like `togglePause` or
  `seek(to:)`, and the companion maps each to one fixed mpv command. Raw mpv
  commands are never accepted from the network, because mpv's IPC can also
  start programs.
- **Smooth position without chatter.** While playing, the companion resyncs
  the position once a second (immediately on a seek), and the app extrapolates
  in between.

## Known gaps

- The Wi-Fi connection is not encrypted yet (plain `ws://`). Fine on a home
  network; it should move to TLS before an App Store release.
- Next/Previous use mpv's stock `playlist-next`/`playlist-prev`, so they skip
  the resume-point and shuffle-history logic that `x`/`z` run in this mpv setup.
