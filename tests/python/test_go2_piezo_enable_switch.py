"""Native switch behavior plus firmware wiring; no hardware is accessed."""

import json
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BUILD_CONFIG = (ROOT / "firmware/go2_full/build_config.h").read_text()
PROFILE = json.loads((ROOT / "firmware/go2_full/hardware_profile.json").read_text())
MAIN = (ROOT / "firmware/go2_full/main.cpp").read_text()
BUTTON_ADAPTER = (ROOT / "firmware/go2_full/pull_down_button/pull_down_button.cpp").read_text()


def test_switch_is_default_off_debounced_edge_triggered_and_volatile(tmp_path):
    compiler = shutil.which("g++") or shutil.which("clang++")
    assert compiler, "A native C++ compiler is required"
    source = tmp_path / "switch.cpp"
    source.write_text(r"""
#include <cassert>
#include "firmware/go2_full/pull_down_button/pull_down_button_core.h"
int main() {
  go2::PullDownButtonCore sw;
  assert(!sw.enabled());
  sw.begin(false, 0);
  assert(!sw.update(true, 10));
  assert(!sw.update(false, 20)); // contact bounce must not toggle
  assert(!sw.update(true, 30));
  assert(!sw.update(true, 79));
  assert(sw.update(true, 80) && sw.enabled());
  assert(!sw.update(true, 10000) && sw.enabled()); // held is one press
  assert(!sw.update(false, 10001));
  assert(!sw.update(false, 10051));
  assert(!sw.update(true, 10100));
  assert(sw.update(true, 10150) && !sw.enabled());
  sw.begin(true, 20000); // held during boot must never arm
  assert(!sw.update(true, 25000) && !sw.enabled());
  assert(!sw.update(false, 25001));
  assert(!sw.update(false, 25051));
  assert(!sw.update(true, 25052));
  assert(sw.update(true, 25102) && sw.enabled());
  sw.begin(false, 0xfffffff0u);
  assert(!sw.enabled()); // reset does not persist ON
  assert(!sw.update(true, 0xfffffff1u));
  assert(sw.update(true, 0x23u) && sw.enabled()); // millis wrap
}
""")
    binary = tmp_path / "switch"
    subprocess.run(
        [
            compiler,
            "-std=c++11",
            "-Wall",
            "-Wextra",
            "-Werror",
            "-I",
            str(ROOT),
            str(source),
            "-o",
            str(binary),
        ],
        check=True,
    )
    subprocess.run([str(binary)], check=True)


def test_toggle_gates_adc_and_discards_pending_capture_without_resetting_hp():
    assert "pinMode(pin_, INPUT_PULLDOWN)" in BUTTON_ADAPTER
    assert "#define BATTLEBANG_PIEZO_ENABLE_BUTTON_PIN -1" in BUILD_CONFIG
    assert PROFILE["defaults"]["piezo_enable_button_pin"] == -1
    assert "PIEZO_DO_PIN != PIEZO_ENABLE_BUTTON_PIN" in MAIN
    toggle = MAIN.split("static void pollPiezoEnableButton(uint32_t now) {", 1)[
        1
    ].split("\n}", 1)[0]
    assert "if (!piezoEnableButton.poll(now)) return;" in toggle
    assert "piezoSensor.setEnabled(piezoEnableButton.enabled(), now);" in toggle
    assert "resetLocalHitState" not in toggle
    assert "setPiezoDetectionEnabled(piezoEnableButton.enabled())" in toggle
    assert MAIN.index("pollPiezoEnableButton(now);") < MAIN.index(
        "pollAnalogPiezo(now);"
    )
    setup = MAIN.split("void setup() {", 1)[1]
    assert setup.index("beginPiezoEnableButton();") < setup.index("beginAnalogPiezo();")
    assert 'doc["piezo_adc_enabled"]' in MAIN
    # Runtime config / HP recovery must not re-arm the physical opt-in switch.
    assert MAIN.count("piezoEnableButton.begin(") == 1


def test_button_firmware_has_separate_release_series():
    workflow = (ROOT / ".github/workflows/firmware-ota.yml").read_text()
    assert 'VERSION="0.3.${GITHUB_RUN_NUMBER}-main"' in workflow
    assert 'VERSION="0.2.${GITHUB_RUN_NUMBER}-main"' in workflow
    assert 'if [[ "${{ matrix.id }}" == go2-full-* ]]; then\n            UPDATE_STABLE_LATEST="false"' in workflow


def test_only_a_board_without_a_button_detects_hits_from_boot(tmp_path):
    compiler = shutil.which("g++") or shutil.which("clang++")
    assert compiler, "A native C++ compiler is required"
    (tmp_path / "Arduino.h").write_text(
        "#pragma once\n#include <stdint.h>\n"
        "constexpr int INPUT_PULLDOWN = 9, HIGH = 1;\n"
        "inline void pinMode(int, int) {}\ninline int digitalRead(int) { return 0; }\n"
    )
    source = tmp_path / "board.cpp"
    source.write_text(r"""
#include <cassert>
#include "go2_full/pull_down_button/pull_down_button.cpp"
int main() {
  go2::PullDownButton with_button, without_button;
  with_button.begin(27, 0);
  without_button.begin(-1, 0);
  assert(!with_button.enabled());
  assert(without_button.enabled());
  assert(!without_button.poll(1000) && without_button.enabled());
}
""")
    binary = tmp_path / "board"
    subprocess.run(
        [compiler, "-std=c++17", "-I", str(tmp_path), "-I", str(ROOT / "firmware"), str(source), "-o", str(binary)],
        check=True,
    )
    subprocess.run([str(binary)], check=True)
