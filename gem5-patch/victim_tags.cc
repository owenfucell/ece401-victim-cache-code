/*
 * ECE 401 project: victim caching (N. P. Jouppi, ISCA 1990).
 * See victim_tags.hh for the organization and the design rationale.
 */

#include "mem/cache/tags/victim_tags.hh"

#include <cassert>
#include <unordered_set>

#include "base/intmath.hh"
#include "base/logging.hh"
#include "base/trace.hh"
#include "debug/VictimTags.hh"

namespace gem5
{

VictimTags::VictimTags(const Params &p)
    : BaseTags(p),
      numSets(p.size / p.block_size),
      vcEntries(p.vc_entries),
      swapLatency(p.swap_latency),
      setShift(floorLog2(p.block_size)),
      checkInvariantsEnabled(p.check_invariants),
      blkStorage(numSets + vcEntries),
      vcData(new uint8_t[std::max(1u, vcEntries) * p.block_size]),
      dm(numSets, nullptr),
      vc(vcEntries, nullptr),
      vcStamp(vcEntries, 0),
      victimStats(this)
{
    fatal_if(!isPowerOf2(blkSize) || blkSize < 4,
             "VictimTags: block size %d must be a power of two >= 4", blkSize);
    fatal_if(!isPowerOf2(numSets),
             "VictimTags: number of sets %d must be a power of two", numSets);
    fatal_if(p.assoc != 1,
             "VictimTags models a direct-mapped cache; set assoc=1 (got %d)",
             p.assoc);
    fatal_if(partitionManager,
             "VictimTags does not support cache partitioning policies");
}

void
VictimTags::tagsInit()
{
    // Tags are full block addresses, independent of the array a line is in.
    const auto tag_of = [this](Addr addr) { return blkAlign(addr); };

    for (unsigned s = 0; s < numSets; s++) {
        CacheBlk *blk = &blkStorage[s];
        blk->data = &dataBlks[blkSize * s];
        blk->registerTagExtractor(tag_of);
        blk->setPosition(s, 0);
        dm[s] = blk;
    }
    for (unsigned i = 0; i < vcEntries; i++) {
        CacheBlk *blk = &blkStorage[numSets + i];
        blk->data = &vcData[blkSize * i];
        blk->registerTagExtractor(tag_of);
        blk->setPosition(numSets, i);
        vc[i] = blk;
    }
}

int
VictimTags::vcSlotOf(const CacheBlk *blk) const
{
    for (unsigned i = 0; i < vcEntries; i++) {
        if (vc[i] == blk)
            return i;
    }
    return -1;
}

unsigned
VictimTags::vcVictimSlot() const
{
    assert(vcEntries > 0);
    unsigned victim = 0;
    for (unsigned i = 0; i < vcEntries; i++) {
        if (!vc[i]->isValid())
            return i;
        if (vcStamp[i] < vcStamp[victim])
            victim = i;
    }
    return victim;
}

CacheBlk *
VictimTags::findBlock(const CacheBlk::KeyType &key) const
{
    CacheBlk *blk = dm[setOf(key.address)];
    if (blk->match(key))
        return blk;
    for (CacheBlk *v : vc) {
        if (v->match(key))
            return v;
    }
    return nullptr;
}

ReplaceableEntry *
VictimTags::findBlockBySetAndWay(int set, int way) const
{
    // Sets [0, numSets) are the DM array (way 0); "set" numSets is the VC.
    if (set >= 0 && (unsigned)set < numSets && way == 0)
        return dm[set];
    if ((unsigned)set == numSets && way >= 0 && (unsigned)way < vcEntries)
        return vc[way];
    panic("VictimTags: no entry at set %d way %d", set, way);
}

CacheBlk *
VictimTags::accessBlock(const PacketPtr pkt, Cycles &lat)
{
    const CacheBlk::KeyType key{pkt->getAddr(), pkt->isSecure()};
    const unsigned set = setOf(key.address);

    // The DM tag and all VC tags are compared in parallel.
    stats.tagAccesses += 1 + vcEntries;
    lat = lookupLatency;

    CacheBlk *blk = dm[set];
    if (blk->match(key)) {
        stats.dataAccesses += 1;
        blk->increaseRefCount();
        return blk;
    }

    for (unsigned i = 0; i < vcEntries; i++) {
        if (!vc[i]->match(key))
            continue;

        // VC hit: swap the VC line with the DM occupant of its set.
        CacheBlk *hit = vc[i];
        CacheBlk *old = dm[set];
        DPRINTF(VictimTags, "VC hit %#x slot %d, swap with DM set %d (%s)\n",
                key.address, i, set,
                old->isValid() ? csprintf("%#x", old->getTag()) : "invalid");
        dm[set] = hit;
        vc[i] = old;
        hit->setPosition(set, 0);
        old->setPosition(numSets, i);
        // The line just displaced from the DM array is the most recent
        // victim. An invalid slot is the preferred victim regardless.
        touchVC(i);

        ++victimStats.hits;
        stats.dataAccesses += 2;     // read the VC line, write the DM line
        hit->increaseRefCount();
        lat = lookupLatency + swapLatency;
        if (checkInvariantsEnabled)
            checkInvariants();
        return hit;
    }

    return nullptr;
}

CacheBlk *
VictimTags::findVictim(const CacheBlk::KeyType &key, const std::size_t size,
                       std::vector<CacheBlk *> &evict_blks,
                       const uint64_t partition_id)
{
    // NOTE: must not modify any state. BaseCache may abandon the allocation
    // after this call (e.g. when the victim has an outstanding MSHR), so the
    // DM -> VC move is done in insertBlock().
    CacheBlk *occupant = dm[setOf(key.address)];
    CacheBlk *victim;
    if (!occupant->isValid() || vcEntries == 0) {
        // Free DM slot, or no VC: the DM occupant is what gets replaced.
        victim = occupant;
    } else {
        // The DM occupant will move into the VC, so the line that leaves
        // the cache is the VC's replacement victim.
        victim = vc[vcVictimSlot()];
    }
    evict_blks.push_back(victim);
    return victim;
}

void
VictimTags::insertBlock(const PacketPtr pkt, CacheBlk *blk)
{
    const unsigned set = setOf(pkt->getAddr());

    if (blk != dm[set]) {
        // blk is a VC slot freed by findVictim()/eviction. Move the current
        // DM occupant into that slot and put the new line in the DM slot.
        const int slot = vcSlotOf(blk);
        panic_if(slot < 0, "VictimTags: insert target is neither the DM "
                 "slot nor a VC slot");
        CacheBlk *old = dm[set];
        if (old->isValid()) {
            ++victimStats.insertions;
            DPRINTF(VictimTags, "DM set %d victim %#x -> VC slot %d\n", set,
                    old->getTag(), slot);
        }
        vc[slot] = old;
        dm[set] = blk;
        old->setPosition(numSets, slot);
        blk->setPosition(set, 0);
        touchVC(slot);
    }

    BaseTags::insertBlock(pkt, blk);
    stats.tagsInUse++;

    if (checkInvariantsEnabled)
        checkInvariants();
}

void
VictimTags::invalidate(CacheBlk *blk)
{
    BaseTags::invalidate(blk);
    stats.tagsInUse--;
    // An invalid VC slot is chosen before any valid one by vcVictimSlot(),
    // so no LRU update is needed here.
}

void
VictimTags::moveBlock(CacheBlk *src_blk, CacheBlk *dest_blk)
{
    // Only used by compressed caches.
    panic("VictimTags does not support moving blocks (compression)");
}

bool
VictimTags::anyBlk(std::function<bool(CacheBlk &)> visitor)
{
    for (CacheBlk *blk : dm) {
        if (visitor(*blk))
            return true;
    }
    for (CacheBlk *blk : vc) {
        if (visitor(*blk))
            return true;
    }
    return false;
}

void
VictimTags::checkInvariants() const
{
    // 1. dm and vc together are a permutation of the owned blocks.
    std::unordered_set<const CacheBlk *> seen;
    for (const CacheBlk *blk : dm)
        panic_if(!seen.insert(blk).second, "VictimTags: block in DM twice");
    for (const CacheBlk *blk : vc)
        panic_if(!seen.insert(blk).second, "VictimTags: block listed twice");
    panic_if(seen.size() != blkStorage.size(), "VictimTags: lost a block");

    // 2. DM lines sit in the set their address maps to.
    for (unsigned s = 0; s < numSets; s++) {
        const CacheBlk *blk = dm[s];
        panic_if(blk->isValid() && setOf(blk->getTag()) != s,
                 "VictimTags: line %#x in wrong DM set %d", blk->getTag(), s);
    }

    // 3. No line is present twice (DM vs VC, or twice in the VC).
    for (unsigned i = 0; i < vcEntries; i++) {
        const CacheBlk *v = vc[i];
        if (!v->isValid())
            continue;
        const CacheBlk *d = dm[setOf(v->getTag())];
        panic_if(d->isValid() && d->getTag() == v->getTag() &&
                 d->isSecure() == v->isSecure(),
                 "VictimTags: line %#x in both DM and VC", v->getTag());
        for (unsigned j = i + 1; j < vcEntries; j++) {
            const CacheBlk *w = vc[j];
            panic_if(w->isValid() && w->getTag() == v->getTag() &&
                     w->isSecure() == v->isSecure(),
                     "VictimTags: line %#x twice in VC", v->getTag());
        }
    }
}

VictimTags::VictimStats::VictimStats(statistics::Group *parent)
    : statistics::Group(parent, "victim"),
      ADD_STAT(hits, statistics::units::Count::get(),
               "Accesses that missed the direct-mapped array but hit the "
               "victim cache (served by a swap)"),
      ADD_STAT(insertions, statistics::units::Count::get(),
               "Valid lines moved from the direct-mapped array into the "
               "victim cache when a new line is filled (swaps on victim-cache "
               "hits are counted in 'hits')")
{
}

} // namespace gem5
