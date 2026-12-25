[English](README.md) | [Русский](README.ru.md)

# ha-systemevar-hertz

Home Assistant integration for **SystemeVar Hertz** variable frequency drives of the **STV050**
series from Systeme Electric.

The protocol and register map live in
[`systemevar-hertz-modbus-library`](https://github.com/sergeyastakhov/systemevar-hertz-modbus-library);
the integration consumes its typed device object and does not duplicate register decoding.
Device facts and the live verification programme are in the library's
[`docs/stv050/`](https://github.com/sergeyastakhov/systemevar-hertz-modbus-library/tree/main/docs/stv050).

![SystemeVar Hertz](docs/images/systemevar-hertz.svg)

![SystemeVar Hertz STV050 family](docs/images/systemevar-hertz-stv050-family.png)

*The STV050 family; manufacturer illustration.*

## Supported devices

The STV050 family has 15 models from 0.4 to 30 kW:

| Input | Models |
|---|---|
| 1-phase 220 V | STV050U04M2, STV050U07M2, STV050U15M2, STV050U22M2 |
| 3-phase 380 V | STV050U07N4, STV050U15N4, STV050U22N4, STV050U40N4, STV050U55N4, STV050U75N4, STV050D11N4, STV050D15N4, STV050D18N4, STV050D22N4, STV050D30N4 |

Only the single-phase **STV050U22M2** with firmware **V1.120-2** has been checked against the
protocol library on the bench; the integration's own live Home Assistant check is still pending.
The drive does not report a model or a serial number over Modbus, so the integration names the
device `SystemeVar Hertz STV050 (address N)` and does not ask the user to guess a model.

## Requirements

- Home Assistant **2026.10.4** or newer.
- The standard Modbus protocol on the drive (`Fd.05 = 1`) and the supported functions `0x03` and
  `0x06`.
- `systemevar-hertz-modbus-library==0.1.0` is installed automatically from PyPI when Home Assistant
  loads the integration. The modbus integration owns the serial port or TCP connection.
- For control, the drive must accept commands and the frequency setpoint from the bus. Set
  `F0.02 = 2`, `F0.03 = 9` and `F0.07 = 0` on the drive first. The integration never changes these
  parameters and never enables bus control automatically.

## Installation

Install through the Home Assistant **Marketplace**:

1. Open **Settings → Devices & services → Add integration → Marketplace**.
2. Add the repository `https://github.com/sergeyastakhov/ha-systemevar-hertz` and install
   **SystemeVar Hertz**.
3. Restart Home Assistant.

For a manual installation, copy `custom_components/systemevar_hertz` into your Home Assistant
configuration directory and restart. This is a development fallback, not the normal installation
path.

## Configuration

Add **SystemeVar Hertz** from **Settings → Devices & services → Add integration**. The first screen
asks for the connection type; neither option is preselected.

### Serial port (Modbus RTU)

| Field | Default | Meaning |
|---|---|---|
| Serial port | — | Local serial port, or a serial proxy address. |
| Baud rate | `9600` | Drive `Fd.00`; the list covers 300–115200 bit/s. |
| Parity | `N` | Drive `Fd.01`: `N`, `E` or `O`. |
| Stop bits | `1` | Drive `Fd.01`: 1 or 2. |
| Unit ID | `1` | Bus address 1–247. |

Data bits are fixed to 8 and are not a form field. The defaults match the documented factory
settings `Fd.00 = 5` (9600), `Fd.01 = 3` (8-N-1) and `Fd.02 = 1`.

### Modbus TCP gateway

| Field | Default | Meaning |
|---|---|---|
| Host | — | Hostname or IP address of the gateway. |
| Port | `502` | Modbus TCP port of the gateway. |
| Unit ID | `1` | Address of the drive on the bus, 1–247. |

The TCP path is supported by the setup UI but has not been verified on a physical gateway.

Before creating an entry the integration reads telemetry through a temporary unit. A silent drive,
a missing serial port, a port held by a YAML `modbus:` setup or another integration, a busy port and
a conflicting link each produce their own message. The form keeps the entered values after an
error. Entries are unique by link settings and bus address; adding the same drive twice aborts.

**Reconfigure** changes the link type, link settings or bus address while keeping the config entry
and its entity identifiers. There is no reauthentication flow: the drive has no credentials.

## Data updates

The coordinator reads telemetry, the operation word and the fault code every **5 seconds**. It
reads the control-source settings, frequency limits, current resolution, counters and firmware
build on the first successful poll and then every twelfth poll, about once a minute.

Three failed fast polls in a row mark the entities unavailable; recovery is automatic and does not
reload the entry. A single failed poll is tolerated. A failed slow read (for example an unsupported
`Fd.06` or `F9.53` on an older firmware) is logged at debug level and does not make the drive
unavailable; the affected entities keep their last value or show unknown. Commands and frequency
writes do not read the drive themselves: the integration writes once and then refreshes its cached
state.

## Entities

### Measurements

| Entity | Unit | Device class | State class |
|---|---|---|---|
| Output frequency | Hz | frequency | measurement |
| Target frequency | Hz | frequency | measurement |
| DC link voltage | V | voltage | measurement |
| Output voltage | V | voltage | measurement |
| Output current | A | current | measurement |
| Output power | kW | power | measurement |
| Torque | % | — | measurement |
| Motor speed | rpm | — | measurement |
| Energy | kWh | energy | total_increasing |

`Output voltage` is the drive's reported value (`D0.03`), not a calibrated true-RMS measurement:
on the unloaded test drive at 50 Hz it read 228 V while a multimeter read about 247 V. The current
follows the drive's `Fd.06` resolution and uses the factory 0.01 A step until that register is read.

### State and diagnostics

| Entity | Type | Default |
|---|---|---|
| Running | binary sensor, `running` | enabled |
| Fault | binary sensor, `problem` | enabled |
| Fault code | enum sensor | enabled |
| Firmware version | diagnostic sensor | disabled |
| Run hours | diagnostic duration sensor, h | disabled |
| Powered hours | diagnostic duration sensor, h | disabled |
| Load type | diagnostic sensor, G or P | disabled |

The fault code sensor translates every documented code; an unknown non-zero code has its own
`Unknown code` state and still switches the Fault binary sensor on. A missing value is unknown,
while a real zero stays zero.

### Controls

| Entity | What it does |
|---|---|
| Frequency setpoint | Number in Hz, 0 to `min(F0.10, F0.12)`, step 0.01. |
| Operation | Select: stop, forward or reverse. |
| Reset fault | Button, sends control-word command 7; **disabled by default**. |

The frequency setpoint shows the bus setpoint converted to hertz. Its allowed maximum is the
smaller of `F0.10` and `F0.12`: both limits must be known and positive, otherwise the number is
unavailable. The library converts the value to a percentage of `F0.10`. Before a write the
integration checks the driven sources: a known `F0.03` other than 9 or `F0.07` other than 0 rejects
the write and names the parameters to change on the drive. No register is written for a rejected
value.

The operation selector follows the drive status word. Stop sends ramp stop and is always allowed.
Forward or reverse is rejected when the raw fault code is non-zero (even if it is not a documented
code), when a known `F0.02` is not 2, or when the drive is already running in the opposite
direction. Stopping before changing direction is deliberate: the drive accepts an on-the-fly
reverse, but the first version does not expose that as a safe default. Choosing the current
operation sends no command.

All writes happen only after an explicit entity action. Setup, reload, unload and startup never
write the control word. The integration never writes `F0.02`, `F0.03`, `F0.07`, `F0.10`, `F0.12`,
`Fd.06` or other configuration parameters.

### Fault reset safety

The reset button is disabled by default. On the tested drive, clearing a fault was followed by the
drive starting without a new start command. The exact cause is still under investigation: the unit
had `F8.18 = 0` (a latched START can take effect on fault reset) and `FA.38 = 1` (automatic restart
after power-up), but controlled communication and PID fault-reset tests did not reproduce the start
for either `F8.18` value. The integration neither reads nor changes `F8.18` or `FA.38`; check those
parameters on the drive and make the mechanism safe before enabling the button.

A ramp stop from 50 Hz took about 11 seconds on the tested unit. The state follows the drive's
status word during the ramp.

## Diagnostics

Download diagnostics for the config entry or the device. The file contains:

- entry data with the serial port path replaced by `**REDACTED**`;
- manufacturer, model `STV050`, firmware version and load type;
- measurements, operation word and status, fault word and code;
- control settings, both frequency limits, current resolution and counters;
- the last exchange error and the last fast update report;
- integration and library versions;
- raw holding registers for all components, with reserved words preserved.

If the drive is silent the file is still produced with the entry data, versions, the last error and
a raw-register read error instead of the dump. There are no credentials or serial number in the
file.

## Known limitations

- Only STV050U22M2 with firmware V1.120-2 is live-verified. Other models, 380 V drives, other
  firmware, loaded current/torque scales, counters and a Modbus TCP gateway remain unverified.
- The drive reports no model or serial number. Replacing a drive at the same link and address is
  indistinguishable from the old one; the entity identifiers and history are kept.
- There is no temperature entity. `F7.07` reads 0 on the tested 220 V drive; it is intended for
  380/400 V drives and has not been verified on one.
- Control settings are read-only. The integration does not write drive parameters, change the bus
  address or enable bus control.
- There are no repair flows and no actions in the first version. Control-source problems appear as
  translated entity errors.
- Commands are not confirmed by the library write. The integration refreshes afterwards, but the
  state can lag until the drive reports the new status.
- A non-zero `Fd.04` communication timeout can make the drive report a communication fault when
  polling stops. That is a drive-side supervision setting, not something the integration changes.

## Troubleshooting

- **No answer in the config flow**: check `Fd.00`, `Fd.01`, `Fd.02`, the port and the protocol
  `Fd.05 = 1`. Check that the serial port is not held by the YAML `modbus:` setup or another
  program.
- **Forward/reverse is rejected**: check `F0.02 = 2` and reset a non-zero fault code first. A
  direction change requires selecting **Stop** first.
- **Frequency setpoint is unavailable**: wait for the slow settings read or check `F0.10`/`F0.12`.
  The setpoint is unavailable until both limits are read and positive.
- **Version, counters or current resolution stay unknown**: those reads are optional; the rest of
  the telemetry remains available. The error appears in diagnostics and at debug level in the log.
- **Entities are unavailable after about 15 seconds**: three fast polls failed. Restore the bus;
  the next successful poll recovers the entities without reloading the entry.
- **A translation key appears instead of text**: the browser has a stale translation cache. Do a
  hard reload of the page; restarting Home Assistant is not required.

## Use cases and automation examples

Pumps and fans benefit from a target frequency while the drive remains responsible for acceleration
and protection. Controls are explicit actions, so an automation is a conscious choice by the user;
it never runs during setup or reload.

Notify when the drive reports a fault:

```yaml
alias: STV050 fault notification
trigger:
  - platform: state
    entity_id: binary_sensor.systemevar_hertz_stv050_address_1_fault
    to: "on"
action:
  - action: persistent_notification.create
    data:
      title: SystemeVar Hertz fault
      message: >-
        The drive reports {{ states('sensor.systemevar_hertz_stv050_address_1_fault_code') }}.
```

Set a target and start the drive from a script, after the user has checked that the mechanism is
safe:

```yaml
alias: STV050 run at 30 Hz
sequence:
  - action: number.set_value
    target:
      entity_id: number.systemevar_hertz_stv050_address_1_frequency_setpoint
    data:
      value: 30
  - action: select.select_option
    target:
      entity_id: select.systemevar_hertz_stv050_address_1_operation
    data:
      option: forward
```

Adjust entity ids to your device name. The integration rejects the start if the drive reports a
fault, does not accept bus commands, or is running in the opposite direction.

## Removal

Remove the integration from **Settings → Devices & services**. Then remove the
`custom_components/systemevar_hertz` directory if it was installed manually, and remove the
integration repository in Marketplace if it was added manually. The shared `modbus` connection and
other modbus devices are not affected.

## Verification and development

The live checklist is in [`docs/live-check.md`](docs/live-check.md). The library was bench-tested
on 2026-12-17/18 without a motor; the Home Assistant integration still needs its own live report in
`docs/live-checks/`. The first `0.1.0` release is therefore published as a pre-release; after a
successful live check the pre-release flag is removed from the same release.

Install the test stack from `requirements_test.txt` and run the suite:

```bash
python -m pytest --cov=custom_components/systemevar_hertz --cov-report=term-missing
```

On Windows the Home Assistant harness needs the shims shipped in `scripts/winshim` and the socket
plugin disabled:

```powershell
$env:PYTHONPATH = "$PWD\scripts\winshim"
python -m pytest -p ha_socket_off --cov=custom_components/systemevar_hertz
```

On Linux/CI both the `PYTHONPATH` setting and `-p ha_socket_off` are omitted. The tests use the
`modbus-connection` mock backend; no hardware is needed.

## Brand

The brand images in `custom_components/systemevar_hertz/brand/` are derived from the SystemeVar
Hertz series logo at
<https://static.systeme.ru/GbkKGDGjVadECrprXInBLNLviebe8JpMdhXSm0hW.svg>. The manufacturer logo
(`Système electric`) is at
<https://systeme.ru/_nuxt/img/brand-logo-new1.6b12864.svg> and is kept in
[`docs/images/systeme-electric.svg`](docs/images/systeme-electric.svg). The marks belong to
Systeme Electric.

## License

MIT.
