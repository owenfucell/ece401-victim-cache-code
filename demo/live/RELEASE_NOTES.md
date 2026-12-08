Victim Cache Live: a 4 KiB direct-mapped cache with a small fully-associative victim cache (Jouppi, ISCA 1990), animated one access at a time. See `demo/live/README.md` in the repository.

**Which file:** `AppleSilicon` for Macs with an Apple chip (M1 or later), `Intel` for Intel Macs. The `.dmg` and the `.zip` hold the same app. Needs macOS 13 or later.

**First launch:** the app is not signed with an Apple Developer ID, so macOS blocks it once ("cannot verify the developer"). Do one of these:
- open System Settings → Privacy & Security, find the app near the bottom and click "Open Anyway";
- or run `xattr -dr com.apple.quarantine "/Applications/Victim Cache Live.app"` in Terminal, then open it normally.
