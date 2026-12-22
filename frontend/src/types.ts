export type TabId = 'demo' | 'live' | 'experiments' | 'replay' | 'diagnose' | 'firmware'

export interface RawGesture {
  raw: number
  id: string
  label: string
  kind: string
  known: boolean
}

export interface TouchBit {
  bit: number
  id: string
  family: string
  electrode: string
}

export interface FrameSemantics {
  raw_gesture: RawGesture
  touch: {
    hex: string
    value: number
    active: TouchBit[]
    families: { touch: boolean; tap: boolean; double_tap: boolean }
  }
  position: {
    valid: boolean
    x: number | null
    y: number | null
    z: number | null
    label: string
  }
  policy: {
    decision: string
    decision_label: string
    action: { code: number; id: string; label: string }
    would_execute: boolean
    mirror_only: boolean
    reason: string
  }
}

export interface FramePayload {
  v: number
  type: string
  boot_id?: string
  seq?: number
  t_ms?: number
  protocol?: string
  firmware_version?: string
  build_id?: string
  board?: string
  sketch?: string
  driver?: string
  config?: Record<string, unknown>
  capabilities?: string[]
  step?: string
  status?: string
  attempt?: number
  return_code?: number | null
  message?: string
  position_valid?: boolean
  xyz?: [number, number, number] | null
  demo_xy?: [number,number] | null
  filtered_xyz?: [number,number,number] | null
  sd?: number[] | null
  cic?: number[] | null
  library_xyz?: [number, number, number]
  gesture_id?: string
  decided_ms?: number
  pointer_active?: boolean
  tap_pending?: boolean
  gesture_code?: number
  gesture_raw?: number
  gesture_word?: number
  touch_raw?: number
  touch_word?: number
  airwheel_raw?: number
  airwheel_valid?: boolean
  system_info?: number
  output_mask?: number
  dsp_running?: boolean
  clipping?: boolean
  raw_hex?: string
  frame_seq?: number
  policy?: Record<string, unknown>
  tx_dropped?: number
  [key: string]: unknown
}

export interface RecordEnvelope {
  record: 'frame' | 'error'
  trajectory?: {class:string;start_ms:number;end_ms:number;start_seq:number;end_seq:number}
  kind?: string
  host_ms?: number
  received_at?: string
  raw_line?: string
  raw_preview?: string
  code?: string
  message?: string
  frame?: FramePayload
  semantics?: Partial<FrameSemantics>
}

export interface Finding {
  id: string
  severity: 'critical' | 'warning' | 'info' | string
  title: string
  summary: string
  evidence: Array<Record<string, unknown>>
  next_steps: string[]
  confidence: string
  rule_version: string
}

export interface ScopeState {
  source: 'idle' | 'serial' | 'simulator'
  session_id: string | null
  scenario: string | null
  windows_port: { port: string | null; status: string; detail: string; open_age_ms: number }
  link: {
    status: string
    protocol: string | null
    valid_frames: number
    total_bytes: number
    errors: Record<string, number>
    open_age_ms: number
    last_valid_host_ms: number | null
    last_error: { code: string; message: string; host_ms: number } | null
  }
  firmware: {
    phase: string
    build_id: string | null
    firmware_version: string | null
    board: string | null
    sketch: string | null
    driver: string | null
    boot_id: string | null
    config: Record<string, unknown>
    capabilities: string[]
    init_steps: Record<string, FramePayload>
    failed_steps: FramePayload[]
  }
  stream: {
    records: number
    samples: number
    events: number
    heartbeats: number
    stats: number
    arrival_rate_hz: number | null
    median_arrival_interval_ms: number | null
    sequence_gaps: number
    boot_changes: number
    frame_age_ms?: number | null
    sample_age_ms?: number | null
    heartbeat_age_ms?: number | null
    last_sample_host_ms: number | null
    last_frame_host_ms: number | null
    latest_stats: Record<string, unknown>
  }
  position: {
    status: string
    samples: number
    valid: number
    invalid: number
    valid_ratio: number | null
    last_valid: { host_ms: number; x: number; y: number; z: number; seq?: number } | null
  }
}

export interface Scenario {
  id: string
  label: string
  description: string
}

export interface BuildState {
  phase: string
  action: 'compile' | 'upload' | null
  build_id: string | null
  target: Record<string, unknown>
  started_at: string | null
  finished_at: string | null
  return_code: number | null
  message: string
  logs: string[]
  log_truncated: boolean
}

export interface FirmwareStatus {
  build: BuildState
  source: {
    sketch_dir?: string
    manifest_sha256?: string
    build_id?: string
    generated_build_id?: string | null
    generated_status?: string
    files?: Array<{ path: string; bytes: number; sha256: string }>
    file_count?: number
    error?: string
  }
  device_reported_build_id: string | null
  source_vs_device: 'match' | 'mismatch' | 'unknown'
  cli_config: { cli_path: string; fqbn: string; board_options: string; port: string }
  sketch_path: string
  limits: string
}

export interface Snapshot {
  type: 'snapshot'
  state: ScopeState
  samples: RecordEnvelope[]
  events: RecordEnvelope[]
  findings: Finding[]
  firmware: BuildState
  scenarios: Scenario[]
  protocol: { name: string; version: number }
}

export interface SessionSummary {
  id: string
  started_at: string
  ended_at: string | null
  source: string
  is_simulated: boolean
  scenario: string | null
  port: string | null
  status: string
  protocol: string | null
  firmware_version: string | null
  build_id: string | null
  summary: Record<string, unknown>
}

export interface ExpectedOption {
  id: string
  label: string
}

export interface TrialAnalysis {
  outcome: string
  outcome_label: string
  events: Array<Record<string, unknown>>
  observed_classes: string[]
  matching_events: number
  observed_offset_ms: number | null
  position_valid_ratio: number | null
  matching_label: string
  note?: string
}

export interface Trial {
  id: string
  session_id: string
  expected: string
  expected_label?: string
  start_ms: number
  end_ms: number | null
  material: string
  thickness_mm: number | null
  hand: string
  distance_cm: number | null
  region: string
  hid_result: string
  notes: string
  status: 'active' | 'completed' | 'voided'
  revision: number
  analysis: TrialAnalysis
}

export interface TrialSummary {
  gesture_metrics?: { attempts:number; detected:number; correct:number; detection_rate:number|null; classification_rate:number|null; success_rate:number|null; idle:number; false_triggers:number; hid_checked:number; hid_ok:number }
  total: number
  completed: number
  active: number
  voided: number
  outcomes: Record<string, number>
  by_expected: Record<string, number>
  correct_like: number
  correct_rate: number | null
  trials: Trial[]
  definition: string
}

export interface ReplayPayload {
  session: SessionSummary
  records: RecordEnvelope[]
  findings: Finding[]
  summary: Record<string, unknown>
  trials: Trial[]
  skipped_lines: number
}

export interface ChatMessage {
  id: number | string
  session_id: string | null
  role: 'user' | 'assistant'
  content: string
  evidence?: {
    window?: { start_ms: number; end_ms: number }
    tools_called?: string[]
    rule_ids?: string[]
    outbound_summary?: Record<string, unknown>
  } | null
  created_at?: string
}

export interface AIConfig {
  base_url: string
  model: string
  timeout_seconds: number
  env_key_present: boolean
  note: string
}

