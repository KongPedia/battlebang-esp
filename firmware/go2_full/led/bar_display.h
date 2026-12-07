#pragma once

#include <Arduino.h>
#include <FastLED.h>

#include "../build_config.h"
#include "bar_siren.h"

namespace go2 {

class BarDisplay {
 public:
  void begin(uint16_t brightness = HP_BAR_LED_BRIGHTNESS);
  void tick(uint32_t now);
  bool startupReady(uint32_t now) const;
  void markDirty();
  void setBrightness(uint16_t brightness);
  void setGroupCount(uint8_t count);
  void setColorOrder(uint8_t order);
  void setPiezoDetectionEnabled(bool enabled);
  void setLocalHpState(uint16_t hpRemaining, uint16_t maxHits, bool down, uint32_t hitFlashMs, uint32_t now);
  void resetLocalHpState(uint16_t maxHits);
  void setRemoteDisplay(float fillRatio, const String& mode, bool down, uint32_t ttlMs, uint32_t now);
  void clearRemoteDisplay();
  bool remoteDisplayActive() const;
  // Bench-only wiring check: one logical 3-LED HP column or one raw LED.
  // Automatically returns to the HP display after 10 seconds.
  bool setDiagnosticGroup(int group1Based, uint32_t now);
  bool setDiagnosticPixel(int pixel1Based, uint32_t now);
  void clearDiagnostic();
  // Jetson LED_EFFECT: a timed override above the HP display, below led-test.
  // HP state keeps updating underneath and shows again when the siren ends.
  void startSiren(uint16_t durationMs, uint32_t now);
  bool stopSiren();

 private:
  CRGB leds_[HP_BAR_NUM_LEDS] = {};
  bool blinkOn_ = false;
  bool downBlinkOn_ = false;
  bool dirty_ = true;
  uint32_t lastBlinkMs_ = 0;
  uint32_t lastDownBlinkMs_ = 0;
  uint32_t lastPiezoDisabledFrame_ = UINT32_MAX;
  uint32_t lastShowMs_ = 0;
  uint32_t startupStartedMs_ = 0;
  bool startupLoading_ = true;
  uint16_t localHpRemaining_ = 1;
  uint16_t localMaxHits_ = 1;
  bool localDown_ = false;
  String localMode_ = "active";
  uint32_t localFlashExpiresMs_ = 0;
  bool remoteActive_ = false;
  bool remoteDown_ = false;
  float remoteFillRatio_ = 1.0f;
  String remoteMode_ = "idle";
  uint32_t remoteExpiresMs_ = 0;
  int diagnosticGroup_ = 0;
  int diagnosticPixel_ = 0;
  uint32_t diagnosticExpiresMs_ = 0;
  uint8_t groupCount_ = HP_BAR_GROUP_COUNT;
  uint8_t colorOrder_ = 0;
  bool piezoDetectionEnabled_ = true;
  BarSiren siren_;
  uint32_t lastSirenStep_ = 0;

  float localFillRatio() const;
  bool remoteExpired(uint32_t now) const;
  void handleLocalFlashExpiry(uint32_t now);
  void handleRemoteExpiry(uint32_t now);
  void renderStartupLoading(uint32_t now);
  void renderPiezoDisabled(uint32_t now);
  void renderLocal(uint32_t now);
  void renderRemote(uint32_t now);
  void renderSiren(uint32_t now);
  void renderBlank();
  void renderHpBar(float fillRatio, const CRGB& healthyColor, const CRGB& damagedColor);
  void setHpBarGroup(int group1Based, const CRGB& color);
  void setHpBarPixel(int group, int strip, const CRGB& color);
  void showTick(uint32_t now);
  CRGB wireColor(const CRGB& color) const;
};

}  // namespace go2
