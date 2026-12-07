#include "go2_full/led/bar_display.h"

namespace go2 {

namespace {

constexpr uint32_t STARTUP_COLOR_MS = 2000;
constexpr uint32_t STARTUP_LOADING_MS = 2 * STARTUP_COLOR_MS;
constexpr uint32_t DIAGNOSTIC_TTL_MS = 10000;
constexpr uint32_t PIEZO_DISABLED_FRAME_MS = 90;
// Tuned on the robot: background red under the sweeping full-red band.
const CRGB SIREN_BACKGROUND_COLOR(24, 0, 0);
const CRGB SIREN_BAND_COLOR(255, 0, 0);

int groupsForFill(float fillRatio, int groupCount) {
  return constrain((int)(fillRatio * groupCount + 0.5f), 0, groupCount);
}

}  // namespace

void BarDisplay::begin(uint16_t brightness) {
  startupStartedMs_ = millis();
  startupLoading_ = true;
  FastLED.addLeds<WS2812B, HP_BAR_LED_PIN, RGB>(leds_, HP_BAR_NUM_LEDS);
  setBrightness(brightness);
  FastLED.setMaxPowerInVoltsAndMilliamps(LED_MAX_VOLTS, LED_MAX_MA);
  dirty_ = true;
}

void BarDisplay::tick(uint32_t now) {
  if (now - lastBlinkMs_ >= LED_BLINK_MS) {
    lastBlinkMs_ = now;
    blinkOn_ = !blinkOn_;
    dirty_ = true;
  }

  handleLocalFlashExpiry(now);
  handleRemoteExpiry(now);
  if (siren_.expire(now)) dirty_ = true;

  // A bench wiring check must never hide a dead/zero-HP indication.
  if ((diagnosticGroup_ > 0 || diagnosticPixel_ > 0) &&
      (localDown_ || (remoteActive_ && (remoteDown_ || remoteMode_ == "down")))) {
    clearDiagnostic();
  }

  if ((diagnosticGroup_ > 0 || diagnosticPixel_ > 0) && (int32_t)(now - diagnosticExpiresMs_) >= 0) {
    clearDiagnostic();
  }

  if (diagnosticGroup_ > 0 || diagnosticPixel_ > 0) {
    renderBlank();
    if (diagnosticGroup_ > 0) setHpBarGroup(diagnosticGroup_, CRGB::White);
    else leds_[diagnosticPixel_ - 1] = CRGB::White;
  } else if (startupLoading_ && !startupReady(now)) {
    renderStartupLoading(now);
  } else {
    if (startupLoading_) {
      startupLoading_ = false;
      dirty_ = true;
    }
    if (siren_.active()) {
      renderSiren(now);
    } else if (localDown_) {
      renderLocal(now);
    } else if (remoteActive_) {
      renderRemote(now);
    } else {
      renderLocal(now);
    }
    if (!siren_.active() && !piezoDetectionEnabled_ && !localDown_ &&
        !(remoteActive_ && (remoteDown_ || remoteMode_ == "down" || remoteMode_ == "disabled"))) {
      renderPiezoDisabled(now);
    }
  }
  showTick(now);
}

bool BarDisplay::startupReady(uint32_t now) const {
  return now - startupStartedMs_ >= STARTUP_LOADING_MS;
}

void BarDisplay::markDirty() {
  dirty_ = true;
}

void BarDisplay::setBrightness(uint16_t brightness) {
  if (brightness > 255) brightness = 255;
  FastLED.setBrightness(static_cast<uint8_t>(brightness));
  dirty_ = true;
}

void BarDisplay::setGroupCount(uint8_t count) {
  if (count < 1 || count > HP_BAR_MAX_GROUP_COUNT) return;
  groupCount_ = count;
  clearDiagnostic();
  dirty_ = true;
}

void BarDisplay::setColorOrder(uint8_t order) {
  if (order > 5) return;
  colorOrder_ = order;
  dirty_ = true;
}

void BarDisplay::setPiezoDetectionEnabled(bool enabled) {
  if (piezoDetectionEnabled_ == enabled) return;
  piezoDetectionEnabled_ = enabled;
  dirty_ = true;
}

void BarDisplay::setLocalHpState(uint16_t hpRemaining, uint16_t maxHits, bool down, uint32_t hitFlashMs, uint32_t now) {
  if (maxHits < 1) maxHits = 1;
  if (hitFlashMs > 0x7ffffffful) hitFlashMs = 0x7ffffffful;
  localMaxHits_ = maxHits;
  localHpRemaining_ = hpRemaining > maxHits ? maxHits : hpRemaining;
  localDown_ = down || localHpRemaining_ == 0;
  if (localDown_ && (diagnosticGroup_ > 0 || diagnosticPixel_ > 0)) clearDiagnostic();
  localMode_ = hitFlashMs > 0 && !localDown_ ? String("hit_flash") : String("active");
  localFlashExpiresMs_ = hitFlashMs > 0 && !localDown_ ? now + hitFlashMs : 0;
  dirty_ = true;
}

void BarDisplay::resetLocalHpState(uint16_t maxHits) {
  clearDiagnostic();
  if (maxHits < 1) maxHits = 1;
  localMaxHits_ = maxHits;
  localHpRemaining_ = maxHits;
  localDown_ = false;
  localMode_ = "active";
  localFlashExpiresMs_ = 0;
  clearRemoteDisplay();
  dirty_ = true;
}

void BarDisplay::setRemoteDisplay(float fillRatio, const String& mode, bool down, uint32_t ttlMs, uint32_t now) {
  remoteActive_ = true;
  remoteDown_ = down;
  if ((remoteDown_ || mode == "down") && (diagnosticGroup_ > 0 || diagnosticPixel_ > 0)) clearDiagnostic();
  remoteFillRatio_ = constrain(fillRatio, 0.0f, 1.0f);
  remoteMode_ = mode.length() > 0 ? mode : String("idle");
  if (ttlMs < 1) ttlMs = 1;
  if (ttlMs > 0x7ffffffful) ttlMs = 0x7ffffffful;
  remoteExpiresMs_ = now + ttlMs;
  dirty_ = true;
}

void BarDisplay::clearRemoteDisplay() {
  remoteActive_ = false;
  remoteDown_ = false;
  remoteFillRatio_ = 1.0f;
  remoteMode_ = "idle";
  remoteExpiresMs_ = 0;
  dirty_ = true;
}

bool BarDisplay::remoteDisplayActive() const {
  return remoteActive_;
}

bool BarDisplay::setDiagnosticGroup(int group1Based, uint32_t now) {
  if (localDown_ || (remoteActive_ && (remoteDown_ || remoteMode_ == "down"))) return false;
  if (group1Based < 1 || group1Based > groupCount_) return false;
  diagnosticGroup_ = group1Based;
  diagnosticPixel_ = 0;
  diagnosticExpiresMs_ = now + DIAGNOSTIC_TTL_MS;
  dirty_ = true;
  return true;
}

bool BarDisplay::setDiagnosticPixel(int pixel1Based, uint32_t now) {
  if (localDown_ || (remoteActive_ && (remoteDown_ || remoteMode_ == "down"))) return false;
  if (pixel1Based < 1 || pixel1Based > HP_BAR_NUM_LEDS) return false;
  diagnosticPixel_ = pixel1Based;
  diagnosticGroup_ = 0;
  diagnosticExpiresMs_ = now + DIAGNOSTIC_TTL_MS;
  dirty_ = true;
  return true;
}

void BarDisplay::clearDiagnostic() {
  diagnosticGroup_ = 0;
  diagnosticPixel_ = 0;
  diagnosticExpiresMs_ = 0;
  dirty_ = true;
}

void BarDisplay::startSiren(uint16_t durationMs, uint32_t now) {
  siren_.start(durationMs, now);
  lastSirenStep_ = 0;
  dirty_ = true;
}

bool BarDisplay::stopSiren() {
  if (!siren_.stop()) return false;
  dirty_ = true;
  return true;
}

float BarDisplay::localFillRatio() const {
  if (localMaxHits_ < 1) return 1.0f;
  return constrain(static_cast<float>(localHpRemaining_) / static_cast<float>(localMaxHits_), 0.0f, 1.0f);
}

bool BarDisplay::remoteExpired(uint32_t now) const {
  return remoteActive_ && remoteExpiresMs_ != 0 && (int32_t)(now - remoteExpiresMs_) >= 0;
}

void BarDisplay::handleLocalFlashExpiry(uint32_t now) {
  if (localFlashExpiresMs_ == 0) return;
  if ((int32_t)(now - localFlashExpiresMs_) < 0) return;
  localFlashExpiresMs_ = 0;
  localMode_ = "active";
  dirty_ = true;
}

void BarDisplay::handleRemoteExpiry(uint32_t now) {
  if (!remoteExpired(now)) return;

  if (remoteDown_ || remoteMode_ == "down") {
    // Down is a Command Center display command. Keep it latched until the
    // server sends a non-down command or a local reset clears the display.
    remoteExpiresMs_ = 0;
    dirty_ = true;
    return;
  }

  if (remoteMode_ == "hit_flash") {
    remoteMode_ = "active";
    remoteExpiresMs_ = 0;
    dirty_ = true;
    return;
  }

  clearRemoteDisplay();
}

void BarDisplay::renderStartupLoading(uint32_t now) {
  const CRGB color = now - startupStartedMs_ < STARTUP_COLOR_MS ? CRGB::Red : CRGB::Blue;
  fill_solid(leds_, HP_BAR_NUM_LEDS, wireColor(color));
  dirty_ = true;
}

void BarDisplay::renderPiezoDisabled(uint32_t now) {
  const uint32_t frame = now / PIEZO_DISABLED_FRAME_MS;
  if (frame != lastPiezoDisabledFrame_) {
    lastPiezoDisabledFrame_ = frame;
    dirty_ = true;
  }
  // Overlay a three-pixel neutral trail on the remaining HP perimeter only.
  // Never illuminate lost HP columns or replace the underlying HP colors.
  const float fillRatio = remoteActive_ ? remoteFillRatio_ : localFillRatio();
  const int healthyGroups = groupsForFill(fillRatio, groupCount_);
  if (healthyGroups == 0) return;
  const int perimeter = 2 * healthyGroups + 2;
  // One column has three pixels; its middle is visited twice by this path.
  const int trailSteps = healthyGroups == 1 ? 4 : 3;
  for (int offset = 0; offset < trailSteps; ++offset) {
    const int step = (frame + offset) % perimeter;
    int group;
    int index;
    if (step < healthyGroups) {
      group = step;
      index = group;  // top row, left to right
    } else if (step == healthyGroups) {
      group = healthyGroups - 1;
      index = 2 * groupCount_ - 1 - group;  // right edge
    } else if (step <= 2 * healthyGroups) {
      group = 2 * healthyGroups - step;
      index = 2 * groupCount_ + group;  // bottom row, right to left
    } else {
      index = 2 * groupCount_ - 1;  // left edge
    }
    leds_[index] = wireColor(CRGB::White);
  }
}

void BarDisplay::renderLocal(uint32_t now) {
  if (localDown_) {
    if (now - lastDownBlinkMs_ >= LED_DEAD_BLINK_MS) {
      lastDownBlinkMs_ = now;
      downBlinkOn_ = !downBlinkOn_;
      dirty_ = true;
    }
    for (int i = 0; i < HP_BAR_NUM_LEDS; i++) leds_[i] = wireColor(downBlinkOn_ ? CRGB::Red : CRGB::Black);
    return;
  }

  const float fillRatio = localFillRatio();
  renderHpBar(fillRatio, fillRatio <= 0.30f ? CRGB::Yellow : CRGB::Green, CRGB::Black);
  if (localMode_ == "hit_flash") {
    const int healthyGroups = groupsForFill(fillRatio, groupCount_);
    const float previousFillRatio = constrain(
        static_cast<float>(localHpRemaining_ + 1) / static_cast<float>(localMaxHits_), 0.0f, 1.0f);
    const int previousHealthyGroups = groupsForFill(previousFillRatio, groupCount_);
    for (int group = healthyGroups + 1; group <= previousHealthyGroups; group++) {
      setHpBarGroup(group, CRGB::Red);
    }
  }
}

void BarDisplay::renderRemote(uint32_t now) {
  if (remoteMode_ == "disabled") {
    renderBlank();
    return;
  }

  if (remoteDown_ || remoteMode_ == "down") {
    if (now - lastDownBlinkMs_ >= LED_DEAD_BLINK_MS) {
      lastDownBlinkMs_ = now;
      downBlinkOn_ = !downBlinkOn_;
      dirty_ = true;
    }
    for (int i = 0; i < HP_BAR_NUM_LEDS; i++) leds_[i] = wireColor(downBlinkOn_ ? CRGB::Red : CRGB::Black);
    return;
  }

  CRGB healthyColor = remoteFillRatio_ <= 0.30f ? CRGB::Yellow : CRGB::Green;
  CRGB damagedColor = CRGB::Black;
  if (remoteMode_ == "hit_flash") {
    damagedColor = CRGB::Red;
  } else if (remoteMode_ == "stale") {
    healthyColor = CRGB::Orange;
  }

  renderHpBar(remoteFillRatio_, healthyColor, damagedColor);
}

void BarDisplay::renderSiren(uint32_t now) {
  const uint32_t elapsed = siren_.elapsedMs(now);
  const uint32_t step = elapsed / SIREN_STEP_MS;
  if (step != lastSirenStep_) {
    lastSirenStep_ = step;
    dirty_ = true;
  }
  for (int i = 3 * groupCount_; i < HP_BAR_NUM_LEDS; ++i) leds_[i] = CRGB::Black;
  const int bandStart = sirenBandStart(elapsed, groupCount_);
  for (int column = 0; column < groupCount_; ++column) {
    const bool inBand = column >= bandStart && column < bandStart + SIREN_BAND_COLUMNS;
    setHpBarGroup(column + 1, inBand ? SIREN_BAND_COLOR : SIREN_BACKGROUND_COLOR);
  }
}

void BarDisplay::renderBlank() {
  for (int i = 0; i < HP_BAR_NUM_LEDS; i++) leds_[i] = CRGB::Black;
}

void BarDisplay::renderHpBar(float fillRatio, const CRGB& healthyColor, const CRGB& damagedColor) {
  for (int i = 3 * groupCount_; i < HP_BAR_NUM_LEDS; ++i) leds_[i] = CRGB::Black;
  int healthyGroups = groupsForFill(fillRatio, groupCount_);
  for (int group = 1; group <= groupCount_; group++) {
    setHpBarGroup(group, group <= healthyGroups ? healthyColor : damagedColor);
  }
}

void BarDisplay::setHpBarGroup(int group1Based, const CRGB& color) {
  if (group1Based < 1 || group1Based > groupCount_) return;

  // Serpentine rows: 28-column default -> 1/56/57, 28/29/84;
  // 29-column bar -> 1/58/59, 29/30/87.
  // go2_06 observed 27-column wiring -> 1/54/55, 27/28/81.
  int row1Index = group1Based - 1;
  int row2Index = 2 * groupCount_ - group1Based;
  int row3Index = 2 * groupCount_ - 1 + group1Based;

  const CRGB physicalColor = wireColor(color);
  leds_[row1Index] = physicalColor;
  leds_[row2Index] = physicalColor;
  leds_[row3Index] = physicalColor;
}

void BarDisplay::setHpBarPixel(int group, int strip, const CRGB& color) {
  if (group < 0 || group >= groupCount_ || strip < 0 || strip >= HP_BAR_LEDS_PER_GROUP) return;
  group = groupCount_ - 1 - group;
  strip = HP_BAR_LEDS_PER_GROUP - 1 - strip;
  if (strip == 0) {
    leds_[group] = wireColor(color);
  } else if (strip == 1) {
    leds_[2 * groupCount_ - 1 - group] = wireColor(color);
  } else {
    leds_[2 * groupCount_ + group] = wireColor(color);
  }
}

CRGB BarDisplay::wireColor(const CRGB& color) const {
  switch (colorOrder_) {
    case 1: return CRGB(color.g, color.r, color.b);  // GRB
    case 2: return CRGB(color.r, color.b, color.g);  // RBG
    case 3: return CRGB(color.g, color.b, color.r);  // GBR
    case 4: return CRGB(color.b, color.r, color.g);  // BRG
    case 5: return CRGB(color.b, color.g, color.r);  // BGR
    default: return color;  // RGB; preserves legacy value 0
  }
}

void BarDisplay::showTick(uint32_t now) {
  if (!dirty_) return;
  if (now - lastShowMs_ < LED_SHOW_PERIOD_MS) return;
  lastShowMs_ = now;
  FastLED.show();
  dirty_ = false;
}

}  // namespace go2
