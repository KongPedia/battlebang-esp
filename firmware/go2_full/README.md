# Go2 Full firmware

`go2_full` combines the Go2 hit/HP display, Blaster blaster relay control, and the
PR #59 framed Jetson protocol in one ESP32 firmware. There is one runtime main:
the previous single-character Jetson protocol is not included.

`ota_supported=true`. The separate `firmware/go2/` firmware remains unchanged;
this directory is only the integrated Go2 Full packet runtime.

## Module map

```text
go2_full/
  piezo/             # Three-channel ADC, qualification, peak capture, rearm
  led/               # HP bar and Blaster status LEDs
  blaster/           # Flywheel/chain two-channel relay controller
  pull_down_button/  # GPIO27 pull-down button and 50 ms debounce
  config/            # Runtime settings, NVS storage and migration
  uart/              # Jetson packet codec/runtime
  mqtt/              # Existing device/hit MQTT contract
  main.cpp           # Initialization, module coordination, HP/network/OTA policy
```

No sensor implementation is imported from `firmware/go2/`. The ADC algorithm
is local to `piezo/`; its pure core accepts samples for host regression tests.
The physical pull-down resistor is not an MCU: `pull_down_button` owns the GPIO27
button input, while main connects its toggle to piezo detection and the LEDs.

## Build variants

| Environment | Jetson link | Relay hardware | OTA channel |
| --- | --- | --- | --- |
| `esp32dev_go2_full_uart_2ch` | UART2 | GPIO22 + GPIO23 | `go2-full-uart-2ch` |
| `esp32dev_go2_full_usb_2ch` | USB serial | GPIO22 + GPIO23 | `go2-full-usb-2ch` |

The generic `esp32dev_go2_full` environment is USB serial with the two-channel
relay profile.

```bash
pio run -e esp32dev_go2_full_uart_2ch
pio run -e esp32dev_go2_full_usb_2ch
```

In a USB build, the USB port is a binary framed-packet link to Jetson. Do not
send line-oriented provisioning or debug commands over that link. Use Bluetooth
SPP for management, or flash a UART build temporarily and use its USB debug
port. UART2 builds use UART2 for Jetson packets and retain USB debug/management.

## Provisioning

Copy the example, fill the robot-specific values, then provision NVS:

```bash
cp firmware/go2_full/.env.go2_full.example firmware/go2_full/.env.go2_full
python scripts/go2_full/provision.py \
  --env-file firmware/go2_full/.env.go2_full \
  --serial-port /dev/cu.usbserial-XXXX
```

Use `GO2_FULL_JETSON_TRANSPORT=uart2` or `usb_serial` to match the final image.
The environment uses `GO2_FULL_*` names. `GO2_FULL_GROUP=go2_nixo` is
intentional: it is the existing MQTT routing group, not the NVS namespace.

The existing gameplay wire contracts remain unchanged:

- MQTT device type: `go2_nixo`
- hit topics: `battlebang/hit/{robot_id}/...`
- Blaster command topic: `battlebang/nixo/{nixo_id}/command`
- firmware role: `integrated_hit_led_nixo`

## Hardware

Shared pins and limits are defined in `hardware_profile.json`.

- HP bar: GPIO18, 7 LEDs by default, up to 87 WS2812B addresses
- Blaster state ring: GPIO4, 40 LEDs
- piezo ADC: body left GPIO32, body right GPIO33, neck/head (`front`) GPIO25 (ADC2)
- piezo on/off button: GPIO27, active HIGH, `INPUT_PULLDOWN`
- relay: GPIO23 flywheel + GPIO22 chain, active HIGH

The two-channel relay pins and active-HIGH polarity are fixed build-time safety
data in `variants/relay_2ch`. These are committed defaults, not physical-board
verification. Check the effective artifact/profile before deployment; NVS
provisioning does not change relay polarity. Historical active-LOW boards need
a reviewed matching build profile and verified safe-OFF/output isolation. Identity, stage, network, MQTT,
OTA policy, piezo tuning, HP bar tuning, and fire timing are NVS-backed.
`local_secrets.h` is not read by default; use the NVS provisioning path above.

### Moving to another robot

There is one firmware. Wire the board like this and no per-robot setting is needed:

| Part | Pin | Hit threshold / rearm |
| --- | --- | --- |
| Neck/head piezo (reported as `front`) | GPIO25 | 900 / 675 |
| Body left piezo | GPIO32 | 2400 / 1800 |
| Body right piezo | GPIO33 | 2400 / 1800 |
| HP LED data (7 LEDs, GRB) | GPIO18 | |
| Flywheel relay | GPIO23 | |
| Chain relay | GPIO22 | |
| Piezo on/off button (optional) | GPIO27 | |

The robot has 7 HP and detects hits from boot; every piezo takes from the same HP.
The body threshold is stored in NVS. The neck threshold is a build value in
`hardware_profile.json` (`piezo_front_*`).

Any piezo pin may stay open, because all three have an internal pull-down.

**Keep Wi-Fi unconfigured when the neck piezo is used.** GPIO25 is on ADC2,
which cannot be read while Wi-Fi is on. The neck piezo then reports no hits and
its status shows `raw: -1`. The body piezos keep working. Without stored
Wi-Fi settings the firmware never turns Wi-Fi on. `provision.py` always stores
Wi-Fi settings, so do not provision a robot that has the neck piezo.

An ESP that ran older firmware keeps its stored settings (for example the
neck piezo disabled, 28 LED columns, 14 HP), and those win over the defaults. Erase it once
when you install it. The erase also removes the stored identity, Wi-Fi and MQTT
settings. A robot linked to its Jetson by USB or UART2 needs none of them. Only
a robot without the neck piezo that uses MQTT has to be provisioned again. Start
from the current `.env.go2_full.example`, because an old `.env.go2_full` writes
the old values back.

```bash
pio run -e esp32dev_go2_full_usb_2ch -t erase --upload-port /dev/cu.usbserial-XXXX
pio run -e esp32dev_go2_full_usb_2ch -t upload --upload-port /dev/cu.usbserial-XXXX
```

Use `esp32dev_go2_full_uart_2ch` in both commands when the Jetson link is UART2.

An app-only update (`bin/upload_esp.sh` or OTA) keeps stored settings, and
`clear-config` keeps the piezo mask, LED count and colour order.

### Piezo on/off button

Piezo detection is ON after every boot or OTA restart, so a robot without the
button also works. Wire the button module as **S -> GPIO27, V -> 3.3 V,
G -> GND**. A press toggles detection after 50 ms debounce; a button held at
boot must be released and pressed again. Toggling clears a pending ADC peak and
requires fresh quiet qualification, while UART HP/fire commands remain
available. The state is deliberately not persisted.

The piezo inputs use GPIO25/GPIO32/GPIO33 because they have an internal RTC
pull-down; GPIO34-39 have none and float when the connector is open. The
firmware configures the attenuation first, then enables the pull-down, and
samples with `adc1_get_raw()`/`adc2_get_raw()` (not `analogRead()`, which would clear the pull).
The weak internal pull-down is not a substitute for suitable external bias and
protection. If an open channel still reports hits, turn it off with
`GO2_FULL_PIEZO_CHANNEL_ENABLE_MASK`; the GPIO27 pull-down does not stabilize
the ADC inputs.

## Jetson packet protocol

Both Jetson transports carry the same version-2 framed protocol implemented in
`uart/protocol.*` and `uart/runtime.*`. It covers capabilities, fire hold/stop,
HP damage/reset/snapshot, hit events, HP damage guard, match HP maximum config,
HP bar LED effects, link metrics, acknowledgements, and diagnostics. The wire namespace and packet
bytes remain compatible with the PR #59 Go2/Blaster protocol.

The wired peer is selected by its physical port, not by matching the host's
robot ID to the ESP's stored MQTT identity. A valid capabilities request selects
the current host epoch; malformed packets and commands from another epoch are
still rejected. The Jetson client must also accept the connected ESP's reported
device ID rather than require a preconfigured pairing. NVS/MQTT IDs are not
rewritten or automatically reassigned when an ESP changes Jetsons.

### HP bar LED effect

`LED_EFFECT` (`0x30`, flags `AckRequired`, capability bit `0x200`) has a 3-byte
payload: `effect u8` then `duration_ms u16` big-endian.

| effect | duration_ms | Result |
| --- | --- | --- |
| `0` off | must be `0` | Ends a running siren (`ACK Applied`), else `ACK NoopAlreadySafe` |
| `1` siren | `1..10000` | Starts or restarts the siren for that long (`ACK Applied`) |

Other lengths or values get `NACK InvalidPayload`. Like the HP commands it needs the
current host epoch from a capabilities request and a newer sequence; otherwise
`NACK NotReady`. A retransmitted identical frame replays the cached ACK.

The siren blinks the whole bar red: lit for `SIREN_BLINK_MS`, dark for
`SIREN_BLINK_MS`, starting lit (`led/bar_siren.h`). It covers the HP bar, the HP-0 blink and the remote display,
but not the boot loading colors or the `led-test` wiring check. HP keeps updating
underneath; when the duration ends or `off` arrives the current HP display returns.
The ring LEDs, MQTT and other packets are unchanged.

The physical button gate affects only piezo ADC hit detection. It does not alter
packet HP damage, relay/fire commands, MQTT, identity, or stored NVS settings.
OTA is deferred while the Blaster relay is firing and resumes only in a safe state.

## Protocol consumer handoff

The ESP protocol owner is this family's `uart/protocol.h`, `uart/protocol.cpp`, and
`uart/runtime.cpp`, with product command admission in `main.cpp`. The external
Jetson consumer/producer lives in the separate `battlebang` repository, under
`src/agents/go2_dora/`:

- `battlebang_go2_dora/adapters/go2_nixo_uart/codec.py`: `encode_frame`/`decode_frame`
  and typed message encoding/decoding; `constants.py` and `messages.py` own its wire registry/payloads.
- The same adapter's `parser.py`, `transport.py`, and `client.py` own stream parsing,
  transport, ACK/retry and client policy. Its callers include
  `battlebang_go2_dora/bundles/go2_connection_bundle.py`,
  `battlebang_go2_dora/runtime/hp_max_config.py`, and `scripts/go2_nixo_uart_echo.py`.
- Host regression sources: `tests/test_go2_nixo_uart_codec.py`,
  `tests/test_go2_nixo_uart_parser.py`, `tests/test_go2_nixo_uart_transport.py`, and
  `tests/test_go2_nixo_uart_client.py`.

The canonical ESP [golden vectors](../../tests/fixtures/go2_nixo_uart/golden_vectors.json)
have a host mirror at `src/agents/go2_dora/tests/fixtures/go2_nixo_uart/golden_vectors.json`
in `battlebang`. Source-only inspection at host commit
`937c662447e40a2d104e49f68dd55227ef780cd5` found the two fixture files byte-identical;
this is not executed host/ESP compatibility evidence. The ESP test
`tests/python/test_go2_full_protocol.py::test_uart_flags_match_python_registry`
checks local C++ strings only; its name does not prove agreement with the host registry.

`LED_EFFECT` (`0x30`, capability `0x200`) is new on the ESP side; the host codec,
registry and its fixture mirror do not have it yet (external compatibility pending).

For a wire/ID/flags/payload or retry/lease change, hand off the affected ESP producer
and every host consumer (and reverse-direction commands) to one integration owner.
Record both repository revisions, affected variants, fixture changes and matching
offline behavioral results from both owners. Preserve existing wire/version/ID
contracts; until that evidence exists, report **external compatibility pending**,
not host-compatible or physically validated. No host tests or device operations
were run for this documentation update.

## OTA identity

Release builds inject the version/build/SHA into `app/version_autogen.h`.
Local fallback version is `0.3.0-local`. Each transport has its own app,
channel, stable tag, and manifest:

- app: `battlebang-go2-full-{uart|usb}`
- hardware: `esp32dev-go2-full-button-relay-2ch-v1`
- channel/tag/manifest prefix: `go2-full-{uart|usb}-2ch`

The default constants in `app/firmware_info.h` represent USB 2-channel. The
UART build environment overrides the transport-specific values. Old app/hardware IDs
are intentionally not accepted as the new firmware identity.

## Blaster settings and NVS migration

Canonical configuration uses `blaster`, `blaster_id` and `blaster_*` keys.
The host helper uses `--blaster-id` / `GO2_FULL_BLASTER_ID`.
`BlasterRuntimeConfig`, `BLASTER_*` build constants and `blaster_*` hardware
profile keys follow the same name. New output and saves do not emit Nixo
configuration keys. Previous `nixo` JSON inputs are accepted only as read-only
migration aliases; canonical Blaster fields win conflicts.

- Runtime NVS: `go2_full`, keys `blaster_id` and `blaster_topic`.
- Hardware calibration NVS: `go2_full_hw`.
- OTA reboot marker: `bb_go2_full`.

On first boot, existing `go2_nixo` / `go2_nixo_hw` settings are imported. Identity,
network, tuning and calibration are preserved. Old OTA destinations are NOT
copied: the new image's channel/manifest is selected, automatic polling is off,
desired build is zero and the old mirror URL is cleared. Confirm the final USB
or UART image's OTA settings before enabling rollout.

The migration marker is written only after both destination stores pass
read-back verification. Interrupted imports retry from the untouched old store.
`clear-config` keeps hardware calibration and this marker, so old settings do
not reappear on reboot. Old namespaces are not automatically erased.

## Verification

```bash
python -m pytest -q tests/python/test_go2_full_contract.py \
  tests/python/test_go2_full_protocol.py
pio run -e esp32dev_go2_full_uart_2ch
pio run -e esp32dev_go2_full_usb_2ch
git diff --check
```

These checks do not flash a device. Hardware upload and physical actuation need
a separate, explicitly authorized validation step.
