"""Pydantic schemas synchronized with contracts/openapi.yaml v1.0."""

from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field, model_validator

from ..constants import ALGO_VERSION, EXPORT_SCHEMA_VERSION


class HealthResponse(BaseModel):
    status: str
    api_version: str
    openapi_version: str
    algo_version: str = ALGO_VERSION
    mandatory_disclaimer: str
    demo_mode: bool = False
    service_mode: bool = False


class ScannedDevice(BaseModel):
    name: str
    address: str
    rssi: Optional[int] = None
    is_qcrt: bool = False


class DeviceScanResponse(BaseModel):
    devices: List[ScannedDevice]
    bluetooth_available: bool = True
    error_code: Optional[str] = None
    detail: Optional[str] = None
    mandatory_disclaimer: str


class DeviceConnectRequest(BaseModel):
    mode: Literal["simulated", "demo", "file_replay", "ble"]
    address_or_path: Optional[str] = None
    seed: int = 42


class DeviceConfigModel(BaseModel):
    hold_duration_s: float = Field(default=5.0, ge=5.0, le=10.0)
    record_duration_s: float = Field(default=10.0, ge=5.0, le=15.0)
    led_mode: Literal["WHITE", "GREEN_525NM", "OFF"] = "WHITE"
    ci_method: Literal["residual", "moving_block"] = "moving_block"
    force_min_n: float = 3.0
    force_max_n: float = 5.0
    enable_g9_cold_hands: bool = False
    enable_spike_rejection: bool = True
    g7_mode: Literal["absolute", "cnr"] = "absolute"
    g7_min_cnr: float = Field(default=6.0, ge=1.0, le=30.0)
    quality_good_min_r2: float = Field(default=0.95, ge=0.5, le=0.999)
    quality_good_max_ci_rel_width: float = Field(default=0.25, ge=0.01, le=2.0)
    quality_good_max_spikes: int = Field(default=4, ge=0, le=100)
    bootstrap_seed: int = 1337
    session_id: Optional[int] = None

    @model_validator(mode="after")
    def _validate_force_band(self) -> "DeviceConfigModel":
        if self.force_min_n <= 0.0 or self.force_max_n <= self.force_min_n:
            raise ValueError("Require 0 < force_min_n < force_max_n")
        return self


class ConfigAckResponse(BaseModel):
    config_hash: str
    config: DeviceConfigModel
    locked: bool = False
    active_session_id: Optional[int] = None
    mandatory_disclaimer: str


class ConfigChangeRecord(BaseModel):
    change_id: int
    old_config_hash: str
    new_config_hash: str
    changed_at: str
    hold_duration_s: float
    led_mode: str
    enable_g9_cold_hands: bool


class DeviceInfoResponse(BaseModel):
    mode: str
    firmware_version: str
    protocol_version: int
    algo_version: str = ALGO_VERSION
    config_hash: str
    mandatory_disclaimer: str
    connected: bool = False
    address: Optional[str] = None
    name: Optional[str] = None
    last_seen: Optional[str] = None
    device_status: Literal["OK", "Check hood"] = "OK"
    demo_mode: bool = False


class TrialStartRequest(BaseModel):
    session_id: int
    scenario: str = Field(default="nominal", pattern=r"^[A-Za-z0-9_-]{1,64}$")
    true_tau_s: float = Field(default=1.5, ge=0.3, le=15.0)
    fault: Optional[str] = Field(default=None, pattern=r"^[A-Za-z0-9_-]{1,32}$")
    seed: int = 42


class TrialStartResponse(BaseModel):
    trial_id: int
    session_id: int
    state: str
    mandatory_disclaimer: str


class TrialAbortResponse(BaseModel):
    trial_id: int
    aborted: bool
    state: str
    mandatory_disclaimer: str


class CreateSessionRequest(BaseModel):
    subject_code: str = Field(..., pattern=r"^[A-Za-z0-9_-]{1,32}$")
    source_type: Literal["simulated", "demo", "bench", "ble", "serial"]
    consent_verified: bool = False
    mst_tone: Optional[int] = Field(default=None, ge=1, le=10)
    hand: Optional[Literal["left", "right"]] = None
    finger: Optional[Literal["thumb", "index", "middle", "ring", "little"]] = None
    hood_id: Optional[str] = Field(default=None, pattern=r"^[A-Za-z0-9_-]{1,32}$")
    led_mode: Optional[Literal["WHITE", "GREEN_525NM", "OFF"]] = None
    ambient_light_lux: Optional[float] = Field(default=None, ge=0.0, le=200000.0)
    operator_id: Optional[str] = Field(default=None, pattern=r"^[A-Za-z0-9_-]{1,32}$")
    notes: Optional[str] = Field(default=None, max_length=256)


class SessionSummary(BaseModel):
    session_id: int
    subject_code: str
    source_type: str
    consent_verified: bool
    mst_tone: Optional[int] = None
    hand: Optional[str] = None
    finger: Optional[str] = None
    hood_id: Optional[str] = None
    led_mode: Optional[str] = None
    ambient_light_lux: Optional[float] = None
    operator_id: Optional[str] = None
    algo_version: str = ALGO_VERSION
    notes: Optional[str] = None
    created_at: str
    trial_count: int = 0
    mandatory_disclaimer: str


class RejectionReasonCount(BaseModel):
    reason: str
    count: int


class SessionStatsSummary(BaseModel):
    session_id: int
    total_trials: int
    accepted_count: int
    rejected_count: int
    quality_counts: Dict[str, int]
    top_rejection_reasons: List[RejectionReasonCount]
    min_refill_s: Optional[float] = None
    median_refill_s: Optional[float] = None
    max_refill_s: Optional[float] = None
    mandatory_disclaimer: str


class RunTrialRequest(BaseModel):
    session_id: int
    scenario: str = Field(default="nominal", pattern=r"^[A-Za-z0-9_-]{1,64}$")
    true_tau_s: float = Field(default=1.5, ge=0.3, le=15.0)
    fault: Optional[str] = Field(default=None, pattern=r"^[A-Za-z0-9_-]{1,32}$")
    seed: int = 42


class ChannelMetricsModel(BaseModel):
    channel: Literal["R", "G", "B", "C"]
    tau_s: float
    t90_optical_s: float
    t90_interp_s: float
    r2: float
    amplitude: float
    offset: float
    contrast_counts: float
    cnr: float = 0.0
    ci_residual_low_s: float
    ci_residual_high_s: float
    ci_block_low_s: float
    ci_block_high_s: float
    passed: bool


class SensorFrame(BaseModel):
    seq_no: int
    timestamp_us: int
    pressure_hpa: float
    temp_c: float
    r: int
    g: int
    b: int
    c: int
    accel_g: List[float]
    gyro_dps: List[float]
    flags: int


class TrialResultResponse(BaseModel):
    trial_id: int
    session_id: int
    passed: bool
    quality_label: Literal["Good", "Fair", "Rejected"] = "Rejected"
    failed_gate_mask: int
    primary_failed_gate: Optional[str] = None
    primary_channel: Optional[str] = None
    t90_optical_s: Optional[float] = None
    fit_ci_low_s: Optional[float] = None
    fit_ci_high_s: Optional[float] = None
    ci_method: str
    ci_label: str
    t0_s: float
    missed_samples: int
    rejected_spike_count: int = 0
    analyse_us: Optional[int] = None
    device_host_agree: Optional[bool] = None
    device_host_diff: Optional[Dict[str, Any]] = None
    review_status: Literal["ok", "needs review"] = "ok"
    device_result: Optional[Dict[str, Any]] = None
    channels: Dict[str, ChannelMetricsModel]
    config_hash: str
    algo_version: str = ALGO_VERSION
    firmware_version: str
    protocol_version: int
    crc_verified: bool
    dropped_frames_recovered: int
    created_at: Optional[str] = None
    mandatory_disclaimer: str


class ExportRequest(BaseModel):
    format: Literal["csv", "parquet"]
    output_dir: Optional[str] = None


class ExportResponse(BaseModel):
    export_schema_version: str = EXPORT_SCHEMA_VERSION
    data_path: str
    datasheet_path: str
    row_count: int
    mandatory_disclaimer: str
