/*
 * ECE 401 project: victim caching (N. P. Jouppi, ISCA 1990).
 *
 * VictimTags = a direct-mapped tag/data array plus a small fully-associative
 * LRU "victim cache" (VC) behind it, both owned by the same gem5 cache.
 *
 *  - A line evicted from the direct-mapped (DM) array is not thrown away but
 *    moved into the VC; only the LRU line of the VC actually leaves the cache.
 *  - An access that misses the DM array but hits the VC swaps the two lines
 *    (the VC line moves into its DM slot, the DM occupant into the VC slot)
 *    and costs `swap_latency` extra cycles.
 *  - A line is never present in both arrays.
 *
 * Implementation notes:
 *  - Both arrays hold *pointers* to CacheBlk objects. A swap exchanges
 *    pointers, so a line keeps living in the same CacheBlk object (its data,
 *    coherence bits and readiness time travel with it).
 *  - Because VC lines are still lines of *this* cache, BaseCache's coherence,
 *    snoop, MSHR and write-back logic apply to them unchanged; findBlock()
 *    simply searches both arrays.
 *  - Tags are full block addresses (as in FALRU), so a line's tag does not
 *    depend on which array it currently sits in.
 *  - With vc_entries = 0 this behaves exactly like a direct-mapped cache.
 */

#ifndef __MEM_CACHE_TAGS_VICTIM_TAGS_HH__
#define __MEM_CACHE_TAGS_VICTIM_TAGS_HH__

#include <cstdint>
#include <functional>
#include <memory>
#include <vector>

#include "base/statistics.hh"
#include "base/types.hh"
#include "mem/cache/cache_blk.hh"
#include "mem/cache/tags/base.hh"
#include "mem/packet.hh"
#include "params/VictimTags.hh"

namespace gem5
{

class VictimTags : public BaseTags
{
  protected:
    /** Number of direct-mapped entries (= sets). */
    const unsigned numSets;
    /** Number of fully-associative victim-cache entries. */
    const unsigned vcEntries;
    /** Extra cycles for a hit that is served from the victim cache. */
    const Cycles swapLatency;
    /** log2(block size). */
    const unsigned setShift;
    /** Run checkInvariants() after every state change (slow; for tests). */
    const bool checkInvariantsEnabled;

    /** Owning storage: numSets DM blocks followed by vcEntries VC blocks. */
    std::vector<CacheBlk> blkStorage;
    /** Data storage for the VC blocks (DM data lives in BaseTags::dataBlks). */
    std::unique_ptr<uint8_t[]> vcData;

    /** dm[s]: the block currently occupying direct-mapped set s. */
    std::vector<CacheBlk *> dm;
    /** vc[i]: the block currently occupying victim-cache slot i. */
    std::vector<CacheBlk *> vc;
    /** LRU stamps of the VC slots (larger = more recently used). */
    std::vector<uint64_t> vcStamp;
    uint64_t stampCounter = 0;

    struct VictimStats : public statistics::Group
    {
        VictimStats(statistics::Group *parent);

        /** Accesses that missed the DM array but hit the victim cache. */
        statistics::Scalar hits;
        /** Valid lines moved from the DM array into the VC on a fill. */
        statistics::Scalar insertions;
    } victimStats;

    unsigned setOf(Addr addr) const
    {
        return (addr >> setShift) & (numSets - 1);
    }

    /** Index of the VC slot holding blk, or -1 if blk is not in the VC. */
    int vcSlotOf(const CacheBlk *blk) const;

    /** Slot to replace in the VC: an invalid one if any, else true LRU. */
    unsigned vcVictimSlot() const;

    /** Mark a VC slot as most recently used. */
    void touchVC(unsigned slot) { vcStamp[slot] = ++stampCounter; }

    /** Debug-only consistency check (see victim_tags.cc). */
    void checkInvariants() const;

  public:
    PARAMS(VictimTags);
    VictimTags(const Params &p);

    void tagsInit() override;

    CacheBlk *findBlock(const CacheBlk::KeyType &key) const override;
    ReplaceableEntry *findBlockBySetAndWay(int set, int way) const override;

    CacheBlk *accessBlock(const PacketPtr pkt, Cycles &lat) override;

    CacheBlk *findVictim(const CacheBlk::KeyType &key,
                         const std::size_t size,
                         std::vector<CacheBlk *> &evict_blks,
                         const uint64_t partition_id = 0) override;

    void insertBlock(const PacketPtr pkt, CacheBlk *blk) override;
    void invalidate(CacheBlk *blk) override;
    void moveBlock(CacheBlk *src_blk, CacheBlk *dest_blk) override;

    Addr extractTag(const Addr addr) const override { return blkAlign(addr); }
    Addr regenerateBlkAddr(const CacheBlk *blk) const override
    {
        return blk->getTag();
    }

    bool anyBlk(std::function<bool(CacheBlk &)> visitor) override;
};

} // namespace gem5

#endif // __MEM_CACHE_TAGS_VICTIM_TAGS_HH__
