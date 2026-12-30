"""The ADC adapter on fake ESP32 drivers: GPIO25 is on ADC2, which Wi-Fi blocks."""

import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

ARDUINO = r"""
#pragma once
#include <cstddef>
#include <cstdint>
constexpr int INPUT_PULLDOWN = 9;
constexpr int SOC_ADC_MAX_CHANNEL_NUM = 10;
struct Print {
  virtual size_t write(uint8_t) = 0;
  virtual size_t write(const uint8_t*, size_t) = 0;
  void println(const char*) {}
  template <typename... Args> void printf(const char*, Args...) {}
};
struct FakeSerial : Print {
  size_t write(uint8_t) override { return 1; }
  size_t write(const uint8_t*, size_t n) override { return n; }
};
extern FakeSerial Serial;
inline void pinMode(int, int) {}
inline int digitalRead(int) { return 0; }
inline int8_t digitalPinToAnalogChannel(uint8_t pin) {
  return pin == 32 ? 4 : pin == 33 ? 5 : pin == 25 ? 18 : -1;
}
"""

ADC = r"""
#pragma once
enum adc1_channel_t { ADC1_NONE };
enum adc2_channel_t { ADC2_NONE };
enum { ADC_ATTEN_DB_12, ADC_WIDTH_BIT_12 };
constexpr int ESP_OK = 0, ESP_ERR_TIMEOUT = 0x107;
extern int adc1Raw[10], adc2Raw[10];
extern bool pulled[40], wifiOn;
inline int pinOfAdc1(int c) { return c == 4 ? 32 : 33; }
inline void adc1_config_width(int) {}
inline void adc1_config_channel_atten(adc1_channel_t c, int) { pulled[pinOfAdc1(c)] = false; }
inline void adc2_config_channel_atten(adc2_channel_t c, int) { if (c == 8) pulled[25] = false; }
inline int adc1_get_raw(adc1_channel_t c) { return adc1Raw[c]; }
inline int adc2_get_raw(adc2_channel_t c, int, int* raw) {
  if (wifiOn) return ESP_ERR_TIMEOUT;
  *raw = adc2Raw[c];
  return ESP_OK;
}
"""

RTC_IO = r"""
#pragma once
#include <driver/adc.h>
enum gpio_num_t { GPIO_NONE };
inline bool rtc_gpio_is_valid_gpio(gpio_num_t) { return true; }
inline int rtc_gpio_pullup_dis(gpio_num_t) { return ESP_OK; }
inline int rtc_gpio_pulldown_en(gpio_num_t pin) { pulled[pin] = true; return ESP_OK; }
"""

MAIN = r"""
#include <cassert>
#include "go2_full/piezo/piezo_sensor.cpp"
FakeSerial Serial;
int adc1Raw[10] = {}, adc2Raw[10] = {};
bool pulled[40] = {}, wifiOn = false;

int main() {
  go2::PiezoSensorConfig cfg;
  cfg.leftPin = 32; cfg.rightPin = 33; cfg.frontPin = 25;
  cfg.channelEnableMask = 7;
  cfg.thresholdRaw = 2400; cfg.rearmRaw = 1800;
  cfg.frontThresholdRaw = 900; cfg.frontRearmRaw = 675;
  cfg.captureWindowMs = 30; cfg.rearmStableMs = 30; cfg.debugPeriodMs = 1000000;
  go2::PiezoHitCandidate hit;

  go2::PiezoSensor sensor;
  sensor.begin(cfg, true, 0);
  assert(pulled[32] && pulled[33] && pulled[25]);
  for (uint32_t t = 0; t <= 60; t += 30) assert(!sensor.poll(t, hit));
  adc2Raw[8] = 1000;  // neck
  assert(!sensor.poll(70, hit));
  assert(sensor.poll(100, hit) && hit.targetId == 3 && hit.peakRaw == 1000);

  // Wi-Fi blocks the neck pin: no neck hit, and the body still counts.
  wifiOn = true;
  sensor.begin(cfg, true, 1000);
  for (uint32_t t = 1000; t <= 1200; t += 30) assert(!sensor.poll(t, hit));
  assert(sensor.diagnostics().front.raw == -1 && !sensor.diagnostics().front.qualified);
  adc1Raw[4] = 2500;  // body left
  assert(!sensor.poll(1210, hit));
  assert(sensor.poll(1240, hit) && hit.targetId == 1);
}
"""


def test_neck_pin_reads_adc2_and_goes_silent_while_wifi_is_on(tmp_path):
    compiler = shutil.which("g++") or shutil.which("clang++")
    assert compiler, "A native C++ compiler is required"
    (tmp_path / "driver").mkdir()
    (tmp_path / "Arduino.h").write_text(ARDUINO)
    (tmp_path / "driver/adc.h").write_text(ADC)
    (tmp_path / "driver/rtc_io.h").write_text(RTC_IO)
    source = tmp_path / "main.cpp"
    source.write_text(MAIN)
    binary = tmp_path / "piezo_adc"
    core = ROOT / "firmware/go2_full/piezo/piezo_sensor_core.cpp"
    include = ["-I", str(tmp_path), "-I", str(ROOT / "firmware")]
    subprocess.run([compiler, "-std=c++17", *include, str(source), str(core), "-o", str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
