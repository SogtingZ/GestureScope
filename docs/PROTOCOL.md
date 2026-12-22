# MGC1 遥测协议

版本：`mgc.telemetry/1`

串口：115200 baud、8 数据位、无校验、1 停止位（8N1）。文本行只作可维护的传输格式；物理层是 Arduino Nano ESP32 的 USB 串口。

## 0.3.2 增量

quality_blocked 仍为禁止执行，gesture_id 保留原始候选，延迟单击被取消且没有新事件时使用 tap_cancelled。旧固件的 blocked 结合 gesture_code 和 touch_raw 还原。纯观测时轨迹不充分记作 chip_only。两类候选均 action_code=0，试验不计为正确识别。stats 中 clipped_frames 和 valid_frames 是本次启动以来所有匹配帧中的累计值，前端最近 100 个采样是独立的显示窗口。状态变化上报采用 DataOutputEnableMask 位 17 和 18，定义见 [Microchip 接口手册第 39 页](https://ww1.microchip.com/downloads/en/DeviceDoc/40001718E.pdf#page=39)。

## 0.3.1 增量

MGC1 兼容旧记录。统计中的 probes 和 probe_errors 分别累计空闲快照请求和写入失败。缺少字段时按未知处理。初始化阶段报告配置步骤、编号和原因，心跳补报最近状态。missing_path、mode_filter、recovering 标识轨迹不足、模式过滤和信号恢复期，不能算作成功的键鼠输出。

## 0.3.0 增量

0.3 保留 MGC1。详见 [固件说明](../firmware/GestureScopeTelemetry/README.md)。sample 与 event 可带 pointer_active、tap_pending 和 mouse_delta。event 增加 gesture_id 与 decided_ms。优先读取明确的 gesture_id，旧记录再回退到原始码与触摸位图。t_ms 为设备采集时刻，decided_ms 为决定时刻，host_ms 为主机收到记录的时刻。单击在第一个 Tap 后等待 380 ms，事件携带原采样快照，曲线扣除等待时间估算标点。试验按记录到达时间划窗。

## 0.2.0 增量

沿用 MGC1。周期 sample 保留原始字节、位掩码、系统状态、gesture_word、gesture_code、touch_raw 和 xyz，省略重复字段以减少串口占用。对于标准 24 字节帧，后台从原始数据补充 touch_word、airwheel_raw、airwheel_valid、gesture_raw、library_xyz 和 read_ok。raw_line 始终是串口原文。event 保留完整字段。周期目标 20 Hz，识别进行位或位置有效位切换另发样本，事件独立上报。相同设备时间、原始序号和 XYZ 的点只绘制一次。

依据 [Microchip DS40001718E，第 39–44 页](https://ww1.microchip.com/downloads/en/DeviceDoc/40001718E.pdf#page=39)，0xA0 在原掩码上启用第 31 位变化通知，0xA1 锁定 0x1E。解析器按存在字段的长度推进偏移，接收不超过 24 字节的受支持布局，超过读取长度的包丢弃并计数。heartbeat 增加 init_ok、init_step、init_status、control。控制宏开启后 mirror_only=false 只表示固件执行输出策略，电脑是否响应由实验员确认。顶层 trajectory 是主机计算的独立候选，不属于串口原文。

## 帧格式

```text
@MGC1 <4 位十六进制 CRC> <UTF-8 JSON>\n
```

- CRC：CRC-16/CCITT-FALSE，多项式 `0x1021`，初值 `0xFFFF`，不反射，无最终异或。标准向量：ASCII `123456789` → `0x29B1`。
- 校验范围：第二个空格之后的 JSON 原始 UTF-8 字节，不包含尾部 `\n`。
- 帧首 `@MGC1 ` 大写；CRC 用大写或小写十六进制发送均可，主机按十六进制解析。
- 每条 JSON 顶层都有 `"v":1` 和 `"type"`。未来改变不兼容字段时提升版本，不原地改变旧字段语义。
- 主机最大行缓冲 16 KiB。半行、粘包、非法 UTF-8、CRC 失败、非法 JSON、非对象 JSON、未知版本、旧文本均是独立解码事件，不会让服务退出。

编码示例见 `backend/gesture_scope/protocol.py`；固件在 `sendBody()` 与 `crc16Update()` 实现同一算法，并有独立测试向量与 Python 解码器交叉验证字段。

## `hello`

每次启动先发送，重新握手后电脑也能识别晚打开的当前运行构建。

```json
{
  "v": 1,
  "type": "hello",
  "protocol": "mgc.telemetry/1",
  "firmware_version": "0.3.0",
  "build_id": "4cfc9c2ffa3e5550",
  "board": "arduino_nano_esp32",
  "sketch": "GestureScopeTelemetry",
  "driver": "TelemetryMGC3130/1.1",
  "boot_id": "每次启动变化的标识",
  "capabilities": ["sample", "event", "policy_mirror", "raw_frames"],
  "config": {
    "profile": "diagnostic_no_hid",
    "sample_rate_hz": 20,
    "airwheel_enabled": false,
    "gestures_enabled": true,
    "touch_enabled": true,
    "cooldown_ms": 320,
    "hold_ms": 950,
    "double_ms": 380,
    "multi": false,
    "fallback": false,
    "wheel_step": 3,
    "mapping_version": "scope/3",
    "raw_driver": "TelemetryMGC3130/DFRobot raw enum v1"
  }
}
```

`build_id` 是规范化源码清单 SHA-256 的前 16 位。清单只包含草图中的源码与头文件，不包含生成的 `build_info.h`；因此重复生成不会改变构建标识，编辑任一源文件则会改变它。`build_id` 只有固件正确注入时才可信，主机把链接快照、生成头和设备自报分栏显示。

## `init`

初始化每一步都报告开始、结果、尝试次数和错误文本。`return_code=null` 表示该步骤没有整数返回码。

```json
{"v":1,"type":"init","boot_id":"…","t_ms":245,"seq":0,"step":"i2c_scan","status":"ok","attempt":1,"return_code":0,"message":"找到 0x42"}
```

实际步骤：`i2c_scan`、`sensor_reset_begin`、`airwheel_off`、`gestures_on`、`touch_on`、`data_output_lock`。状态包括 `start`、`retrying`、`ok`、`failed`、`skipped`。失败后固件继续心跳并保留 `phase=init_failed`，不再产出传感器样本。

## `sample`

周期坐标采样，默认目标 20 帧/秒。每个 `seq` 只属于 `sample`，事件使用独立计数器，因此事件插入不会制造样本序号缺口。

```json
{
  "v": 1,
  "type": "sample",
  "boot_id": "…",
  "seq": 42,
  "t_ms": 2100,
  "frame_seq": 17,
  "raw_hex": "180011911e000080…",
  "output_mask": 30,
  "system_info": 129,
  "position_valid": true,
  "dsp_running": true,
  "clipping": false,
  "gesture_code": 0,
  "gesture_raw": 0,
  "gesture_word": 0,
  "touch_raw": 0,
  "touch_word": 0,
  "airwheel_raw": 0,
  "airwheel_valid": false,
  "xyz": [29802, 25224, 47035],
  "library_xyz": [29802, 25224, 47035],
  "read_ok": true
}
```

字段语义：

| 字段 | 来源与含义 |
|---|---|
| `seq` | 主机遥测的单调样本序号，每个 `boot_id` 从 0 开始 |
| `t_ms` | 固件 `micros()` 扩展的启动后单调毫秒，不当作 Windows 时间 |
| `frame_seq` | MGC3130 `Sensor_Data_Output` 帧头序号，仅用于原始帧对照 |
| `raw_hex` | I²C 收到的消息字节（常规配置为 24 字节）；输出帧头/结构来自固定驱动和 Microchip GestIC 库接口资料 |
| `output_mask` / `system_info` | 原始字样。`system_info` 按位解码 position/airwheel/raw/noise/environment/clipping/DSP，保留原值便于核对 |
| `gesture_code` / `gesture_raw` | 库 `getGestureInfo()` 的原始 0–7 枚举；不等于旧草图的重编号 |
| `gesture_word` | 32 位原始手势字样，保留未来可能用到的位 |
| `touch_raw` / `touch_word` | 原始触摸低 15 位与完整 32 位字样；触摸计数器等高位不丢失 |
| `xyz` | 仅当 `position_valid=true` 且库有位置时为三个未标定原始计数，否则必须为 `null` |
| `library_xyz` | 库三个 getter 实际返回；无效位置时它们可能是零填充，界面必须与 `xyz` 分开 |
| `read_ok` / flags | 本帧读取与系统位，诊断使用 |

固件不把原始计数换算为厘米。没有校准和误差数据时，任何物理单位或精度声称都没有依据。

## `event`

事件独立于周期采样发送，包含原始字段、判定和动作。下面只列关键字段。

```json
{
  "v": 1,
  "type": "event",
  "boot_id": "…",
  "seq": 3,
  "t_ms": 2400,
  "position_valid": true,
  "xyz": [29800, 25200, 47000],
  "gesture_code": 2,
  "gesture_id": "flick_lr",
  "decided_ms": 2400,
  "touch_raw": 0,
  "policy": {
    "decision": "recognized",
    "reason": "chip",
    "action_code": 1,
    "action_id": "next_page",
    "mirror_only": true
  }
}
```

常用 policy.decision 值如下。

- recognized 代表离散动作通过判定，检查 mirror_only 确认是否只预览。
- state 是接近或悬停，contact 是普通电极接触。
- cooldown_blocked 表示与上次获准动作间隔小于 cooldownMs，默认 320 ms。
- conflict 表示触摸、跟随或几何方向冲突。quality_blocked 表示 DSP 停止或削顶。
- ignored_garbage 是原生拒识，unbound 是未绑定输入，same_state 可标记迟到双击。历史镜像记录可出现 touch_fallback。

`mirror_only=true` 永远不代表真实 HID 或目标软件已执行。策略镜像不初始化 TinyUSB 键鼠。

## `heartbeat` 与 `stats`

`heartbeat` 至少每秒一次，带 `boot_id`、`build_id`、`firmware_version`、`phase`。它让上传完成后的验证不完全依赖可能刚好错过的首次 hello。

`stats` 至少每秒一次，包含固件计数器：`polls`、`transfer_not_ready`、`i2c_read_failures`、`short_reads`、`frames_received`、`matched_frames`、`unmatched_frames`、`config_writes`、`config_errors`、`last_read_count`、`loop_p95_us`、`tx_dropped`。`tx_dropped` 是固件明确丢弃的遥测数；USB/主机侧是否漏收仍由主机序号缺口单独判断。

## 原始语义表

手势 `getGestureInfo()`：

| 原始码 | 语义 |
|---:|---|
| 0 | 无手势 |
| 1 | garbage，拒识 |
| 2 | flick L→R |
| 3 | flick R→L |
| 4 | flick D→U |
| 5 | flick U→D |
| 6 | circle clockwise，仅 AirWheel 关闭时 |
| 7 | circle counterclockwise，仅 AirWheel 关闭时 |

触摸低 15 位：

| 位 | 位族 | 电极 |
|---:|---|---|
| 0–4 | touch | down、left、up、right、center |
| 5–9 | tap | down、left、up、right、center |
| 10–14 | double-tap | down、left、up、right、center |

掩码分别 `0x001F`、`0x03E0`、`0x7C00`。同一帧可以有多个位，界面不可把它们折叠成一个布尔“点击”。字段位定义依据固定驱动源码及 Microchip《MGC3030/3130 GestIC Library Interface User Guide》（DS40001718E）；真实硬件验收前应再用现场原始帧核对驱动版本。

## 主机的未知与错误语义

- 没有样本：不知道位置状态，不生成 XY/Z 曲线。
- 有样本但 `position_valid=false`：位置无效，不画原点。
- 有效位置从未变化：只能说明当前样本范围内 XYZ 原始计数不变，可能是手没有移动。
- 原始码 1：收到了拒识类别，不能解释为“没有串口数据”。
- 同一手势的冷却拦截：硬件和识别链已产出事件，但镜像策略不产生动作。
- 旧文本或 CRC 错：不计入有效帧，也不得从乱码中提取坐标。


## 0.3.3 联合采集

hello.config 增加 approach_enabled 和 position_only，心跳补报 position_only。0xA0 的参数为 0x8006001E 去掉 bit31 后的 0x0006001E。采样可能因事件额外发送，关联同一传感器读数时用 boot_id、t_ms 和 frame_seq。纯观测允许分析削顶帧，HID 模式仍阻止输出。policy.decision 为 path_candidate 时 gesture_code 仍为 1，gesture_id 是轨迹方向，reason 为 garbage_path。这类候选不会产生动作，也不会计作成功。

## 0.3.4

0x91 可包含 CIC、SD，两字段各为五路 float32，顺序 S/W/N/E/C；固件以 JSON 数组 cic、sd 发送，缺失或不合法时为 null。filtered_xyz 是单独的 EMA 显示值，原始 xyz 和 position_valid 不被覆盖。心跳增加 afe_applied 列表，-1 表示未知/原值未读取。PPT 动作可依据芯片、XYZ 或 SD；reason 区分来源。原始 gesture_code 从芯片读取，拒识补判仍保留原始码。

## 0.3.5

PPT 预设的 AFE 匹配覆盖所有偏离空场中点的通道，并在最佳候选附近细调。翻页不再默认信任单独芯片方向；独立轨迹翻页需要 XYZ 与 SD 双重确认并等待离场。X/Y 接近量程边界的点仍记录原始有效标志，但不参与 PPT 轨迹确认。方向交换与反向参数供明确标注的轴向校准使用。

## 0.3.6

PPT 请求掩码低字节 0x17。ppt_preview 表示芯片轻击、双击或画圈，仅展示，action_code 为 0。ppt_short 需要芯片方向与 80–420 ms 内至少 4 点、净位移 ≥7000、主轴路径效率 ≥80% 且横向偏移总量不超过主位移一半的轨迹一致。ppt_sd 可使用此前 180 ms 内的电极交叉证据。filtered_xyz 遇 XY 贴边或削顶置空，原始 xyz 保留。

## 0.3.7

ppt_timing 仅确认芯片水平划动。最近 400 ms 内东西电极去基线后的响应时间重心至少相隔 10 ms，方向须与芯片一致。两侧振幅均须达到 30，拒绝单点尖峰和南北同时强响应。保留几何冲突、相反水平方向、削顶和冷却保护。此规则不会把拒识码直接映射为按键。

## 0.3.8

PPT 补判 ppt_timed_recovery 只在原始码为 1 且东西电极时序与连续 X 位移一致时触发。最近 400 ms 中至少两个未触边位置相隔 ≥35 ms，末点距事件 ≤200 ms，X 净位移至少 4200（仅两点时至少 6000），达到累计 X 行程的 80%，且不小于 Y 净位移的两倍。几何方向冲突或反向水平电极信号阻止补判。保留原始拒识码，统计时分开计算芯片拒识和软件补判。
