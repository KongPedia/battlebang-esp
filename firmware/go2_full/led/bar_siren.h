#pragma once

#include <stdint.h>

namespace go2 {

// Tuned on the robot: the whole bar is red for SIREN_BLINK_MS, then dark for SIREN_BLINK_MS.
constexpr uint32_t SIREN_BLINK_MS = 120;

// Timed siren override for the HP bar. Pure timing state so it runs on the host.
class BarSiren {
 public:
  void start(uint16_t durationMs, uint32_t now);
  // Returns whether a siren was running.
  bool stop();
  // Ends the siren once its duration has elapsed; returns true on that transition.
  bool expire(uint32_t now);
  bool active() const { return active_; }
  uint32_t elapsedMs(uint32_t now) const { return now - startedMs_; }

 private:
  bool active_ = false;
  uint32_t startedMs_ = 0;
  uint32_t deadlineMs_ = 0;
};

// Whether the bar is lit red at this point of the blink; it starts lit.
bool sirenLit(uint32_t elapsedMs);

}  // namespace go2
