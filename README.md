# ha-systemevar-hertz

Home Assistant integration for the **SystemeVar Hertz** variable frequency drives (series
**STV050**) from Systeme Electric. The family has 15 models from 0.4 to 30 kW, single-phase
220 V and three-phase 380 V; the instance available for verification is the single-phase
**STV050U22M2** (2.2 kW).

The repository is being prepared. The protocol and register map live in
[`systemevar-hertz-modbus-library`](https://github.com/sergeyastakhov/systemevar-hertz-modbus-library);
the device facts and the live verification programme live there in
[`docs/stv050/`](https://github.com/sergeyastakhov/systemevar-hertz-modbus-library/tree/main/docs/stv050).

![SystemeVar Hertz](docs/images/systemevar-hertz.svg)

![SystemeVar Hertz STV050 family](docs/images/systemevar-hertz-stv050-family.png)

*The STV050 family; manufacturer illustration.*

## Current scope

The first change covers the config flow, telemetry, diagnostics and controls over Modbus: a
frequency setpoint, the run/stop/reverse operation choice and a fault reset. The drive must be
configured to accept commands from the bus (`F0.02 = 2`, `F0.03 = 9`, `F0.07 = 00`); the
integration does not change those parameters itself and explains what to set when control is
not enabled. Every command is an explicit user action; the integration does not start the drive
at setup or on restart.

The fault-reset button is disabled by default. On the tested drive, clearing a fault was followed
by the drive starting without a new start command; the cause is not confirmed (possibly a
previously latched run command). Make sure the motor and mechanism are safe before enabling and
pressing it. The reset button is opt-in for that reason. The drive's own auto-restart settings
matter here: on the tested unit `FA.38 = 1` (auto-restart after power-up) and `F8.18 = 0` (the
drive responds to an active START at a fault reset). The integration neither reads nor changes
these two parameters; check them on the drive, and set `F8.18 = 1` and/or `FA.38 = 0` if a restart
would be unsafe. `F8.18 = 0` is a known mechanism that permits such a restart, but controlled
communication-fault and PID-fault reset tests did not reproduce it with either `F8.18` value;
the exact cause of the observed restart is still open.

The protocol requires the drive to be set to `Fd.05 = 1` (standard Modbus) and supports only
functions `0x03` and `0x06` (one-word writes). The tested drive accepted reads up to 16 words,
although the manual states 12; the library reads in blocks that respect the tested limit.

The drive's reported output voltage (`D0.03`) is not a calibrated true-RMS measurement on no
load: at 50 Hz it read 228 V against about 247 V on the multimeter, and at 12.5 Hz 22 V
against about 53 V. Treat `D0.03` as the drive's indication, not as a metrology-grade voltage.
The line-to-line output itself is a PWM waveform with a stepped envelope, not a sine; see the
library's device facts for the measured traces. A ramp stop from 50 Hz took about 11 s on the
tested unit; entity state follows the drive status during the ramp.

The drive does not report a model or a serial number over Modbus. The integration therefore
does not ask for a model: the device is named `SystemeVar Hertz STV050 (address N)` and its
config entry is identified by the link and the bus address. Rename the device if you want the
exact model on the card. Replacing the drive at the same address is indistinguishable from the
old one; entity identifiers and history are kept.

## Verification

The live checklist is in [`docs/live-check.md`](docs/live-check.md). The library and its register
map were checked against the STV050U22M2 on 2026-12-17 without a motor; the Home Assistant
integration has not yet been checked in a live Home Assistant. Until that report exists the
repository is not installable through the Marketplace.

## Brand

The brand images in `custom_components/systemevar_hertz/brand/` are derived from the
SystemeVar Hertz series logo at
<https://static.systeme.ru/GbkKGDGjVadECrprXInBLNLviebe8JpMdhXSm0hW.svg>. The manufacturer
logo (`Système electric`) is at
<https://systeme.ru/_nuxt/img/brand-logo-new1.6b12864.svg> and is kept in
[`docs/images/systeme-electric.svg`](docs/images/systeme-electric.svg). The marks belong to
Systeme Electric.

## License

MIT.
