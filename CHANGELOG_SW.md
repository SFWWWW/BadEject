# BadEject Software Changelog

All notable software changes are versioned independently from hardware (`hardware/VERSION`).

## [0.1.0] - 2026-12-19 (Step 1A)
### Added
- Machine-readable `BadBus v1` extended protocol contract (`protocol/badbus_eject_schema.json`) covering existing `0x01..0x20` frames plus `device_type=6` (`SHUTTLE_EJECTOR`) and `0x30..0x34` packets (all `<= 250 B`).
- Pure-Python `backend/badbus.py` codec and async `BadBusUDPServer` with 5 Hz host heartbeat and NTP 4-timestamp clock sync.
- Pure-Python RK4 quadratic-drag 3D shuttlecock ballistics solver (`backend/ballistics.py`, `L_drag = 4.6 m`), inverse launcher solver with net-clearance guarantee and novice speed-fence clamping, plus 9-grid `CalibrationLUT`.
- Offline dual-mode AI engine (`backend/ai_engine.py`): `AIPlannerProvider` interface, `LocalRuleAIPlanner` (Mode A presets, Mode B `RallyPaw` `shot_analytics.json` + `BadStep`/`BadArm` weakness diagnosis & drill generation), and Mode C real-time predictive coach with `PREPARE`/`FIRE` pre-slew dispatch.
- Unified multi-modal `SessionRecorder` (`backend/storage.py`) supporting HDF5 when available with automatic isomorphic `session.json + stream.jsonl` fallback.
- Real localhost UDP `BadEjectHardwareSimulator` (`backend/simulator.py`) simulating RPM ramp, servo slew, 2.0 s arming countdown, 1.5 s heartbeat watchdog, hardware E-Stop, Phase-2 DNP jam/proximity fault injection, and virtual athlete emitting `BadStep`, `BadArm`, and `RallyPaw` live pose streams.
- FastAPI aggregation hub (`backend/app.py`) with `/api/v1/*`, `/ws/v1/stream`, and `/ws/v1/vision/rallypaw`.
- Zero-build responsive Web Console (`backend/static/*`) featuring top safety E-Stop bar, clickable 2D 9-grid court canvas, side-elevation RK4 trajectory arc, Mode A/B/C workflows, Web Speech API Chinese voice cues, causal timeline strip, recording panel, and safety fault-injection lab.
- Cross-platform zero-hardware launch scripts (`scripts/run_demo.sh`, `scripts/run_demo.bat`, `scripts/run_demo.command`).
- Protocol, ballistics, AI/safety, and live API/WebSocket `unittest` test suite.
