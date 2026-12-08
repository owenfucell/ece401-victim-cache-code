//! Functional model of the mechanism implemented in gem5 as `VictimTags`
//! (gem5-patch/victim_tags.cc): a direct-mapped array backed by an N-entry fully-associative
//! LRU victim cache. Same rules, line for line:
//!
//!  * lookup: the direct-mapped (DM) entry of the set, then every victim-cache (VC) entry;
//!  * VC hit: the VC line and the DM occupant of its set swap places, the slot becomes MRU;
//!  * miss:   a free DM slot is used directly; otherwise the line that leaves the cache is the
//!            invalid or least-recently-used VC entry, the DM occupant moves into that slot (MRU)
//!            and the new line takes the DM slot. With N = 0 this is a plain direct-mapped cache.
//!
//! This is a functional (hit/miss) model. It has no timing: latencies, MSHRs and write-backs are
//! what the gem5 implementation adds, and the numbers in the report come from gem5, not from here.

pub const LINE: u64 = 16; // bytes per cache line (the paper's and our gem5 baseline's line size)
pub const SETS: usize = 256; // 4 KiB direct-mapped cache
pub const MAX_VC: usize = 15;

#[derive(Clone, Copy, PartialEq, Debug)]
pub enum Kind {
    Hit,
    VictimHit,
    Miss,
}

/// What one access did, for the display.
#[derive(Clone, Copy, Debug)]
pub struct Outcome {
    pub addr: u64,
    pub set: usize,
    pub kind: Kind,
    /// VC slot that took part (swap on a victim hit, insertion on a miss).
    pub vc_slot: Option<usize>,
    /// Block that left the cache on this access.
    pub evicted: Option<u64>,
}

pub struct VictimCache {
    pub dm: Vec<Option<u64>>, // block number held by each set
    pub vc: Vec<Option<u64>>,
    stamp: Vec<u64>,
    clock: u64,
    pub accesses: u64,
    pub misses: u64,
    pub vc_hits: u64,
}

impl VictimCache {
    pub fn new(vc_entries: usize) -> Self {
        VictimCache { dm: vec![None; SETS], vc: vec![None; vc_entries], stamp: vec![0; vc_entries], clock: 0, accesses: 0, misses: 0, vc_hits: 0 }
    }

    /// LRU rank of a VC slot: 0 = most recently used.
    pub fn lru_rank(&self, slot: usize) -> usize {
        self.stamp.iter().filter(|&&s| s > self.stamp[slot]).count()
    }

    fn victim_slot(&self) -> usize {
        let mut victim = 0;
        for i in 0..self.vc.len() {
            if self.vc[i].is_none() {
                return i;
            }
            if self.stamp[i] < self.stamp[victim] {
                victim = i;
            }
        }
        victim
    }

    pub fn access(&mut self, addr: u64) -> Outcome {
        let blk = addr / LINE;
        let set = (blk as usize) % SETS;
        self.accesses += 1;
        if self.dm[set] == Some(blk) {
            return Outcome { addr, set, kind: Kind::Hit, vc_slot: None, evicted: None };
        }
        if let Some(i) = self.vc.iter().position(|&v| v == Some(blk)) {
            self.vc[i] = self.dm[set];
            self.dm[set] = Some(blk);
            self.clock += 1;
            self.stamp[i] = self.clock;
            self.vc_hits += 1;
            return Outcome { addr, set, kind: Kind::VictimHit, vc_slot: Some(i), evicted: None };
        }
        self.misses += 1;
        if self.dm[set].is_none() || self.vc.is_empty() {
            let evicted = self.dm[set];
            self.dm[set] = Some(blk);
            return Outcome { addr, set, kind: Kind::Miss, vc_slot: None, evicted };
        }
        let slot = self.victim_slot();
        let evicted = self.vc[slot];
        self.vc[slot] = self.dm[set];
        self.dm[set] = Some(blk);
        self.clock += 1;
        self.stamp[slot] = self.clock;
        Outcome { addr, set, kind: Kind::Miss, vc_slot: Some(slot), evicted }
    }
}

/// Fully-associative LRU cache with the same number of lines: the reference that defines
/// "conflict misses" in the paper (misses of DM minus misses of this).
pub struct FullyAssoc {
    lines: Vec<(u64, u64)>,
    clock: u64,
    pub misses: u64,
}

impl FullyAssoc {
    pub fn new() -> Self {
        FullyAssoc { lines: Vec::with_capacity(SETS), clock: 0, misses: 0 }
    }
    pub fn access(&mut self, addr: u64) -> bool {
        let blk = addr / LINE;
        self.clock += 1;
        if let Some(e) = self.lines.iter_mut().find(|e| e.0 == blk) {
            e.1 = self.clock;
            return true;
        }
        self.misses += 1;
        if self.lines.len() < SETS {
            self.lines.push((blk, self.clock));
        } else {
            let lru = (0..SETS).min_by_key(|&i| self.lines[i].1).unwrap();
            self.lines[lru] = (blk, self.clock);
        }
        false
    }
}

/// Address patterns. Each is a pure function of the access index, so a run can be replayed.
#[derive(Clone, Copy, PartialEq, Debug)]
pub enum Pattern {
    /// K lines 4 KiB apart, read round-robin: all in one set (our `conflict` kernel).
    Conflict,
    /// Two 4 KiB arrays compared element by element, 12 KiB apart: every pair of lines collides
    /// (the string-compare example in Section 3.1 of the paper).
    Compare,
    /// The loads of a naive 64x64 double matrix multiply: a row of A and a column of B.
    Matmul,
    /// One array read sequentially: no conflict misses.
    Stream,
    /// Uniformly random words in an 8 KiB region.
    Random,
}

pub const PATTERNS: [(Pattern, &str); 5] = [
    (Pattern::Conflict, "K lines in one set"),
    (Pattern::Compare, "Two arrays compared"),
    (Pattern::Matmul, "Matrix multiply 64 x 64"),
    (Pattern::Stream, "Sequential stream"),
    (Pattern::Random, "Random words in 8 KiB"),
];

pub fn address(p: Pattern, k: u64, i: u64) -> u64 {
    match p {
        Pattern::Conflict => 0x10000 + (i % k.max(1)) * 4096,
        Pattern::Compare => {
            let off = (i / 2 * 4) % 4096;
            if i % 2 == 0 { 0x10000 + off } else { 0x13000 + off }
        }
        Pattern::Matmul => {
            let (n, t) = (64, i / 2);
            let (kk, jj, ii) = (t % n, (t / n) % n, (t / (n * n)) % n);
            if i % 2 == 0 { 0x20000 + (ii * n + kk) * 8 } else { 0x28000 + (kk * n + jj) * 8 }
        }
        Pattern::Stream => 0x40000 + (i * 4) % 65536,
        Pattern::Random => {
            let mut x = i.wrapping_mul(0x9E3779B97F4A7C15) ^ 0xD1B54A32D192ED03;
            x ^= x >> 29;
            x = x.wrapping_mul(0xBF58476D1CE4E5B9);
            x ^= x >> 32;
            0x50000 + (x % 2048) * 4
        }
    }
}

/// The three caches the demo runs side by side on the same access sequence.
pub struct Trio {
    pub dm: VictimCache, // direct-mapped only
    pub vc: VictimCache, // direct-mapped + victim cache
    pub fa: FullyAssoc,
}

impl Trio {
    pub fn new(vc_entries: usize) -> Self {
        Trio { dm: VictimCache::new(0), vc: VictimCache::new(vc_entries), fa: FullyAssoc::new() }
    }
    pub fn access(&mut self, addr: u64) -> Outcome {
        self.dm.access(addr);
        self.fa.access(addr);
        self.vc.access(addr)
    }
    /// Share of conflict misses the victim cache removed, as the paper defines it.
    pub fn conflict_removed(&self) -> Option<f64> {
        let conflict = self.dm.misses as i64 - self.fa.misses as i64;
        (conflict > 0).then(|| (self.dm.misses as f64 - self.vc.misses as f64) / conflict as f64)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// The directed test of scripts/verify.py (T1), which gem5 passes exactly: K lines in one
    /// set, N entries; after the K lines have been touched once, a round-robin read misses
    /// never if K <= N + 1 and always otherwise; victim hits are all accesses iff 2 <= K <= N+1.
    #[test]
    fn directed_conflict_matches_analysis() {
        let iters = 2000;
        for k in 1..=6u64 {
            for n in 0..=4usize {
                let mut c = VictimCache::new(n);
                for i in 0..k {
                    c.access(address(Pattern::Conflict, k, i));
                }
                let (m0, h0) = (c.misses, c.vc_hits);
                for i in 0..k * iters {
                    c.access(address(Pattern::Conflict, k, i));
                }
                let fits = k == 1 || k <= n as u64 + 1;
                assert_eq!(c.misses - m0, if fits { 0 } else { k * iters }, "misses k={k} n={n}");
                assert_eq!(c.vc_hits - h0, if k >= 2 && fits { k * iters } else { 0 }, "vc hits k={k} n={n}");
            }
        }
    }

    #[test]
    fn no_line_is_stored_twice() {
        for p in [Pattern::Conflict, Pattern::Compare, Pattern::Matmul, Pattern::Stream, Pattern::Random] {
            let mut c = VictimCache::new(4);
            for i in 0..50_000 {
                c.access(address(p, 5, i));
                if i % 97 == 0 {
                    let mut all: Vec<u64> = c.dm.iter().chain(c.vc.iter()).flatten().copied().collect();
                    let n = all.len();
                    all.sort_unstable();
                    all.dedup();
                    assert_eq!(all.len(), n, "{p:?}: a line is present twice");
                    for (s, b) in c.dm.iter().enumerate() {
                        if let Some(b) = b {
                            assert_eq!(*b as usize % SETS, s, "{p:?}: line in the wrong set");
                        }
                    }
                }
            }
        }
    }

    #[test]
    fn stream_has_one_miss_per_line_and_no_conflicts() {
        let mut t = Trio::new(4);
        for i in 0..16384 {
            t.access(address(Pattern::Stream, 0, i));
        }
        assert_eq!(t.dm.misses, 16384 / 4);
        assert_eq!(t.vc.misses, t.dm.misses);
        assert_eq!(t.fa.misses, t.dm.misses);
        assert_eq!(t.conflict_removed(), None);
    }

    /// One pass over the two arrays (2 x 256 lines, 4 word reads per line, alternating).
    #[test]
    fn one_entry_fixes_the_two_array_compare() {
        let mut t = Trio::new(1);
        for i in 0..2048 {
            t.access(address(Pattern::Compare, 0, i));
        }
        assert_eq!(t.dm.misses, 2048); // every access evicts the line the next one needs
        assert_eq!(t.vc.misses, 512); // each of the 512 lines is fetched exactly once
        assert_eq!(t.vc.vc_hits, 2048 - 512);
        assert_eq!(t.fa.misses, 512);
        assert_eq!(t.conflict_removed(), Some(1.0));
    }
}
