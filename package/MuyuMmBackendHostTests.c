// SPDX-License-Identifier: BSD-2-Clause-Patent
// Host tests of MuyuMmBackend.h: PianoMmVotes driven through this board's
// command-db walker and MuyuRpmhRscBatch, against a software DRV-2 model.
// Nothing here touches hardware.
#include "MuyuMmBackend.h"
#include <stdio.h>
#include <string.h>

static int failures;
#define CHECK(c) do { if (!(c)) { printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #c); ++failures; } } while (0)

#define TCS_BASE MUYU_RSC_TCS_BASE_OFFSET
#define TCS(i) (TCS_BASE + MUYU_RSC_TCS_OFFSET * (i))
#define SLOTS 4

struct model {
    uint32_t rsc_id, prnt, irq_enable;
    struct {
        uint32_t wait, control, status, enable;
        uint32_t msgid[SLOTS], addr[SLOTS], data[SLOTS], cmd_status[SLOTS];
    } tcs[3];
    unsigned pending_ack, pending_tcs, pending_count;
    uint32_t triggered_wait, triggered_enable;   // the TCS state at the last trigger (the driver clears it after)
};

static void idle_model(struct model *m) {
    memset(m, 0, sizeof *m);
    m->rsc_id = 3u << 16;
    m->prnt = (16u << 27) | (8u << 12);
    m->irq_enable = 0x1ffu;
    for (unsigned i = 0; i < 3; ++i) m->tcs[i].status = 1;
}

static int rd(void *c, unsigned window, uint32_t off, uint32_t *out) {
    struct model *m = c;
    if (window != MUYU_RSC_WINDOW) return -1;
    if (off == 0) { *out = m->rsc_id; return 0; }
    if (off == MUYU_RSC_DRV_PRNT_CHLD_CONFIG) { *out = m->prnt; return 0; }
    if (off < TCS_BASE) return -1;
    unsigned i = (off - TCS_BASE) / MUYU_RSC_TCS_OFFSET, r = (off - TCS_BASE) % MUYU_RSC_TCS_OFFSET;
    if (i >= 3) return -1;
    if (r < 0x10) { if (r == 0x00) { *out = m->irq_enable; return 0; } if (r == 0x04 || r == 0x08) { *out = 0; return 0; } return -1; }
    switch (r) {
    case MUYU_RSC_CMD_WAIT_FOR_CMPL: *out = m->tcs[i].wait; return 0;
    case MUYU_RSC_CONTROL: *out = m->tcs[i].control; return 0;
    case MUYU_RSC_STATUS: *out = m->tcs[i].status; return 0;
    case MUYU_RSC_CMD_ENABLE: *out = m->tcs[i].enable; return 0;
    }
    if (r >= MUYU_RSC_CMD_MSGID && r < MUYU_RSC_CMD_MSGID + 4 * MUYU_RSC_CMD_OFFSET) {
        unsigned slot = (r - MUYU_RSC_CMD_MSGID) / MUYU_RSC_CMD_OFFSET, field = (r - MUYU_RSC_CMD_MSGID) % MUYU_RSC_CMD_OFFSET;
        if (slot >= SLOTS) return -1;
        switch (field) {
        case 0: *out = m->tcs[i].msgid[slot]; return 0;
        case 4: *out = m->tcs[i].addr[slot]; return 0;
        case 8: *out = m->tcs[i].data[slot]; return 0;
        case 12: *out = m->tcs[i].cmd_status[slot]; return 0;
        }
    }
    return -1;
}

static int wr(void *c, unsigned window, uint32_t off, uint32_t val) {
    struct model *m = c;
    if (window != MUYU_RSC_WINDOW) return -1;
    if (off == 0) { m->rsc_id = val; return 0; }
    if (off == MUYU_RSC_DRV_PRNT_CHLD_CONFIG) { m->prnt = val; return 0; }
    if (off < TCS_BASE) return -1;
    unsigned i = (off - TCS_BASE) / MUYU_RSC_TCS_OFFSET, r = (off - TCS_BASE) % MUYU_RSC_TCS_OFFSET;
    if (i >= 3) return -1;
    if (r < 0x10) { if (r == 0x00) { m->irq_enable = val; return 0; } if (r == 0x08) return 0; return -1; }
    switch (r) {
    case MUYU_RSC_CMD_WAIT_FOR_CMPL: m->tcs[i].wait = val; return 0;
    case MUYU_RSC_CONTROL:
        m->tcs[i].control = val;
        if ((val & MUYU_RSC_CONTROL_TRIGGER) && (val & MUYU_RSC_CONTROL_ENABLE)) {
            m->pending_ack = 1; m->pending_tcs = i; m->pending_count = 0;
            for (uint32_t w = m->tcs[i].wait; w; w &= w - 1) ++m->pending_count;
            m->triggered_wait = m->tcs[i].wait;
            m->triggered_enable = m->tcs[i].enable;
            for (unsigned s = 0; s < SLOTS; ++s) m->tcs[i].cmd_status[s] = 0;   // a fresh TCS starts with no completion
            m->tcs[i].status = 0;
        }
        return 0;
    case MUYU_RSC_STATUS: m->tcs[i].status = val; return 0;
    case MUYU_RSC_CMD_ENABLE: m->tcs[i].enable = val; return 0;
    }
    if (r >= MUYU_RSC_CMD_MSGID && r < MUYU_RSC_CMD_MSGID + 4 * MUYU_RSC_CMD_OFFSET) {
        unsigned slot = (r - MUYU_RSC_CMD_MSGID) / MUYU_RSC_CMD_OFFSET, field = (r - MUYU_RSC_CMD_MSGID) % MUYU_RSC_CMD_OFFSET;
        if (slot >= SLOTS) return -1;
        switch (field) {
        case 0: m->tcs[i].msgid[slot] = val; return 0;
        case 4: m->tcs[i].addr[slot] = val; return 0;
        case 8: m->tcs[i].data[slot] = val; return 0;
        case 12: m->tcs[i].cmd_status[slot] = val; return 0;
        }
    }
    return -1;
}

static unsigned g_delays;
static void delay_us(void *c, unsigned us) {
    struct model *m = c;
    (void)us;
    ++g_delays;
    if (m->pending_ack) {
        for (unsigned i = 0; i < m->pending_count; ++i) m->tcs[m->pending_tcs].cmd_status[i] = MUYU_RSC_CMD_STATUS_ACK;
        m->tcs[m->pending_tcs].status = 1;
        m->pending_ack = 0;
    }
}

static unsigned g_sleeps;
static void sleep_ms(void *context, uint32_t ms) { (void)context; (void)ms; ++g_sleeps; }

static void put16(uint8_t *p, uint16_t v) { p[0] = (uint8_t)v; p[1] = (uint8_t)(v >> 8); }
static void put32(uint8_t *p, uint32_t v) { put16(p, (uint16_t)v); put16(p + 2, (uint16_t)(v >> 16)); }
// The cmd-db id field is 8 bytes, NUL padded; never read past the string's own NUL.
static void id8(uint8_t *p, const char *id) {
    unsigned i = 0;
    for (; i < 8 && id[i]; ++i) p[i] = (uint8_t)id[i];
    for (; i < 8; ++i) p[i] = 0;
}

static const uint16_t MXC_LEVELS[] = {0, 0x10, 0x30, 0x40, 0x80, 0x140};
static const uint16_t MMCX_LEVELS[] = {0, 0x30, 0x38, 0x40, 0x60, 0x140};

// Slave 3: mxc.lvl at 0x30010, mmcx.lvl at 0x30020. Slave 5: MM1 at 0x50040.
static void build_db(uint8_t *db, size_t bytes) {
    memset(db, 0, bytes);
    put32(db, 1u);
    put32(db + 4, MUYU_RSC_CMD_DB_MAGIC);
    put16(db + 8, 3), put16(db + 10, 0), put16(db + 12, 72), put16(db + 14, 2);
    put16(db + 24, 5), put16(db + 26, 48), put16(db + 28, 0), put16(db + 30, 1);
    uint8_t *e = db + 144;
    id8(e, "mxc.lvl"); put32(e + 16, 0x00030010u); put16(e + 20, sizeof MXC_LEVELS); put16(e + 22, 0);
    e += 24;
    id8(e, "mmcx.lvl"); put32(e + 16, 0x00030020u); put16(e + 20, sizeof MMCX_LEVELS); put16(e + 22, 12);
    e += 24;
    id8(e, "MM1"); put32(e + 16, 0x00050040u); put16(e + 20, 0); put16(e + 22, 0);
    for (unsigned i = 0; i < sizeof MXC_LEVELS / 2; ++i) put16(db + 216 + 2 * i, MXC_LEVELS[i]);
    for (unsigned i = 0; i < sizeof MMCX_LEVELS / 2; ++i) put16(db + 228 + 2 * i, MMCX_LEVELS[i]);
}

static void test_votes(void) {
    struct model m;
    uint8_t db[512];
    volatile uint32_t words[PIANO_MM_WORDS] = {0};
    volatile uint32_t lock = 0;
    MuyuRpmhRscIo io = { &m, rd, wr, delay_us };
    MuyuMmBackend b;

    idle_model(&m);
    build_db(db, sizeof db);
    CHECK(muyu_mm_backend_init(&b, words, &lock, 0x56494445u, PIANO_MM_VIDEO, db, sizeof db, &io,
                               1u << MUYU_RSC_WINDOW, sleep_ms, 0) == 0);

    // Rails up: one batch, mxc then mmcx, each at the first hlvl that reaches the vlvl.
    CHECK(piano_mm_votes_rails(&b.votes, 0x80, 0x40) == 0);
    CHECK(m.tcs[0].addr[0] == 0x30010u && m.tcs[0].data[0] == 4u);
    CHECK(m.tcs[0].addr[1] == 0x30020u && m.tcs[0].data[1] == 3u);
    CHECK(m.triggered_wait == 3u && m.triggered_enable == 3u);
    CHECK(lock == 0 && g_delays >= 1);
    CHECK(words[PIANO_MM_TRANSACTIONS] == 1u);

    // The bus: MM1's BCM word through the same transport.
    CHECK(piano_mm_votes_bus(&b.votes, 1) == 0);
    CHECK(m.tcs[0].addr[0] == 0x50040u && m.tcs[0].data[0] == PIANO_MM_BCM_ON);
    CHECK(words[PIANO_MM_TRANSACTIONS] == 2u);

    // Rails down: only what changed (both were sent) goes back to 0.
    CHECK(piano_mm_votes_rails(&b.votes, 0, 0) == 0);
    CHECK(m.tcs[0].data[0] == 0u && m.tcs[0].data[1] == 0u);
    CHECK(words[PIANO_MM_TRANSACTIONS] == 3u);

    // A floor keeps mmcx up on the last release, and is voted even with no need.
    b.votes.floor[PIANO_MM_MMCX] = 0x140;
    CHECK(piano_mm_votes_rails(&b.votes, 0, 0) == 0);
    CHECK(m.tcs[0].addr[0] == 0x30020u && m.tcs[0].data[0] == 5u);
    CHECK(piano_mm_votes_bus(&b.votes, 0) == 0 && m.tcs[0].data[0] == PIANO_MM_BCM_OFF);

    // The words say what DRV-2 was told.
    CHECK(words[piano_mm_sent_index(PIANO_MM_MXC)] == 0u);
    CHECK(words[piano_mm_sent_index(PIANO_MM_MMCX)] == 5u);
    CHECK(words[piano_mm_sent_index(PIANO_MM_MM1)] == PIANO_MM_BCM_OFF);
    CHECK(lock == 0);
}

// Two clients (video and camera) over one set of words and one DRV-2 model: the
// vote sent is the maximum of the needs, and a release never drops the other's.
static void test_two_clients(void) {
    struct model m;
    uint8_t db[512];
    volatile uint32_t words[PIANO_MM_WORDS] = {0};
    volatile uint32_t lock = 0;
    MuyuRpmhRscIo io = { &m, rd, wr, delay_us };
    MuyuMmBackend a, b;

    idle_model(&m);
    build_db(db, sizeof db);
    CHECK(muyu_mm_backend_init(&a, words, &lock, 0x56494445u, PIANO_MM_VIDEO, db, sizeof db, &io,
                               1u << MUYU_RSC_WINDOW, sleep_ms, 0) == 0);
    CHECK(muyu_mm_backend_init(&b, words, &lock, 0x43414d31u, PIANO_MM_CAMERA, db, sizeof db, &io,
                               1u << MUYU_RSC_WINDOW, sleep_ms, 0) == 0);

    CHECK(piano_mm_votes_rails(&a.votes, 0x80, 0x40) == 0);
    CHECK(m.tcs[0].data[0] == 4u && m.tcs[0].data[1] == 3u);
    CHECK(piano_mm_votes_rails(&b.votes, 0x140, 0x60) == 0);
    CHECK(m.tcs[0].data[0] == 5u && m.tcs[0].data[1] == 4u);   // the maximum of the needs
    CHECK(words[PIANO_MM_TRANSACTIONS] == 2u);

    // The video client releases: the camera still holds both, so nothing changes and nothing is sent.
    CHECK(piano_mm_votes_rails(&a.votes, 0, 0) == 0);
    CHECK(piano_mm_holders(&b.votes, PIANO_MM_MXC) == 1u << PIANO_MM_CAMERA);
    CHECK(words[PIANO_MM_TRANSACTIONS] == 2u);

    // The last release votes both rails off.
    CHECK(piano_mm_votes_rails(&b.votes, 0, 0) == 0);
    CHECK(m.tcs[0].data[0] == 0u && m.tcs[0].data[1] == 0u);
    CHECK(words[PIANO_MM_TRANSACTIONS] == 3u);
    CHECK(lock == 0 && words[piano_mm_sent_index(PIANO_MM_MXC)] == 0u);
}

static void test_init_failures(void) {
    struct model m;
    uint8_t db[512];
    volatile uint32_t words[PIANO_MM_WORDS] = {0};
    volatile uint32_t lock = 0;
    MuyuRpmhRscIo io = { &m, rd, wr, delay_us };
    MuyuMmBackend b;
    idle_model(&m);
    build_db(db, sizeof db);
    CHECK(muyu_mm_backend_init(&b, words, &lock, 0x56494445u, PIANO_MM_CLIENTS, db, sizeof db, &io, 1u,
                               sleep_ms, 0) == -1);       // bad client slot
    CHECK(muyu_mm_backend_init(&b, words, &lock, 0, PIANO_MM_VIDEO, db, sizeof db, &io, 1u,
                               sleep_ms, 0) == -1);       // no tag
    id8(db + 192, "XXX");                               // the MM1 entry renamed
    CHECK(muyu_mm_backend_init(&b, words, &lock, 0x56494445u, PIANO_MM_VIDEO, db, sizeof db, &io, 1u,
                               sleep_ms, 0) == -1);
    build_db(db, sizeof db);
    CHECK(muyu_mm_backend_init(&b, words, &lock, 0x56494445u, PIANO_MM_VIDEO, db, 100, &io, 1u,
                               sleep_ms, 0) == -1);       // truncated cmd-db
}

int main(void) {
    test_votes();
    test_two_clients();
    test_init_failures();
    if (failures) {
        printf("MuyuMmBackend host tests: %d failure(s)\n", failures);
        return 1;
    }
    printf("MuyuMmBackend host tests OK\n");
    return 0;
}
