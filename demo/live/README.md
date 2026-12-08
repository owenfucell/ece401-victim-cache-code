# Victim Cache Live

An interactive desktop demo of the mechanism this project implements in gem5: a 4 KiB
direct-mapped cache (256 lines of 16 B) backed by a small fully-associative LRU victim
cache (Jouppi, ISCA 1990). It plays an access sequence one access at a time and shows
where each line goes. The window is drawn with [CPUI](https://github.com/DEEIX-AI/cpui),
a Rust UI library that renders on the CPU.

![Four lines that share one set, with a 4-entry victim cache](screenshots/conflict-k4-vc4.png)

## Run it

**Download (macOS 13 or later):** take `Victim-Cache-Live-macOS-AppleSilicon` (M1 or later) or
`...-Intel` from the repository's Releases page, as `.dmg` or `.zip`. The app is not signed with
an Apple Developer ID, so macOS blocks the first launch once; the release notes say how to open
it. The builds come from `.github/workflows/demo-release.yml`, which runs on GitHub's macOS
machines: pushing a tag `demo-vX.Y.Z` publishes a new release.

**From source:** needs Rust (https://rustup.rs) and, on macOS, the Xcode command-line tools.

```sh
cd demo/live
cargo run --release
```

The first build downloads and compiles the dependencies (about a minute); later starts
take a second or two.

## What you see

- **Direct-mapped array** (left): the 256 sets as a 16 × 16 grid. A cell lights up green
  on a hit, orange on a victim-cache hit, red on a miss, and fades afterwards. The
  outlined cell is the set of the last access.
- **Victim cache** (right): each entry with the line it holds, the set that line belongs
  to, and its LRU age. The entry marked "LRU, next out" is the one that leaves on the next
  miss.
- **Top bar**: the last access: address, line, set, what happened, and which line was
  evicted.
- **Chart** (bottom): miss rate per 64 accesses for three caches fed the same sequence:
  direct-mapped only, direct-mapped with the victim cache, and a fully-associative LRU
  cache of the same size.
- **Counters** (side panel): misses of the three caches, victim-cache hits, and the share
  of conflict misses removed, defined as in the paper: (DM − VC) / (DM − FA).

## Controls

- **Start / Pause, Step, Reset.** Step performs exactly one access.
- **Accesses per second:** 2, 30, 500 or 20k.
- **Victim-cache entries:** 0 to 15. Zero is a plain direct-mapped cache.
- **Access pattern:**

| Pattern | What it is | What to try |
|---|---|---|
| K lines in one set | K addresses 4 KiB apart, read round-robin (our `conflict` kernel) | K = 4: with 2 entries every access still misses, with 3 none do |
| Two arrays compared | two 4 KiB arrays 12 KiB apart, compared element by element (the string-compare example in Section 3.1 of the paper) | one entry removes every conflict miss on the first pass |
| Matrix multiply 64 × 64 | the loads of a naive `double` matrix multiply: a row of A, a column of B | 15 entries remove under 1%: a column puts 64 lines into 8 sets |
| Sequential stream | one array read in order | no conflict misses, so the victim cache changes nothing |
| Random words in 8 KiB | uniformly random | the victim cache also removes capacity misses, so the share can exceed 100% |

## How this relates to the gem5 results

The cache in the demo (`src/model.rs`) is a functional model that follows the same rules
as our gem5 class `VictimTags` (`gem5-patch/victim_tags.cc`): lookup order, swap on a
victim hit, and the replacement choice. It has **no timing**: latencies, MSHRs and
write-backs exist only in gem5, and every number in the report comes from gem5.

The address patterns are generated in the demo; they are not traces captured from gem5.
Two checks tie the model to the gem5 runs:

- `cargo test` runs the directed test that gem5 passes exactly (K = 1..6 lines, N = 0..4
  entries: misses and victim hits equal the analytical values), plus invariants (no line
  stored twice, lines in their own set).
- On the matrix-multiply loads the model gives 270,552 direct-mapped misses, 133,120
  fully-associative misses and 0.7% of conflict misses removed by 15 entries. gem5, which
  also sees the program's stores and stack accesses, gives 274,720, 135,165 and 0.7%.

## Without a window

```sh
# snapshot <png> <accesses> <pattern 0-4> <entries> <K>; prints the counters
cargo run --release -- --snapshot out.png 3000 0 4 4
cargo run --release -- --snapshot out.png 524288 2 15
```
