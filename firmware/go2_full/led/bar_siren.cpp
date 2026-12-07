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

bool sirenLit(uint32_t elapsedMs) {
  return (elapsedMs / SIREN_BLINK_MS) % 2 == 0;
}

}  // namespace go2
