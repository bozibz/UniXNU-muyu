// SPDX-License-Identifier: BSD-2-Clause-Patent
// Host tests of the Bluetooth stable local address (package/Address.h): validity rules and the
// domain-separated FNV-1a derivation (deterministic golden values, local bit set, multicast clear).
//   c++ -std=c++20 -Wall -Wextra -Werror -I. AddressHostTests.cpp -o bt_address_host && ./bt_address_host
#include "Address.h"
#include <cstdio>
#include <cstring>

static int failures;
#define CHECK(c) do { if (!(c)) { std::printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #c); ++failures; } } while (0)

using sm8750bt::addressValid;
using sm8750bt::deriveAddress;

static void testValid()
{
    const uint8_t good[6] = {0xd2, 0xcd, 0x6d, 0xd5, 0x09, 0xa0};
    const uint8_t multicast[6] = {0xd3, 0xcd, 0x6d, 0xd5, 0x09, 0xa0};
    const uint8_t zero[6] = {0, 0, 0, 0, 0, 0};
    const uint8_t ones[6] = {0xff, 0xff, 0xff, 0xff, 0xff, 0xff};
    CHECK(addressValid(good));
    CHECK(!addressValid(nullptr));
    CHECK(!addressValid(multicast));   // bit 0 of the first byte set
    CHECK(!addressValid(zero));
    CHECK(!addressValid(ones));
}

static void testDerive()
{
    const uint8_t seed[8] = {1, 2, 3, 4, 5, 6, 7, 8};
    const uint8_t seed2[8] = {0xde, 0xad, 0xbe, 0xef, 0, 0, 0, 0};
    const uint8_t zero[8] = {};
    uint8_t a[6] = {}, b[6] = {};
    // Golden values from the domain-separated FNV-1a ("unixnu-bluetooth" then the seed).
    const uint8_t wantA[6] = {0xd2, 0xcd, 0x6d, 0xd5, 0x09, 0xa0};
    const uint8_t wantB[6] = {0xb6, 0xd2, 0x5c, 0x4c, 0x96, 0xe0};
    CHECK(deriveAddress(seed, sizeof seed, a));
    CHECK(std::memcmp(a, wantA, 6) == 0);
    CHECK(deriveAddress(seed2, sizeof seed2, b));
    CHECK(std::memcmp(b, wantB, 6) == 0);
    CHECK(std::memcmp(a, b, 6) != 0);                 // different seeds, different addresses
    CHECK((a[0] & 1u) == 0 && (a[0] & 2u) == 2u);     // unicast, locally administered
    CHECK(addressValid(a) && addressValid(b));
    // Deterministic: the same seed gives the same address.
    uint8_t again[6] = {};
    CHECK(deriveAddress(seed, sizeof seed, again) && std::memcmp(again, a, 6) == 0);
    // Refusals: no seed, too few bytes, no output, an all-zero seed.
    CHECK(!deriveAddress(nullptr, 8, a));
    CHECK(!deriveAddress(seed, 7, a));
    CHECK(!deriveAddress(seed, sizeof seed, nullptr));
    CHECK(!deriveAddress(zero, sizeof zero, a));
}

int main()
{
    testValid();
    testDerive();
    if (failures) {
        std::printf("Address host tests: %d failure(s)\n", failures);
        return 1;
    }
    std::printf("Address host tests OK\n");
    return 0;
}
