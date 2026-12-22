// SPDX-License-Identifier: BSD-2-Clause-Patent
// Ported from 7promac drivers/soc/adsp/PmicSnapshot.h (commit 6a70da6).
#pragma once
#include <stdint.h>

namespace muyuadsp {
struct PmicGlinkSnapshot {
  uint64_t epoch = 0;
  uint32_t generation = 0;
  uint32_t ucsiStatusSeq = 0;
  uint64_t ucsiStatusAtMs = 0;
  bool channelUp = false;
  bool panEnabled = false;
  bool panSilent = false;
  bool panSeen = false;
  uint8_t panOrientation = 0;   // 0 unknown, 1 CC1/normal, 2 CC2/reverse
  uint8_t panMux = 0;
  uint16_t panSvid = 0;
  bool ucsiReady = false;
  bool ucsiFailed = false;
  uint16_t ucsiVersion = 0;
  bool ucsiConnected = false;
  bool ucsiProvider = false;
  uint8_t ucsiPartnerType = 0;
  uint8_t ucsiPowerMode = 0;
  uint8_t ucsiOrientation = 0;       // 0 unknown, 1 CC1/normal, 2 CC2/reverse
  uint8_t ucsiStatusBytes = 0;
  uint8_t ucsiStatusRaw[16] = {};
  uint8_t effectiveOrientation = 0;  // ucsiOrientation (when 2.x/valid) else panOrientation
  uint32_t panNotifies = 0;
  uint32_t panAcks = 0;
  uint32_t ucsiNotifies = 0;
  uint32_t ucsiCommands = 0;
  uint32_t ucsiErrors = 0;
  uint32_t mcaMessages = 0;
  uint32_t txCount = 0;
  uint32_t rxCount = 0;
};

}  // namespace muyuadsp
