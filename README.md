# Gesture Scope · 手势信号观测台

面向 **MGC3130 + Arduino Nano ESP32 + Windows** 的本地手势遥测观测台。它把“传感器原始事件、位置有效性、固件策略镜像、真实键鼠结果”分开显示，帮助实验员判断数据在哪一层消失。

在线零依赖工作台：<https://sogtingz.github.io/GestureScope/>

## 零依赖多芯片工作台

项目根目录新增了 `GestureScope-Workbench.html`，同时提供同内容的 `index.html`。这是一份内嵌 CSS 和 JavaScript 的单文件网页，可以直接双击打开，不需要 Node.js、npm、Python、FastAPI 或 CDN。

零依赖页面在保留实时观测、事件流、记录和导出思路的基础上，增加了芯片与开发板适配矩阵。内置 MGC3130、MGC3140、PAJ7620U2、APDS-9960、MPU6050 和通用 JSON 配置，开发板模板包含 Arduino Nano ESP32、ESP32 DevKitC、Raspberry Pi Pico、STM32 Nucleo 和 Adafruit nRF52840。

可用功能包括内置模拟器、Web Serial 串口（浏览器支持时）、JSON/JSONL/CSV 文件回放、自定义配置 JSON、实时 XYZ/XY/原始通道曲线、事件流、链路检查以及 JSON/CSV 导出。页面数据只存于当前浏览器会话，原有 React + FastAPI 版本仍保留在 `frontend/`，两者可以并行使用。

[组员获取、更新和提交改动](docs/TEAM_SYNC.md) · [在 GitHub Codespaces 中打开](https://codespaces.new/SogtingZ/GestureScope) · [0.3.8 组员上手与排错](docs/START_031.md) · [旧版图文手册](frontend/public/guide.pdf) · [固件说明](firmware/GestureScopeTelemetry/README.md)

![实时观测模拟](docs/guide/live.png)

## 在线修改与运行

点击上面的 Codespaces 链接创建开发空间。首次等待依赖安装，打开「端口 / Ports」中 8765 的浏览器链接，保持端口为 **Private**。点击「启动模拟」。服务允许编辑工作区文件，请勿公开转发。使用后停止空间以节省账户额度。远端环境无法访问你电脑的 COM 口，实物实验和烧录请在本机运行。

编辑后在终端运行 `npm run build --prefix frontend` 更新网页，刷新浏览器。Python 修改需重启服务。未自动启动时执行 `bash tools/start_cloud.sh`，日志见 `.data/cloud.log`。使用源代码管理面板提交并同步到 GitHub，云端临时修改不会自动形成提交。

## 0.3.8 使用入口

**首次上板请看[新版烧录、代码助手与排错步骤](docs/START_031.md)**。以下 PDF 和截图保留 0.3.0 的基础操作，预设和识别策略以新版为准。

先打开 [八页组员使用指南](frontend/public/guide.pdf)，或查看 [离线图文版](docs/guide/index.html)。Arduino 代码结构、键鼠开关、板卡设置和参数详见 [固件说明](firmware/GestureScopeTelemetry/README.md)。

另见 [Windows 升级与故障定位](docs/WINDOWS_UPDATE.md) 和 [助手操作指南](docs/AGENT_GUIDE.md)。新版网页与观测固件配套，支持串口超时、心跳补报、识别片段、XYZ 采样点、软件候选、监测浮窗、草图编辑和离线报告。原有 MGC1 记录可回放。

## 已实现的功能

- **实时观测**支持可旋转三维轨迹、XY 原始计数轨迹、XYZ 时间曲线、Z 原始计数、原始手势码、15 位触摸位图、系统状态、原始 24 字节帧、事件流。
- **位置语义**：`position_valid=false` 时 XYZ 为 `null`，轨迹断线且不画原点；有效位置恰好为零仍按有效零显示。库 `getPositionX/Y/Z()` 的零填充单独标注。
- **连接状态**：分别显示 Windows 串口、MGC1 遥测、固件初始化/运行状态和位置有效性；端口占用、旧文本、CRC 错误、无遥测不会被合并成一个“已连接”。
- **记录与导出**：每个实时会话追加保存为 gzip JSONL，元数据、标注和修订保存在 SQLite；导出带来源标记的 JSONL.gz 和可直接用 Excel 打开的摘要 CSV。
- **标注试验**：实验员先填写期望动作与实验条件，再启停时间窗；自动区分正确、错识、拒识、无事件、重复和空闲误触发。修改期望、结果或作废都保留旧修订。
- **离线回放**：自动载入历史会话，支持播放/暂停、0.5–4×、拖动、逐事件跳转，并沿用实时观测的解码语义。
- **确定性诊断**：基于证据检查串口/协议、初始化、位置从无到有的状态、静止、间歇、garbage、触摸、冷却/同值拦截、序号缺口、发送丢弃、低速链路、clipping 与 DSP 状态。
- **可选智能体**：OpenAI 兼容接口，可用本机兼容模型或云端密钥；只提供只读分析工具，没有 Shell、写串口、烧录或 HID 权限。未配置模型时其他功能完整可用。
- **源码、构建和设备三份记录**：区分链接磁盘快照、`build_info.h` 中的构建、板卡自报构建；本工具调用 Arduino CLI 时可显示真实编译上传阶段，但只有新 `boot_id` + 相同构建的握手才显示“已验证运行”。
- **八个可复现模拟场景**：正常、有帧但位置无效且库坐标全零、只出现 garbage、I²C 失败、冷却/同值拦截、中途重启、损坏帧与旧文本、低速链路。模拟标记贯穿界面、记录和导出。

## 运行

### Windows 便携包

负责构建的队友在 Windows x64、已安装 Node.js 和 Python 3.10+ 的电脑上运行：

```powershell
powershell -ExecutionPolicy Bypass -File tools\build_windows.ps1
```

脚本会构建前端、用 PyInstaller 生成 `dist\GestureScope\GestureScope.exe`，并压成 `dist\GestureScope-windows-x64.zip`。队友解压后双击 `GestureScope.exe` 即可，默认只监听 `127.0.0.1:8765` 并打开浏览器；保留的黑色终端窗口用于显示本地地址和启动错误，关闭它即可停止后台服务。

本工作区是在 macOS 上开发的；同一份 PyInstaller 定义已在 macOS 实际打包并完成回环冒烟，Windows 可执行包脚本尚未在 Windows 上实际运行。请按 [Windows 验收清单](docs/WINDOWS_HARDWARE_ACCEPTANCE.md) 完成冒烟测试。

### Windows 源码方式

在项目根目录依次运行：

```bat
windows\install_windows.bat
windows\start_gesture_scope.bat
```

需要 Python 3.10 或更新版本。依赖只有 FastAPI、Uvicorn、pyserial、httpx、websockets 等，不需要数据库服务器或管理员权限。数据默认保存在 `%LOCALAPPDATA%\GestureScope`。

### 当前 macOS/Linux 开发方式

```bash
uv venv .venv
uv pip install -e ".[dev]"
npm ci --prefix frontend
npm run build --prefix frontend
.venv/bin/python -m gesture_scope
```

不想自动打开浏览器时加 `--no-browser`；指定端口用 `--port 8765`；指定数据目录用 `--data-dir /path` 或环境变量 `GESTURE_SCOPE_DATA`。开发前端时，后台运行在 8765，另开终端执行 `npm run dev --prefix frontend`，访问 Vite 输出的 5173 地址。

## 第一次使用

1. 在“实时观测”选择模拟场景“有帧但位置无效（全零）”，点击“启动模拟”。界面应显示持续收到合法帧、`POSITION INVALID`、XY 图空且不出现原点；“当前原始帧”单独列出库返回的 `[0,0,0]` 是零填充。
2. 切换到“正常轨迹与手势”重新启动，观察有效轨迹、XYZ 曲线、原始事件和镜像策略。
3. 在“实时观测”重新启动正常模拟后，切到“实验记录”立即开始一次“左→右划动”窗口，约 2.7 秒后结束，应得到“正确识别”。可改为其他期望动作、修订或作废。
4. 在“离线回放”选择会话，测试播放、拖动、事件跳转和导出。
5. 在“诊断与助手”查看规则证据。需要模型时，先点右上角设置按钮，填写兼容服务地址和模型；每次发送仍需单独勾选同意。

## 连接真实硬件

完整步骤见 [Windows 硬件验收清单](docs/WINDOWS_HARDWARE_ACCEPTANCE.md)。最少步骤是：

1. 关闭 Arduino IDE 的 Serial Monitor 以及其他占用 COM 口的程序。一个 COM 口不能同时由两个读取端持有。
2. 用 Arduino IDE 打开 `firmware/GestureScopeTelemetry/GestureScopeTelemetry.ino`，板卡选择实际使用的 Arduino Nano ESP32 与已确认板选项。该草图**默认不链接 USB 键鼠 HID**。
3. 在独立 Arduino IDE 模式下，先运行 `python tools/prepare_build_info.py`，再编译上传。之后在本工具“设备与固件”页链接同一草图目录并刷新。设备握手后，三张记录卡才会给出可比较的构建。
4. 回到“实时观测”，点刷新端口，选择实际 COM 口并连接。确认设备为真实串口且 `is_simulated=false`。
5. 先手离开感应区观察稳定状态，再缓慢移动并做手势；不要用初始化日志的 PASS 代替 `position_valid` 与坐标变化。

也可以由本工具上传：在“设备与固件”填写 `arduino-cli` 路径、实际 FQBN、板选项和 COM 口，点击“编译并上传”。FQBN 与板选项必须与队友电脑上已安装的核心核对，程序不猜测或自动下载工具链。上传成功后状态先停在“CLI 报告成功 · 等待运行证据”；只有串口收到带相同构建的新 `boot_id` 握手才变为“新固件已验证运行”。

## 三套历史编号对照

| 原始 `raw_gesture` | 库枚举含义 | `StepByStep` 固件码 | `AllInOne` 动作码 |
|---:|---|---:|---:|
| 0 | 无手势 | 0 | 0 |
| 1 | garbage 拒识 | 无 | 无 |
| 2 | 左→右划动 | 1 | 1 下一页 |
| 3 | 右→左划动 | 2 | 2 上一页 |
| 4 | 下→上划动 | 3 | 3 第一页 Home |
| 5 | 上→下划动 | 4 | 4 最后一页 End |
| 6 | 顺时针画圈（AirWheel 关闭） | 5 | 5 向下滚动 −3 |
| 7 | 逆时针画圈（AirWheel 关闭） | 6 | 6 向上滚动 +3 |
| — | 触摸／Tap／Double Tap 位图 | 7 任意触摸 | 7 左键单击 |

同一数字 5 在三列中含义不同，所以界面、记录、导出和模型提示都使用 `raw_gesture=5 (flick_ud)`、`firmware_code=5 (circle_cw)`、`action=scroll_down` 这样的命名空间。

0.3.0 使用 scope/3 映射。普通接触仅记录，单击确认后动作码 7，双击 8，接近和悬停状态码 9、10，实验性多电极左右划动 11、12。默认只预览，冷却 320 ms。使用 Tuning.h 启用 HID 后，键鼠动作请求与软件的实际响应仍需分别确认。传感器没有多根手指的独立位置，不能把电极数量解释为手指数量。

## 数据与隐私

- 原始数据默认保存在本机 SQLite 与 `recordings/<session>/frames.jsonl.gz`；导出由用户主动点击。
- 状态变化请求使用随机本地令牌，后台只绑定 `127.0.0.1`，拒绝非本机 Host 和跨 Origin WebSocket。
- 可选模型只收到当前问题、该会话近期对话、计数、规则、事件和采样片段、配置能力和模拟标记；不会主动附带实验备注、源码和本机路径。密钥仅用于模型服务认证。发送前 UI 与服务端都要求明确同意。
- API 密钥只从环境变量 `GESTURE_SCOPE_AI_API_KEY` 或当前请求内存读取，不写入 SQLite、聊天、导出或日志。
- 对话存于本机 SQLite，可按会话清除。模型只有只读分析工具。

## 固件与协议

观测固件位于 [firmware/GestureScopeTelemetry](firmware/GestureScopeTelemetry)，使用固定源码的 DFRobot 派生驱动 `TelemetryMGC3130`，保留 MIT 许可证，不修改原库或原草图。协议是 `@MGC1 <CRC16> <NDJSON>\n`，详见 [协议文档](docs/PROTOCOL.md)。

固件提供原始读取结果、原始 24 字节帧、输出掩码、SystemInfo 位、手势/触摸字样、库解析结果和统计。初始化失败后带退避继续心跳，不会无限静默循环。Arduino Nano ESP32 纯观测与键鼠两种配置均已编译通过。Windows 实物烧录和识别率仍待现场验证，详见 [验证记录](docs/VALIDATION.md)。

## 自测

```bash
.venv/bin/python -m pytest backend/tests
npm run typecheck --prefix frontend
npm run build --prefix frontend
g++ -std=c++17 -Wall -Wextra -Wno-unused-parameter -fsyntax-only \
  -Itools/firmware_host_check -Ifirmware/GestureScopeTelemetry \
  tools/firmware_host_check/check_translation_unit.cpp \
  firmware/GestureScopeTelemetry/GestureScopeRuntime.cpp \
  firmware/GestureScopeTelemetry/TelemetryMGC3130.cpp
```

端到端浏览器脚本需要本机 Chrome、运行中的后台和 `playwright-core`：

```bash
node frontend/scripts/e2e-smoke.mjs http://127.0.0.1:8765 docs/screenshots
```

当前测试结果与限制见 [docs/VALIDATION.md](docs/VALIDATION.md)。端到端脚本可在本地生成七张实际界面截图；分享压缩包不包含这些截图、本机采集数据或依赖目录。

## 目录

```text
gesture-scope/
├── backend/gesture_scope/   FastAPI、协议、记录、诊断、AI、固件构建
├── backend/tests/           单元、API、模拟 AI 服务、伪终端串口测试
├── frontend/                React + TypeScript + Vite，本地生产静态资源
├── firmware/GestureScopeTelemetry/
├── tools/                   构建标识、Windows 打包、固件主机语法检查
├── windows/                 Windows 源码启动脚本
├── docs/                    协议、隐私、验证、硬件验收、截图
└── GestureScope.spec        PyInstaller 打包定义
```

