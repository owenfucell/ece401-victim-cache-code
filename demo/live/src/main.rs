//! Victim Cache Live.
//!
//! A 4 KiB direct-mapped cache (256 lines of 16 B) with an N-entry fully-associative LRU victim
//! cache, animated access by access. The same access sequence also runs through a plain
//! direct-mapped cache and a fully-associative LRU cache of the same size, so the display shows
//! how many of the conflict misses the victim cache removes (Jouppi, ISCA 1990).
//!
//! The cache here is a functional model with the same rules as our gem5 `VictimTags` class
//! (see src/model.rs); the evaluation numbers in the report come from gem5.
//!
//! cargo run --release                                    # the window
//! cargo run --release -- --snapshot out.png 3000 0 4 4   # headless: accesses, pattern, entries, K

mod model;

use std::collections::VecDeque;
use std::time::Instant;

use cpui::{App, Color, Context, Font, Offscreen, Options, Painter, Rect, Sizing, Theme, Ui};
use model::{address, Kind, Outcome, Pattern, Trio, LINE, MAX_VC, PATTERNS, SETS};

const SAMPLE: u64 = 64; // accesses per point of the miss-rate chart
const HISTORY: usize = 240;
const GRID: usize = 16; // the 256 sets are drawn 16 x 16

// Lehigh palette, as in the slides
const CREAM: u32 = 0xF1E7C8;
const CARD: u32 = 0xFFFDF6;
const BROWN: u32 = 0x663700;
const INK: u32 = 0x2B1A08;
const MUTED: u32 = 0x5E4B36;
const SAND: u32 = 0xE6DAB6;
const LINE_C: u32 = 0xC9BB93;
const BLUE: u32 = 0x0B5C8C;
const ORANGE: u32 = 0xB8460B;
const GREEN: u32 = 0x2F7D32;
const RED: u32 = 0xB3261E;
const GRAY: u32 = 0x8C7D62;

#[derive(Clone, Copy)]
struct Mark {
    kind: Kind,
    at: u64,
}

struct Demo {
    pattern: usize,
    k: u32,
    entries: u32,
    trio: Trio,
    next: u64, // index of the next access
    last: Option<Outcome>,
    dm_mark: Vec<Option<Mark>>,
    vc_mark: Vec<Option<Mark>>,
    history: VecDeque<[f32; 3]>, // miss rate per SAMPLE accesses: DM, DM+VC, FA
    at_sample: [u64; 3],
    playing: bool,
    speed: Option<u32>,
    clock: Instant,
    budget: f64,
}

impl Demo {
    fn new() -> Demo {
        let mut d = Demo {
            pattern: 0,
            k: 4,
            entries: 4,
            trio: Trio::new(4),
            next: 0,
            last: None,
            dm_mark: vec![None; SETS],
            vc_mark: vec![None; MAX_VC],
            history: VecDeque::new(),
            at_sample: [0; 3],
            playing: false,
            speed: Some(30),
            clock: Instant::now(),
            budget: 0.0,
        };
        d.reset();
        d
    }

    fn reset(&mut self) {
        self.trio = Trio::new(self.entries as usize);
        self.next = 0;
        self.last = None;
        self.dm_mark = vec![None; SETS];
        self.vc_mark = vec![None; MAX_VC];
        self.history.clear();
        self.at_sample = [0; 3];
        self.playing = false;
        self.budget = 0.0;
    }

    fn step(&mut self) {
        let addr = address(PATTERNS[self.pattern].0, self.k as u64, self.next);
        let o = self.trio.access(addr);
        self.next += 1;
        self.dm_mark[o.set] = Some(Mark { kind: o.kind, at: self.next });
        if let Some(s) = o.vc_slot {
            self.vc_mark[s] = Some(Mark { kind: o.kind, at: self.next });
        }
        self.last = Some(o);
        if self.next % SAMPLE == 0 {
            let now = [self.trio.dm.misses, self.trio.vc.misses, self.trio.fa.misses];
            let mut point = [0.0; 3];
            for i in 0..3 {
                point[i] = (now[i] - self.at_sample[i]) as f32 / SAMPLE as f32;
            }
            self.at_sample = now;
            if self.history.len() == HISTORY {
                self.history.pop_front();
            }
            self.history.push_back(point);
        }
    }

    fn advance(&mut self) {
        let now = Instant::now();
        let dt = now.duration_since(self.clock).as_secs_f64().min(0.1);
        self.clock = now;
        if !self.playing {
            return;
        }
        self.budget += dt * self.speed.unwrap_or(30) as f64;
        let n = (self.budget.floor() as u64).min(4000); // falling behind: drop the backlog
        self.budget = (self.budget - n as f64).min(1.0);
        for _ in 0..n {
            self.step();
        }
    }

    fn panel(&mut self, ui: &mut Ui<'_>) {
        ui.column().w(310).h_fill().p(18).gap(12).children(|ui| {
            ui.heading("Victim Cache Live");
            ui.text("A 4 KiB direct-mapped cache with a small fully-associative victim cache, one access at a time.").text_sm().muted();

            ui.row().w_fill().gap(8).children(|ui| {
                let label = if self.playing { "Pause" } else if self.next == 0 { "Start" } else { "Resume" };
                if ui.button(label).primary().clicked() {
                    self.playing = !self.playing;
                    self.clock = Instant::now();
                }
                if ui.button("Step").outline().disabled(self.playing).clicked() {
                    self.step();
                }
                if ui.button("Reset").outline().clicked() {
                    self.reset();
                }
            });
            ui.text("Accesses per second").text_sm().muted();
            ui.toggle_group(&mut self.speed).outline().small().children(|g| {
                g.item(2, "2");
                g.item(30, "30");
                g.item(500, "500");
                g.item(20000, "20k");
            });

            ui.text("Access pattern").text_sm().muted();
            let options: Vec<(usize, String)> = PATTERNS.iter().enumerate().map(|(i, p)| (i, p.1.to_string())).collect();
            let mut chosen = self.pattern;
            if ui.select(&mut chosen, &options).w_fill().changed() {
                self.pattern = chosen;
                self.reset();
            }
            if PATTERNS[self.pattern].0 == Pattern::Conflict {
                ui.text(format_args!("K = {} lines in the same set", self.k)).text_sm();
                if ui.slider(&mut self.k, 2..=8).changed() {
                    self.reset();
                }
            }
            ui.text(format_args!("Victim-cache entries: {}", self.entries)).text_sm();
            if ui.slider(&mut self.entries, 0..=MAX_VC as u32).changed() {
                self.reset();
            }

            ui.container(cpui::Style::default().w_fill().h(1).bg(ui.theme().border));
            let t = &self.trio;
            ui.text(format_args!("{} accesses", self.next)).font_semibold();
            ui.text(format_args!("Direct-mapped only: {} misses", t.dm.misses)).text_sm();
            ui.text(format_args!("With victim cache: {} misses", t.vc.misses)).text_sm();
            ui.text(format_args!("Victim-cache hits (swaps): {}", t.vc.vc_hits)).text_sm();
            ui.text(format_args!("Fully-associative LRU: {} misses", t.fa.misses)).text_sm();
            match t.conflict_removed() {
                Some(f) => ui.text(format_args!("Conflict misses removed: {:.1}%", f * 100.0)).font_semibold(),
                None => ui.text("No conflict misses so far").font_semibold(),
            };
            ui.text("Conflict misses = direct-mapped misses minus fully-associative misses (Jouppi 1990).").text_sm().muted();
        });
    }
}

// ---------------------------------------------------------------------------------------------------------------
// Drawing

fn rgba(hex: u32, a: f32) -> Color {
    Color { r: ((hex >> 16) & 255) as f32 / 255.0, g: ((hex >> 8) & 255) as f32 / 255.0, b: (hex & 255) as f32 / 255.0, a }
}

fn kind_color(k: Kind) -> u32 {
    match k {
        Kind::Hit => GREEN,
        Kind::VictimHit => ORANGE,
        Kind::Miss => RED,
    }
}

/// How strongly a mark made `age` accesses ago still shows; fades over `fade` accesses.
fn glow(mark: Option<Mark>, now: u64, fade: u64) -> Option<(u32, f32)> {
    let m = mark?;
    let age = now.saturating_sub(m.at);
    (age < fade).then(|| (kind_color(m.kind), 1.0 - 0.75 * age as f32 / fade as f32))
}

fn draw(p: &mut Painter<'_>, d: &Demo) {
    let (w, h) = p.size();
    p.rect(Rect::new(0.0, 0.0, w, h), rgba(CREAM, 1.0));
    p.opaque();
    let ink = rgba(INK, 1.0);
    let muted = rgba(MUTED, 1.0);
    let fade = (d.speed.unwrap_or(30) as u64 / 3).clamp(6, 600);
    let pad = 22.0;

    // ---- what the last access did
    p.rounded(Rect::new(pad, 14.0, w - 2.0 * pad, 44.0), 8.0, rgba(CARD, 1.0));
    match d.last {
        None => p.text(Font::ui(15.0), (pad + 14.0, 27.0), "Press Start or Step. Every access is looked up in the direct-mapped array, then in the victim cache.", muted),
        Some(o) => {
            let (word, c) = match o.kind {
                Kind::Hit => ("HIT in the direct-mapped array", GREEN),
                Kind::VictimHit => ("VICTIM-CACHE HIT: the two lines swap", ORANGE),
                Kind::Miss => ("MISS: fetched from the next level", RED),
            };
            let head = format!("access {}   address 0x{:05x}   line 0x{:04x}   set {}", d.next, o.addr, o.addr / LINE, o.set);
            p.text(Font::ui(15.0), (pad + 14.0, 27.0), &head, ink);
            let x = pad + 30.0 + p.measure(Font::ui(15.0), &head);
            p.rounded(Rect::new(x, 22.0, p.measure(Font::ui(15.0), word) + 20.0, 28.0), 6.0, rgba(c, 1.0));
            p.text(Font::ui(15.0), (x + 10.0, 27.0), word, rgba(0xFFFFFF, 1.0));
            if let Some(b) = o.evicted {
                let x = x + p.measure(Font::ui(15.0), word) + 34.0;
                p.text(Font::ui(15.0), (x, 27.0), &format!("0x{:04x} evicted", b), muted);
            }
        }
    }

    // ---- layout: grid on the left, victim cache on the right, chart below
    let chart_h = (h * 0.24).clamp(120.0, 190.0);
    let top = 96.0;
    let avail_h = h - top - chart_h - 44.0;
    let vc_w = 300.0_f32.min(w * 0.34);
    let cell = (avail_h / GRID as f32).min((w - 3.0 * pad - vc_w - 60.0) / GRID as f32).max(8.0);
    let gx = pad;
    let grid_w = cell * GRID as f32;

    p.text(Font::ui(14.0), (gx, 70.0), "Direct-mapped array: 256 sets, one line each", ink);
    for s in 0..SETS {
        let (cx, cy) = (gx + (s % GRID) as f32 * cell, top + (s / GRID) as f32 * cell);
        let r = Rect::new(cx + 1.0, cy + 1.0, cell - 2.0, cell - 2.0);
        let base = if d.trio.vc.dm[s].is_some() { rgba(BROWN, 0.55) } else { rgba(SAND, 1.0) };
        p.rounded(r, 3.0, base);
        if let Some((c, a)) = glow(d.dm_mark[s], d.next, fade) {
            p.rounded(r, 3.0, rgba(c, a));
        }
    }
    if let Some(o) = d.last {
        let (cx, cy) = (gx + (o.set % GRID) as f32 * cell, top + (o.set / GRID) as f32 * cell);
        for (a, b) in [((cx, cy), (cx + cell, cy)), ((cx + cell, cy), (cx + cell, cy + cell)), ((cx + cell, cy + cell), (cx, cy + cell)), ((cx, cy + cell), (cx, cy))] {
            p.line(a, b, 2.0, ink);
        }
    }

    // ---- victim cache
    let vx = gx + grid_w + 60.0;
    let n = d.trio.vc.vc.len();
    p.text(Font::ui(14.0), (vx, 70.0), &format!("Victim cache: {} {}, fully associative, LRU", n, if n == 1 { "entry" } else { "entries" }), ink);
    if n == 0 {
        p.text(Font::ui(14.0), (vx, top + 6.0), "No victim cache: plain direct-mapped.", muted);
    }
    let slot_h = (avail_h / n.max(4) as f32).min(40.0);
    for i in 0..n {
        let y = top + i as f32 * slot_h;
        let r = Rect::new(vx, y + 2.0, vc_w, slot_h - 4.0);
        let held = d.trio.vc.vc[i];
        p.rounded(r, 5.0, if held.is_some() { rgba(ORANGE, 0.22) } else { rgba(SAND, 1.0) });
        if let Some((c, a)) = glow(d.vc_mark[i], d.next, fade) {
            p.rounded(r, 5.0, rgba(c, 0.55 * a));
        }
        let ty = y + slot_h / 2.0 - 8.0;
        match held {
            Some(b) => {
                p.text(Font::ui(13.0), (vx + 10.0, ty), &format!("line 0x{:04x}   set {}", b, b as usize % SETS), ink);
                let rank = d.trio.vc.lru_rank(i);
                let tag = if rank == 0 { "MRU".to_string() } else if rank + 1 == n { "LRU, next out".to_string() } else { format!("age {rank}") };
                p.text(Font::ui(12.0), (vx + vc_w - 10.0 - p.measure(Font::ui(12.0), &tag), ty + 1.0), &tag, muted);
            }
            None => p.text(Font::ui(13.0), (vx + 10.0, ty), "empty", muted),
        }
    }
    // the two moves between the arrays
    if n > 0 {
        let ax0 = gx + grid_w + 8.0;
        let ax1 = vx - 8.0;
        let ay = top + (avail_h.min(n.max(4) as f32 * slot_h)) / 2.0;
        arrow(p, (ax0, ay - 14.0), (ax1, ay - 14.0), rgba(INK, 0.8));
        arrow(p, (ax1, ay + 14.0), (ax0, ay + 14.0), rgba(ORANGE, 1.0));
    }

    // legend
    let ly = top + avail_h + 10.0;
    let mut x = gx;
    for (c, t) in [(GREEN, "hit"), (ORANGE, "victim-cache hit (swap)"), (RED, "miss"), (BROWN, "line present")] {
        p.rounded(Rect::new(x, ly + 2.0, 14.0, 14.0), 3.0, rgba(c, if c == BROWN { 0.55 } else { 1.0 }));
        p.text(Font::ui(13.0), (x + 20.0, ly), t, muted);
        x += 40.0 + p.measure(Font::ui(13.0), t);
    }
    if n > 0 {
        p.text(Font::ui(13.0), (x + 10.0, ly), "arrows: an evicted line moves right, a victim hit swaps it back", muted);
    }

    // ---- miss-rate chart
    let cy0 = h - chart_h - 6.0;
    let (cx0, cw, ch) = (pad, w - 2.0 * pad, chart_h - 8.0);
    p.rounded(Rect::new(cx0, cy0, cw, ch), 8.0, rgba(CARD, 1.0));
    p.text(Font::ui(13.0), (cx0 + 12.0, cy0 + 8.0), &format!("Miss rate per {SAMPLE} accesses"), ink);
    let series = [(GRAY, "direct-mapped only"), (BLUE, "with victim cache"), (ORANGE, "fully-associative LRU")];
    let mut x = cx0 + 230.0;
    for (c, t) in series {
        p.line((x, cy0 + 16.0), (x + 22.0, cy0 + 16.0), 3.0, rgba(c, 1.0));
        p.text(Font::ui(13.0), (x + 28.0, cy0 + 8.0), t, muted);
        x += 50.0 + p.measure(Font::ui(13.0), t);
    }
    let (px0, px1, py0, py1) = (cx0 + 46.0, cx0 + cw - 14.0, cy0 + 34.0, cy0 + ch - 14.0);
    for (f, lab) in [(0.0, "0%"), (0.5, "50%"), (1.0, "100%")] {
        let y = py1 - (py1 - py0) * f;
        p.line((px0, y), (px1, y), 1.0, rgba(LINE_C, 1.0));
        p.text(Font::ui(11.0), (cx0 + 10.0, y - 7.0), lab, muted);
    }
    let at = |i: usize, v: f32| (px0 + (px1 - px0) * i as f32 / (HISTORY - 1) as f32, py1 - (py1 - py0) * v);
    // fully-associative first, the victim cache on top
    for (k, c, wd) in [(2usize, ORANGE, 2.0), (0, GRAY, 2.0), (1, BLUE, 3.0)] {
        let pts: Vec<(f32, f32)> = d.history.iter().enumerate().map(|(i, v)| at(i, v[k])).collect();
        for pair in pts.windows(2) {
            p.line(pair[0], pair[1], wd, rgba(c, 1.0));
        }
    }
    if d.history.is_empty() {
        p.text(Font::ui(13.0), (px0 + 10.0, (py0 + py1) / 2.0 - 8.0), &format!("The first point appears after {SAMPLE} accesses."), muted);
    }
}

fn arrow(p: &mut Painter<'_>, a: (f32, f32), b: (f32, f32), c: Color) {
    p.line(a, b, 2.5, c);
    let s = if b.0 > a.0 { -1.0 } else { 1.0 };
    p.line(b, (b.0 + s * 8.0, b.1 - 5.0), 2.5, c);
    p.line(b, (b.0 + s * 8.0, b.1 + 5.0), 2.5, c);
}

impl App for Demo {
    fn ui(&mut self, ui: &mut Ui<'_>) {
        self.advance();
        ui.row().w_fill().h_fill().children(|ui| {
            self.panel(ui);
            let d = &*self;
            ui.canvas(Sizing::FILL, Sizing::FILL).paint(|p| draw(p, d));
        });
        if self.playing {
            ui.request_repaint();
        }
    }
}

// ---------------------------------------------------------------------------------------------------------------

fn snapshot(path: &str, accesses: u64, pattern: usize, entries: u32, k: u32) -> Result<(), Box<dyn std::error::Error>> {
    let mut demo = Demo::new();
    demo.pattern = pattern.min(PATTERNS.len() - 1);
    demo.entries = entries.min(MAX_VC as u32);
    demo.k = k.clamp(2, 8);
    demo.reset();
    for _ in 0..accesses {
        demo.step();
    }
    let t = &demo.trio;
    eprintln!(
        "{}: {} accesses, misses DM {} / DM+VC({}) {} / FA {}, victim hits {}, conflict removed {}",
        PATTERNS[demo.pattern].1,
        demo.next,
        t.dm.misses,
        demo.entries,
        t.vc.misses,
        t.fa.misses,
        t.vc.vc_hits,
        t.conflict_removed().map_or("n/a".to_string(), |f| format!("{:.1}%", f * 100.0))
    );
    let mut target = Offscreen::new(1280.0, 780.0, 2.0)?;
    let mut ctx = Context::new(Theme::light());
    for _ in 0..3 {
        ctx.frame(&mut target, &mut demo);
    }
    let snap = target.snapshot();
    let mut rgb = Vec::with_capacity(snap.pixels.len() * 3);
    for px in &snap.pixels {
        rgb.extend_from_slice(&[(px >> 16) as u8, (px >> 8) as u8, *px as u8]);
    }
    let f = std::fs::File::create(path)?;
    let mut enc = png::Encoder::new(std::io::BufWriter::new(f), snap.width, snap.height);
    enc.set_color(png::ColorType::Rgb);
    enc.set_depth(png::BitDepth::Eight);
    enc.write_header()?.write_image_data(&rgb)?;
    Ok(())
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let args: Vec<String> = std::env::args().collect();
    if args.len() >= 3 && args[1] == "--snapshot" {
        let num = |i: usize, default: u64| args.get(i).and_then(|s| s.parse().ok()).unwrap_or(default);
        return snapshot(&args[2], num(3, 3000), num(4, 0) as usize, num(5, 4) as u32, num(6, 4) as u32);
    }
    let options = Options::new("Victim Cache Live").size(1280, 780).min_size(1000, 640);
    cpui::run(options, Demo::new())?;
    Ok(())
}
