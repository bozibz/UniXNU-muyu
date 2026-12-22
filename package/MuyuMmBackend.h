// SPDX-License-Identifier: BSD-2-Clause-Patent
// Binds the shared multimedia votes (PianoMmVotes.h) to this board:
//   - address/arc_level: the AOP command-db snapshot (mxc.lvl and mmcx.lvl on
//     the ARC slave, MM1 on the BCM slave), read with the helper's own walker;
//   - send: one MuyuRpmhRscBatch transaction on apps DRV-2 (package/MuyuRpmhRsc.c);
//   - sleep_ms: the caller's (IOSleep in the kernel, nothing in a host test).
// The words are the caller's: piano_mm_votes_owner and piano_mm_votes[32] must
// have exactly one definition in the image (docs/POWER-PORT-AUDIT.md section 2.2).
#ifndef MUYU_MM_BACKEND_H
#define MUYU_MM_BACKEND_H

#include "MuyuRpmhRsc.h"
#include "PianoMmVotes.h"
#include <string.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    PianoMmVotes votes;
    PianoMmVotesOps ops;
    const uint8_t *cmd_db;
    uint32_t cmd_db_bytes;
    const MuyuRpmhRscIo *io;
    unsigned have;
    void (*sleep_ms)(void *context, uint32_t ms);
    void *sleep_context;
    PianoMmArc arcs[PIANO_MM_RESOURCES];   // the rails' level tables (MM1 has none)
    uint32_t addresses[PIANO_MM_RESOURCES];
} MuyuMmBackend;

static inline uint32_t muyu_mm_backend_address(void *context, unsigned resource)
{
    const MuyuMmBackend *b = (const MuyuMmBackend *)context;
    return b && resource < PIANO_MM_RESOURCES ? b->addresses[resource] : 0;
}

static inline int muyu_mm_backend_arc_level(void *context, unsigned resource, uint32_t vlvl, uint32_t *hlvl)
{
    const MuyuMmBackend *b = (const MuyuMmBackend *)context;
    if (!b || !hlvl || resource >= PIANO_MM_RESOURCES) return -1;
    return piano_mm_arc_level(&b->arcs[resource], vlvl, hlvl);
}

// One DRV-2 batch; 0 or a negative error (PianoMmVotes only needs nonzero).
static inline int muyu_mm_backend_send(void *context, const PianoMmCmd *cmds, unsigned count)
{
    MuyuMmBackend *b = (MuyuMmBackend *)context;
    MuyuRpmhRscCmd batch[PIANO_MM_RESOURCES];
    MuyuRpmhRscResult result;
    if (!b || !cmds || !count || count > PIANO_MM_RESOURCES) return -1;
    for (unsigned i = 0; i < count; ++i) {
        batch[i].address = cmds[i].addr;
        batch[i].data = cmds[i].data;
    }
    const MuyuRpmhRscStatus st = MuyuRpmhRscBatch(b->io, b->have, batch, count, &result);
    return st == MuyuRpmhRscSuccess ? 0 : -(int)st;
}

static inline void muyu_mm_backend_sleep(void *context, uint32_t ms)
{
    MuyuMmBackend *b = (MuyuMmBackend *)context;
    if (b && b->sleep_ms) b->sleep_ms(b->sleep_context, ms);
}

// Reads the three resources from the cmd-db and fills the votes. The caller
// supplies the shared words, this kext's tag, its client slot and the DRV-2
// peer. Returns 0, or -1 when the cmd-db lacks a resource or is malformed.
static inline int muyu_mm_backend_init(MuyuMmBackend *b, volatile uint32_t *words, volatile uint32_t *lock, uint32_t tag,
                                       unsigned client, const uint8_t *cmd_db, uint32_t cmd_db_bytes,
                                       const MuyuRpmhRscIo *io, unsigned have,
                                       void (*sleep_ms)(void *context, uint32_t ms), void *sleep_context)
{
    if (!b || !words || !lock || !tag || client >= PIANO_MM_CLIENTS || !cmd_db || !io || !sleep_ms) return -1;
    memset(b, 0, sizeof *b);
    b->cmd_db = cmd_db;
    b->cmd_db_bytes = cmd_db_bytes;
    b->io = io;
    b->have = have;
    b->sleep_ms = sleep_ms;
    b->sleep_context = sleep_context;
    if (piano_mm_cmd_db_arc(cmd_db, cmd_db_bytes, "mxc.lvl", &b->arcs[PIANO_MM_MXC]) != 0) return -1;
    if (piano_mm_cmd_db_arc(cmd_db, cmd_db_bytes, "mmcx.lvl", &b->arcs[PIANO_MM_MMCX]) != 0) return -1;
    if (piano_mm_cmd_db(cmd_db, cmd_db_bytes, "MM1", PIANO_MM_SLAVE_BCM, &b->addresses[PIANO_MM_MM1], 0, 0) != 0) return -1;
    b->addresses[PIANO_MM_MXC] = b->arcs[PIANO_MM_MXC].addr;
    b->addresses[PIANO_MM_MMCX] = b->arcs[PIANO_MM_MMCX].addr;
    b->ops.context = b;
    b->ops.address = muyu_mm_backend_address;
    b->ops.arc_level = muyu_mm_backend_arc_level;
    b->ops.send = muyu_mm_backend_send;
    b->ops.sleep_ms = muyu_mm_backend_sleep;
    b->ops.report = 0;
    b->votes.words = words;
    b->votes.lock = lock;
    b->votes.tag = tag;
    b->votes.client = client;
    b->votes.bound_ms = 0;
    b->votes.ops = &b->ops;
    return 0;
}

#ifdef __cplusplus
}
#endif

#endif // MUYU_MM_BACKEND_H
