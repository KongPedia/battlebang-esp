import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests/fixtures/go2_nixo_uart/golden_vectors.json"
FIXTURE_SHA256 = "95c759470e1c537e5708cea8c0af0032e4b95cd4236fbd5565ae054bad73ee49"


def read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def test_uart_fixture_and_cpp_contract_are_present() -> None:
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert hashlib.sha256(FIXTURE.read_bytes()).hexdigest() == FIXTURE_SHA256
    assert payload["frame_format_version"] == 2
    assert len(payload["golden_vectors"]) == 12

    header = read("firmware/go2_full/uart/protocol.h")
    assert "kFrameVersion = 2" in header
    assert "CapabilitiesRequest = 0x01" in header
    assert "DeviceStatus = 0x02" in header
    assert "FireHold = 0x10" in header
    assert "FireStop = 0x11" in header
    assert "HpDamage = 0x21" in header
    assert "HpSnapshot = 0x22" in header
    assert "HitEvent = 0x23" in header
    assert "HpDamageGuard = 0x24" in header
    assert "HpMaxConfig = 0x25" in header
    assert "LedEffect = 0x30" in header
    assert "CapabilityHpDamage = 0x00000040" in header
    assert "CapabilityHpDamageGuard = 0x00000080" in header
    assert "CapabilityHpMaxConfig = 0x00000100" in header
    assert "CapabilityLedEffect = 0x00000200" in header
    assert "kMaxLedEffectDurationMs = 10000" in header
    assert "sender_epoch" in header
    assert "session_id" not in header


def _env_block(platformio: str, name: str) -> str:
    start = platformio.index(f"[env:{name}]")
    end = platformio.find("\n[", start + 1)
    return platformio[start:] if end < 0 else platformio[start:end]


def _effective_env(platformio: str, name: str) -> str:
    block = _env_block(platformio, name)
    parent = next(
        (
            line.split("=", 1)[1].strip().removeprefix("env:")
            for line in block.splitlines()
            if line.startswith("extends =")
        ),
        None,
    )
    return (_effective_env(platformio, parent) + "\n" if parent else "") + block


def test_go2_full_has_one_packet_only_firmware_main() -> None:
    platformio = read("platformio.ini")
    for name in (
        "esp32dev_go2_full_uart_2ch",
        "esp32dev_go2_full_usb_2ch",
    ):
        assert f"[env:{name}]" in platformio

    assert not (ROOT / "firmware/go2_nixo").exists()
    assert not (ROOT / "firmware/go2_nixo_framed_packet_uart").exists()
    assert len(list((ROOT / "firmware/go2_full").glob("main.cpp"))) == 1
    framed_main = read("firmware/go2_full/main.cpp")
    assert "pollJetsonUart" in framed_main
    assert "pollCommandStream(JetsonSerial" not in framed_main
    assert "jetsonCommandLine" not in framed_main
    assert 'doc["jetson_uart_protocol"] = "framed"' in framed_main
    assert "jetsonAuthorizedHostEpoch" in framed_main
    assert "packetCommandNeedsAuthority" in framed_main
    assert 'doc["jetson_uart_rx_frames"]' in framed_main
    assert 'doc["jetson_uart_rx_discarded_bytes"]' in framed_main
    assert 'doc["jetson_uart_rx_crc_errors"]' in framed_main
    assert 'doc["jetson_uart_rx_last_hex"]' in framed_main
    assert "queueJetsonFireStatusPacket(nextJetsonPacketSequence())" in framed_main
    assert "jetsonLastFireReason = FireReason::HoldTimeout" in framed_main
    assert "jetsonReliableAdmissionErrors" in framed_main
    assert "hpDamageGuard.active(millis())" in framed_main
    assert "hpDamageGuard.active(millis())" in framed_main
    assert 'resetAll("jetson_uart_guard")' in framed_main

    config_script = read("scripts/go2_full_config.py")
    assert "single_char_newline" not in config_script
    assert 'project_option("custom_go2_full_jetson_transport")' in config_script
    assert '{"uart2", "usb_serial"}' in config_script
    assert '"BB_ESP_OTA_LOG_ENABLED"' in config_script

    ota_http = read("lib/bb_esp_ota/src/bb_esp_ota/http_ota.cpp")
    assert "#ifndef BB_ESP_OTA_LOG_ENABLED" in ota_http
    assert ota_http.count("#if BB_ESP_OTA_LOG_ENABLED") >= 5


def test_go2_full_usb_run_mode_reserves_usb_for_framed_packets() -> None:
    platformio = read("platformio.ini")
    for name in ("esp32dev_go2_full", "esp32dev_go2_full_usb_2ch"):
        block = _effective_env(platformio, name)
        assert "custom_go2_full_jetson_transport = usb_serial" in block

    framed_main = read("firmware/go2_full/main.cpp")
    assert "#if BB_GO2_FULL_JETSON_USB_SERIAL\nHardwareSerial& JetsonSerial = Serial;" in framed_main
    assert "#if !BB_GO2_FULL_JETSON_USB_SERIAL\n  pollCommandStream(Serial" in framed_main

    debug_serial = read("firmware/go2_full/debug_serial.h")
    assert "class NullDebugSerial" in debug_serial
    assert "#if BB_GO2_FULL_JETSON_USB_SERIAL" in debug_serial

    provision = read("scripts/go2_full/provision.py")
    assert 'SUPPORTED_JETSON_TRANSPORTS = ("uart2", "usb_serial")' in provision
    assert 'transport = "usb" if jetson_transport == "usb_serial" else "uart"' in provision

    workflow = read(".github/workflows/firmware-ota.yml")
    for channel in (
        "go2-full-usb-2ch",
    ):
        assert f'"id": "{channel}"' in workflow
        assert f'"channel": "{channel}"' in workflow
        assert f'"stable_tag": "{channel}-latest"' in workflow
        assert f'"manifest_name": "{channel}-manifest.json"' in workflow


def test_firmware_versions_are_release_generated_not_branch_hardcoded() -> None:
    assert not (ROOT / "firmware/go2_full/app/version.h").exists()
    assert read("firmware/go2_full/app/version_autogen.h") == "#pragma once\n"
    info = read("firmware/go2_full/app/firmware_info.h")
    assert '#include "version.h"' not in info
    assert '#define BB_GO2_FULL_VERSION "0.3.0-local"' in info
    assert "#define BB_GO2_FULL_BUILD 1" in info
    assert "commonDefaults.otaAutoCheckEnabled = false;" in read("firmware/go2_full/config/runtime_config.cpp")


def test_uart_safety_contract_is_not_session_gated() -> None:
    runtime = read("firmware/go2_full/uart/runtime.cpp")
    assert "MessageType::FireStop" in runtime
    assert "applyFireStop" in runtime
    assert "SessionRequired" not in runtime
    assert "SessionMismatch" not in runtime
    assert "parserFault" not in runtime
    assert "DeviceStatus" in runtime


def test_uart_flags_match_python_registry() -> None:
    protocol = read("firmware/go2_full/uart/protocol.cpp")
    assert "case MessageType::FireStop:" in protocol
    assert "case MessageType::HpReset:" in protocol
    assert "case MessageType::HpDamage:" in protocol
    assert "case MessageType::HpDamageGuard:" in protocol
    assert "case MessageType::HpMaxConfig:" in protocol
    assert "case MessageType::LedEffect:" in protocol
    assert "case MessageType::HitEvent:" in protocol
    assert "case MessageType::DiagEcho:" in protocol
    assert "return frame.flags == FrameFlags::AckRequired;" in protocol
    assert "return frame.flags == FrameFlags::Response;" in protocol
    runtime = read("firmware/go2_full/uart/runtime.cpp")
    assert "void composeFireStatus(" in runtime


def test_hp_max_config_is_match_local_locked_and_deduplicated() -> None:
    protocol = read("firmware/go2_full/uart/protocol.cpp")
    main = read("firmware/go2_full/main.cpp")
    handler = main.split("case MessageType::HpMaxConfig:", 1)[1].split("case MessageType::DiagEcho:", 1)[0]

    assert "frame.payload_length == 11" in protocol
    assert "hpMaxConfigLocked = true;" in main
    assert "hpMaxConfigGeneration = 0;" in main
    assert "replayOrRejectDuplicate(frame)" in main
    assert main.index("replayOrRejectDuplicate(frame)") < main.index("case MessageType::HpMaxConfig:")
    assert "generation < hpMaxConfigGeneration" in handler
    assert "generation == hpMaxConfigGeneration && hpMaxConfigLocked" in handler
    assert "maxHits != localHitState.maxHits" in handler
    assert "localHitState.down || localHitState.hpRemaining != localHitState.maxHits" in handler
    assert "nackJetsonPacket(frame, NackError::Busy)" in handler
    assert "applyPreparedMaxHp(maxHits, generation)" in handler
    assert "queueJetsonHpSnapshotPacket();" in handler
    assert "saveRuntimeConfigToNvs" not in handler
    prepare = handler.split("if (operation == HpMaxConfigOperation::PrepareSet)", 1)[1].split(
        "if (generation != hpMaxConfigGeneration)", 1
    )[0]
    assert prepare.index("savePersistentHpMaxConfig(maxHits, generation, false)") < prepare.index(
        "applyPreparedMaxHp(maxHits, generation)"
    )
    assert prepare.index("savePersistentHpMaxConfig(maxHits, generation, false)") < prepare.index(
        "rememberJetsonHostCommandSequence(frame)"
    )
    lock = handler.split("const AckResult result", 1)[1]
    assert lock.index("savePersistentHpMaxConfig(maxHits, generation, true)") < lock.index("hpMaxConfigLocked = true")
    assert lock.index("savePersistentHpMaxConfig(maxHits, generation, true)") < lock.index(
        "rememberJetsonHostCommandSequence(frame)"
    )
    setup = main.split("void setup()", 1)[1]
    assert setup.index("loadPersistentHpMaxConfig(persistentHpMaxConfig)") < setup.index("resetLocalHitState();")
    assert "runtimeConfig.hit.maxHits = persistentHpMaxConfig.max_hits" in setup
    assert "clearRuntimeConfigNvs()" in main
    assert "clearPersistentHpMaxConfig()" in main
    assert "configJsonRequestsMaxHits(json)" in main
    assert "canApplyGenericMaxHits(hpMaxConfigGeneration, localHitState.maxHits, next.hit.maxHits)" in main
    assert "max_hits cannot change during an active match session" in main


def test_prepared_max_hp_clears_dead_fire_inhibit_without_actuating_fire() -> None:
    main = read("firmware/go2_full/main.cpp")
    apply_prepared = main.split("static void applyPreparedMaxHp", 1)[1].split(
        "static void resetJetsonHostCommandSequence", 1
    )[0]

    assert apply_prepared.index("applyPreparedMaxHpState(localHitState, maxHits);") < apply_prepared.index(
        "blasterFire.setFireInhibited(localHitState.down);"
    )
    assert apply_prepared.index("blasterFire.setFireInhibited(localHitState.down);") < apply_prepared.index(
        "barDisplay.resetLocalHpState(maxHits);"
    )
    assert "startFire(" not in apply_prepared
    assert "stopFire(" not in apply_prepared
    assert "setRelay" not in apply_prepared
    assert "digitalWrite(" not in apply_prepared


def _hex_bytes(value: str) -> bytes:
    return bytes(int(part, 16) for part in value.split())


def _crc16_ccitt_false(data: bytes) -> int:
    crc = 0xFFFF
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def _decode_frame(wire: bytes) -> dict[str, int | bytes]:
    assert wire[:3] == b"\xAA\x55\x02"
    payload_length = int.from_bytes(wire[11:13], "big")
    assert len(wire) == 15 + payload_length
    assert _crc16_ccitt_false(wire[2:-2]) == int.from_bytes(wire[-2:], "big")
    return {
        "type": wire[3],
        "flags": wire[4],
        "sequence": int.from_bytes(wire[5:7], "big"),
        "sender_epoch": int.from_bytes(wire[7:11], "big"),
        "payload": wire[13:-2],
    }


def test_uart_fixture_vectors_parse_without_cpp_source_grep() -> None:
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    vectors = payload["golden_vectors"] + payload["edge_vectors"]
    assert len(vectors) == 23
    for vector in vectors:
        wire = _hex_bytes(vector["hex"])
        if vector.get("expected") == "crc_error":
            assert _crc16_ccitt_false(wire[2:-2]) != int.from_bytes(wire[-2:], "big")
            continue
        frame = _decode_frame(wire)
        if vector.get("expected") == "invalid_flags":
            assert frame["flags"] == 0x05
        elif vector.get("expected") == "invalid_payload":
            payload = frame["payload"]
            if frame["type"] == 0x30:
                assert len(payload) == 3 and payload[0] == 1 and int.from_bytes(payload[1:3], "big") > 10000
            else:
                assert frame["type"] == 0x11 and len(payload) != 1
        elif vector.get("expected") == "stale_epoch":
            assert frame["sender_epoch"] != 0x01020304
        else:
            assert frame["sender_epoch"] != 0


def test_led_effect_is_host_epoch_gated_and_acked() -> None:
    main = read("firmware/go2_full/main.cpp")
    authority = main.split("static bool packetCommandNeedsAuthority", 1)[1].split("}", 1)[0]
    assert "MessageType::LedEffect" in authority
    assert "CapabilityLedEffect" in main
    handler = main.split("case MessageType::LedEffect:", 1)[1].split("case MessageType::DiagEcho:", 1)[0]
    assert "rememberJetsonHostCommandSequence(frame)" in handler
    assert "rememberReliableRequest(frame, response)" in handler
    assert "barDisplay.startSiren(" in main
    assert "barDisplay.stopSiren()" in main
