#pragma once

#include <stdint.h>

namespace go2 {

// Tuned on the robot: time the bright band takes to move one column, and its width.
constexpr uint32_t SIREN_STEP_MS = 40;
constexpr int SIREN_BAND_COLUMNS = 4;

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

// First 0-based column of the bright band; it sweeps to the far end and back.
int sirenBandStart(uint32_t elapsedMs, int columnCount);

}  // namespace go2
