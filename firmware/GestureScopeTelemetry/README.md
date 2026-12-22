# Gesture Scope 0.3.5 · Arduino 固件与调参说明

适配本组 Arduino Nano ESP32（ESP32-S3）与 MGC3130。解压后保留整个 `GestureScopeTelemetry` 目录，Arduino IDE 打开同名的 `.ino` 文件即可。手势判定运行在板上，电脑上的网页负责观测、标注和分析。默认只预览动作。

## AFE 匹配与电极信号

推荐网页上的校准联合、PPT 预设。校准只在启动时运行且必须空场。先用 Request_Message 读取全部原始 AFE 值（0x50–0x54，南西北东中）。对偏离 CIC 中点的通道粗扫原值附近匹配参数并细调，并从原始 CIC 读数比较。原值读取失败时跳过；写入或采样失败则恢复。无永久参数写入。手工指定 afeMatch 数组时使用 0..255，-1 表示保留原值。

SD 与 CIC 通过 0x91 的 bit12 和 bit11 输出，按 S/W/N/E/C 五路 float32 解码。CIC 遵照协议加 32000。输入信号是否削顶由系统状态标志决定。不要把电极推测当作已标定 XYZ。在 Tuning.h 中可调 i2cClock（默认 400 kHz）、positionAlpha、electrodeMin、electrodeCross、pptTravel、pptVertical、pptChipFallback、pptCooldownMs、pptSwapAxes、pptInvertX、pptInvertY。0.3.5 默认关闭单独芯片候选的翻页，要求有效 XYZ 或 SD 确认；纯轨迹翻页须双重证据并离场。PPT 预设关闭低功耗接近与触摸，收窄原生分类到四向滑动和拒识。HID 仍阻止削顶输出。校准联合和 PPT 都默认启用空场匹配，但原始观测模式保持手势/触摸功能。

## 0.3.5 如何区分识别和输出

原始码 1 表示芯片拒识，2 至 7 分别对应四向划动和两种画圈。纯观测保留削顶标志并分析有效轨迹，不发送键鼠。启用 HID 时削顶会阻止输出。DSP 暂停和恢复期内的事件保留原始分类，quality_blocked 的动作码始终为 0。纯观测时轨迹不足会标为 chip_only，动作码也为 0。请勿将候选当作确认动作。划动验证采用最近 580 毫秒内最多 128 点的滚动窗口，断流后重新积累。板卡从开机起分别统计匹配、有效定位和削顶帧数，上传前后比较时要留意复位。

保持空场上电校准，先静置 10 秒再慢慢移入手掌。若持续出现 clipping，先观察空场与移入时计数的差异，保留原始记录并检查电极环境。请保留默认的按模式保护与 requirePath。

positionOnly 默认 false，启用后仅供定位对照。recoverSwipe 默认 true，仅纯观测允许把 raw 1 对应的合格轨迹标成 path_candidate，保留原始码且动作码为 0。默认输出掩码低位 0x1E 同时包含手势、触摸、转轮字段和 XYZ，取消 bit31 的变化通知。空闲时可用 probeMs 调整状态请求间隔，设为 0 可与交接版对照。配置时跳过非确认帧，超时后按步骤有限重试。

## 运行前核对

| Nano ESP32 丝印 | 模块 | 用途 |
|---|---|---|
| A4、A5 | SDA、SCL | I²C，地址 0x42，100 kHz |
| D2 | EIO0 / D / TS | 芯片拉低表示有数据 |
| D4 | MCLR | 复位 |
| 3V3、GND | VCC、GND | 适用于本项目 3.3 V 模块，其他硬件需另核对规格 |

1. 断开 USB 核对接线，连回数据线。选择 Arduino Nano ESP32、Arduino 引脚编号、Normal mode (TinyUSB)。已通过编译的配置为 Arduino ESP32 Boards 2.0.18-arduino.5，FQBN 为 `arduino:esp32:nano_nora`。驱动和许可证已随草图提供。
2. 确认 `Tuning.h` 中 `GESTURE_SCOPE_HID` 为 0。若使用完整项目，在「设备与固件」链接本目录，保存并生成 build_info.h。也能在项目根目录运行 `python tools/prepare_build_info.py`。单独固件包已附出厂构建头，改源码后用附带工具重算。
3. 关闭占用串口的监视器和网页连接，验证后上传。打开观测台「真实串口」，刷新并连接最新 COM，115200 8N1。仅看字符输出时可单独打开 IDE 串口监视器，两端不可同时打开。先等初始化完成，再做动作。
4. 使用空白测试文档，确认每个动作的预览和拦截记录。需要实际控制时将宏改为 1，**保存、重算、重新编译上传、核对新构建**。开启后只要板卡运行就可能输出按键与点击。关闭网页不关闭 HID。意外操作时拔下 USB，改回 0 再上传。只做翻页建议将 `pointer` 设为 false。
5. CLI 可用时可只编译。下面命令在草图目录的上一级运行，不会上传。

```sh
arduino-cli compile --fqbn arduino:esp32:nano_nora GestureScopeTelemetry
```

## 代码阅读顺序

| 文件 | 用途 | 修改建议 |
|---|---|---|
| GestureScopeTelemetry.ino | Arduino 入口，将 setup、loop 转给运行时 | 不必把其余代码复制进这里 |
| Tuning.h | 所有常用判定参数、键鼠开关与编译期校验 | 每次只改一个值 |
| TelemetryMGC3130.cpp / .h | DFRobot MIT 驱动派生版，记录 TS、收包、原始字段与初始化响应 | 短读、未匹配持续增长时先抓包 |
| GestureScopeRuntime.cpp / .h | 初始化、构造 Observation、发送 MGC1、调用键鼠输出 | 加遥测字段或改变发送频率 |
| GestureEngine.h | 纯 C++ 状态机，observe 处理匹配帧，tick 处理单击超时和离场 | 增加判定时同步增加测试 |
| Control.h | 按键、滚轮、点击和相对鼠标移动，宏关闭时输出函数为空 | 改键位时同步更新网页与实验说明 |
| build_info.h | 源码清单散列与版本，构建工具生成 | 不手动改，不参与清单散列 |

驱动等待 SetRuntimeParameter 的 0x15 确认响应，使用 0x91 数据包和输出掩码计算各字段偏移。标准数据包 24 字节，支持在读取范围内省略可选字段的布局。掩码缺少位置字段、有效位未置位时输出 `xyz:null`。有效的 [0,0,0] 仍然有效。原生手势事件无需同一帧定位有效。若芯片没有给出有效定位，软件不会凭空补坐标。

## 判定和动作

| 输入 | gesture_id | action_code | 电脑动作 |
|---|---|---:|---|
| raw 2 / 3 | flick_lr / flick_rl | 1 / 2 | 右 / 左方向键 |
| raw 4 / 5 | flick_du / flick_ud | 3 / 4 | Home / End |
| raw 6 / 7 | circle_cw / circle_ccw | 5 / 6 | 滚轮负 / 正 3 步 |
| Tap 位上升沿，等待结束 | tap | 7 | 左键单击 |
| 原生 Double Tap 或同电极两次 Tap | double_tap | 8 | 左键双击 |
| 有效定位持续进入 | approach | 9 | 准备跟随，不发键鼠指令 |
| 三轴稳定驻留 | hover | 10 | 开始指针跟随，pointer=false 时只记录 |
| 多电极重叠与水平轨迹，需另开启 | multi_lr / multi_rl | 11 / 12 | Page Down / Page Up |

- **触摸、单击和双击。** TouchInfo 的低 5 位仅表示接触，5–9 位为 Tap，10–14 位为 Double Tap。每组按下、左、上、右、中心排列。只处理上升沿。芯片双击优先。首次 Tap 暂存原帧，同电极再次轻击需间隔至少 65 ms 且小于 380 ms。到期未合并才发送单击。超时和二次按下由循环计时，采样照常继续。持续接触不会自动点击。单击按事件到达主机的时间计入试验，结束窗口前请留足等待时间。
- **接近、悬停和跟随。** 软件根据定位连续性判断进入，芯片接近检测由 Tune::approach 单独控制，默认开启。悬停要求相对锚点的 X、Y、Z 各自偏移都在容差内。触摸或识别活动中先不累积悬停。进入跟随后，移动量按 X 正向、Y 反向映射到鼠标，最短更新间隔 16 ms。跟随时暂时拦截原生划动和画圈。无效样本后首次定位重建基准，离场超时解除跟随。
- **误触控制。** DSP 停止或削顶时丢弃候选，取消待发单击。相同的非零芯片码持续出现只处理一次，回零或改变后重新判断。清晰轨迹与原生方向矛盾、触摸抢占或跟随已激活时报告 conflict。两次允许的离散动作之间至少间隔 320 ms。原始码 1 记为拒识，未知码不绑定动作。
- **实验性的多电极划动。** 至少两个触摸位重叠且水平位移达标。若板上触摸时定位消失，或从未出现重叠位，保持关闭。单个手掌也能覆盖多个电极，无法可靠计数手指或得到多根手指的独立轨迹。需要确定指头数量时还需能输出多点坐标的硬件。参见 [Microchip GestIC 接口手册第 44–46 页](https://ww1.microchip.com/downloads/en/DeviceDoc/40001718E.pdf#page=44)。
- **实验性的轨迹补判。** 默认 requirePath 为 true，原生划动也须通过下述几何检查，且方向一致。画圈需要连续定位和足够运动。证据不足时保留原事件并拦截动作。只有启用 fallback、运动过程中未出现原生结果或触摸、随后持续收到无效位置帧时才尝试补判。完全断流时不产生补判动作。至少 5 点，持续 110–580 ms，主轴位移至少 13000，主次轴比至少 3，主轴位移至少占累计曼哈顿路径的 76%。同一几何检查也用于多电极与方向冲突保护。圆弧或撤手可能造成误判，开启前先用纯观测模式做对照。

## Tuning.h 参数

时间单位为毫秒，坐标单位为未标定原始计数。阈值属于 Arduino 侧逻辑，无法直接修改芯片内部模型。增加识别量可能同时增加误触，以下数值是实验起点。

| 参数 | 默认 | 增大或开启的影响 |
|---|---:|---|
| cooldownMs | 320 | 连发更少，但快速连续翻页可能被拦截 |
| doubleMs / tapDebounceMs | 380 / 65 | 前者放宽第二击时间，后者过滤过快连击 |
| clickSpacingMs | 95 | 增加发给电脑的两次左键时间差 |
| arriveMs / leaveMs | 100 / 350 | 进入或退出更慢，减少短暂掠过和离场抖动 |
| maxGapMs | 150 | 允许更稀疏的采样保持连续，过大时易跨断流 |
| holdMs / holdRadius | 950 / 2100 | 延长稳定要求或放宽三轴容差 |
| pointer | true | 悬停后开启跟随，演示翻页可关 |
| deadZone / countsPerPixel | 135 / 72 | 增大前者忽略小变化，增大后者减慢指针 |
| maxStep / wheelStep | 20 / 3 | 允许更大单次位移或滚动量 |
| mode | 0 | 0 全部预览或动作，1 仅水平翻页，2 鼠标。是否实际发送由 HID 宏决定 |
| requirePath | true | 要求划动与轨迹一致，画圈需运动证据 |
| probeMs / recoveryMs | 250 / 450 | 空闲探测间隔、削顶或 DSP 异常后保护时间 |
| rejectClipping / directionGuard | 随 HID / true | 削顶拦截、明确反向或异轴轨迹冲突拦截 |
| swipeTravel / swipeMs | 13000 / 580 | 提高最小位移或放宽运动时间，影响几何检查 |
| multi / multiMs | false / 50 | 启用多电极识别、要求更长重叠时间 |
| fallback / fallbackWaitMs | false / 230 | 启用离场轨迹补判、延长原生事件等待 |

## 怎样读输出

每行形如 `@MGC1 四位十六进制CRC JSON正文`。hello 和 heartbeat 标明版本与控制模式，init 记录各步，stats 提供读取计数。sample 约 20 Hz，定位或进行位变化时加发，event 独立上报。以下是示意字段节选，不能作为完整串口帧回放。

```json
{"type":"event","t_ms":1420,"decided_ms":1800,"gesture_code":0,"touch_raw":512,"gesture_id":"tap","position_valid":true,"xyz":[30120,28700,14500],"policy":{"decision":"recognized","reason":"tap_confirmed","action_code":7,"action_id":"left_click","mirror_only":true}}
```

芯片手势码为 0 也可出现触摸类事件。512 是中心电极的 Tap 位，1420 ms 是采集时刻，1800 ms 是固件确认时刻。电脑收到该事件还有传输和调度耗时。mirror_only 为 true 时没有实际键鼠输出。为 false 时仍须核实目标应用的窗口焦点和实际响应。

sample 的 pointer_active、tap_pending 分别表示跟随和等待第二击，mouse_delta 为该帧可选的指针增量。网页曲线的紫色候选由电脑另行计算，不会发送键鼠。排查时可搜索 policy.reason 中的 clipping、dsp_off、touch_priority、pointer_active、opposite_path、action_spacing、chip、path_fallback 和 electrode_overlap。

## 验证与验收

开发机已编译纯观测、键鼠两种配置，未烧录实物。主机测试见完整项目 `tools/firmware_host_check/engine_test.cpp` 和 `backend/tests/test_gestures.py`。建议每位操作者每种动作至少 10 次并包含空闲对照。逐轮记录正确、无事件、拒识、重复、错识、空闲误触和目视键鼠结果。固定朝向、手距和覆盖材料，每轮只改一个参数，用新的动作组复测。真实检出率、分类正确率与目标软件响应须分别报告。
