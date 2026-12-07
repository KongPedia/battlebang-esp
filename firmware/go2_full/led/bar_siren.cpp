#include "go2_full/led/bar_siren.h"

namespace go2 {

void BarSiren::start(uint16_t durationMs, uint32_t now) {
  active_ = true;
  startedMs_ = now;
  deadlineMs_ = now + durationMs;
}

bool BarSiren::stop() {
  const bool wasActive = active_;
  active_ = false;
  return wasActive;
}

bool BarSiren::expire(uint32_t now) {
  if (!active_ || static_cast<int32_t>(now - deadlineMs_) < 0) return false;
  active_ = false;
  return true;
}

int sirenBandStart(uint32_t elapsedMs, int columnCount) {
  const int travel = columnCount - SIREN_BAND_COLUMNS;
  if (travel <= 0) return 0;
  const int phase = static_cast<int>((elapsedMs / SIREN_STEP_MS) % static_cast<uint32_t>(2 * travel));
  return phase <= travel ? phase : 2 * travel - phase;
}

}  // namespace go2
