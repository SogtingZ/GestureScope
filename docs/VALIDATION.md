# 验证记录与未验证范围

## 0.3.0

- macOS 上用 Arduino CLI 与官方 arduino:esp32@2.0.18-arduino.5 核心，按 arduino:esp32:nano_nora 默认选项实际编译。纯观测版本占用程序空间 321761 B，静态内存 31496 B。临时副本切换 GESTURE_SCOPE_HID 为 1 后重新生成构建头，键鼠版本占用 330549 B 和 31736 B。两次均未上传。
- 48 项 pytest 用例通过，包含运行 C++ 状态机的默认与实验参数、模拟总线、伪串口、协议和统计。Chrome 回归涵盖模拟、标注、回放、诊断、浮窗、报告、链接草图、编辑冲突。三种宽度下实时页无横向溢出。模拟十种事件的 24 秒场景不用于估算性能。
- 没有在本次测试中连接传感器、Windows PPT 或真实模型。实测手距、覆盖材料、接触位组合、键鼠动作和成功率请填写 [验收清单](WINDOWS_HARDWARE_ACCEPTANCE.md)。

## 历史版本 0.2.0 · 2026-12-18

macOS 上 45 项 pytest 通过，含模拟 I²C 总线执行 C++ 固件并用 Python 解析实际输出、伪终端、动态帧、同帧 XYZ 与手势、断流重启、候选、备份冲突、报告和模型降级。另连续 6 次运行伪串口测试通过。TypeScript 与 Vite 构建通过。Chrome 七步回归及文档画中画、下载、IDE 文件同步和冲突测试通过。

本次没有接入 Windows、真实传感器或真实模型。Nano ESP32 临时工具链下载速度过慢，已停止，未完成目标编译。键鼠输出分支、全屏放映置顶和识别效果需在目标电脑按 [新版说明](WINDOWS_UPDATE.md) 实测。以下记录仅适用于上一版。

## 0.1.0 历史验证

本文件区分已经自动执行的结果和必须在目标环境补做的验收。记录日期：2026-12-17，开发环境：macOS x86_64、Python 3.12 虚拟环境、Node.js 24、Google Chrome。没有 Windows 电脑、Nano ESP32、MGC3130 或真实 COM 口。

## 已执行的验证

| 范围 | 结果 | 证据 |
|---|---|---|
| Python 单元与集成测试 | **38 passed** | `.venv/bin/python -m pytest backend/tests` |
| CRC 标准向量 | 通过 | `crc16_ccitt_false(b"123456789") == 0x29B1` |
| 串口分块、粘包、CRC、JSON、UTF-8、超长缓冲 | 通过 | `test_protocol.py` |
| 位置无效与有效零语义 | 通过 | `test_protocol.py`、`test_diagnostics.py`、API 模拟器测试 |
| 原始码/固件码/策略动作命名空间 | 通过 | `test_protocol.py`、`test_analytics.py` |
| 试验正确、错识、拒识、无事件、重复、空闲误触 | 通过 | `test_analytics.py` |
| 规则诊断、证据与无依据断言边界 | 通过 | `test_diagnostics.py` |
| 模拟场景、API 令牌、Host 限制、WebSocket 拒绝错误令牌 | 通过 | `test_api.py` |
| 会话落盘、修改修订、压缩导出与离线重读 | 通过 | `test_api.py` |
| 经 pyserial 读取 POSIX 伪终端并走真实后台解码管线 | 通过 | `test_serial_pty.py`；分块写入、握手、初始化、4 个有效样本 |
| Arduino CLI 状态机 | 通过，使用假 CLI | `test_build.py`：编译、上传、退出码失败、新 boot 验证 |
| 可选智能体工具调用、限流/错误/畸形响应、同意和密钥不落盘 | 通过，使用 `httpx.MockTransport` | `test_ai.py` |
| React/TypeScript 生产构建 | 通过 | `npm run build`，静态资源写入 `backend/gesture_scope/static/` |
| 真实 Chrome 浏览器端到端冒烟 | **通过，本地生成 7 张截图，无 console/page error** | `frontend/scripts/e2e-smoke.mjs`；截图含运行时路径/端口，不纳入分享包 |
| 固件 C++17 主机语法/类型检查 | **通过，无警告** | `g++ -std=c++17 -Wall -Wextra -fsyntax-only`，使用 `tools/firmware_host_check/` 最小声明桩 |
| PyInstaller 打包定义与资源收集 | **macOS 冻结包实际构建并冒烟通过** | macOS x64、PyInstaller 6.11.1；冻结程序启动后首页 200、bootstrap 正常、模拟源可启动、默认固件快照可读取且生成头匹配 |

端到端 Chrome 流程实际覆盖：空页面 → 无效位置全零场景 → 正常模拟轨迹与事件 → 新建并结束一次左→右手势试验得到“正确识别” → 回放并显示轨迹/三轴/来源 → 无效位置规则诊断 → 固件三份记录页面。截图由真实浏览器生成，不是手绘或静态占位图；由于其中固件页含开发机绝对路径、实时页含本机端口名，分享包有意不带截图，收到源码后可自行运行脚本复验。

## 没有完成或没有真实运行的事项

### 目标 Arduino 固件编译与烧录

已下载 Arduino CLI 1.6.0 到临时目录并检查命令帮助，但未完成 `arduino:esp32` 大体积板卡核心下载，因此**没有执行 Arduino Nano ESP32 目标编译**。主机 `g++` 检查使用最小 `Arduino.h`/`Wire.h` 声明，只证明草图与驱动的 C++ 语法和主要类型关系成立；它不验证 Arduino 预处理、真实 `String` 重载、ESP32 头文件、链接、Flash/RAM 或运行行为。

Windows 队友必须用 Arduino IDE 或安装好核心的 Arduino CLI 编译上传，并把完整版本/日志写入验收表。不能用本文件的通过项代替固件编译成功。

### Windows 打包可执行文件

本机不是 Windows，没有运行 `tools/build_windows.ps1` 生成 Windows `.exe`。同一份 `GestureScope.spec` 已在 macOS 上实际打包并完成回环冒烟，借此修正了冻结程序动态导入 ASGI 模块的问题；但 Windows 可执行文件生成、Windows 隐藏导入、默认浏览器启动、Windows Defender/防火墙提示和便携压缩目录仍必须由队友在 Windows 上验证。不要对外声称已有经过验证的 Windows 二进制。

### 真实硬件与真实 COM

POSIX 伪终端验证了 pyserial 代码路径，但不等于 Windows 的 USB CDC 驱动、Nano ESP32 枚举、引脚编号模式、供电、I²C 电气通信或 MGC3130 固件/配置。真实 Windows COM 的独占占用提示、拔插、复位、所有原始位、各手势和实际 HID 必须按 [WINDOWS_HARDWARE_ACCEPTANCE.md](WINDOWS_HARDWARE_ACCEPTANCE.md) 完成。

尤其未验证：

- 现有自研板配合新仪表驱动是否能收到匹配的 24 字节帧，以及 `position_valid` 是否可能为真；
- SystemInfo 位与固定 DFRobot 派生驱动在目标硬件上的实际对应；
- 真实事件的 `getTouchInfo()` 过滤行为与镜像策略是否完全复现；
- 20 Hz 周期加即时事件在 115200 下是否丢帧、库内 5 ms 读取等待的真实节拍；
- Arduino CLI 在目标机器上的 FQBN/板选项、构建产物上传和复位后的新 boot 握手；
- 原全功能 HID 草图与新观测草图的切换、按键释放和目标软件焦点。

### 真实模型服务

智能体 HTTP 调用链用模拟 OpenAI 兼容响应测试，未使用真实云端密钥或真实本机 LLM 服务。不同提供方对工具调用、`temperature`、消息字段的兼容性可能不同；UI 会在提供方返回错误时显示错误并保留离线规则。需要实际模型时，用用户自己的兼容服务做一次工具调用验收。

## 交付后的最低补测顺序

1. 在 Windows 完成源码启动或 PyInstaller 打包冒烟（不接板卡）。
2. 用目标 Arduino 核心编译观测草图，保存完整输出。
3. 烧录后先确认 Windows 不产生任何由固件发起的键鼠动作，再连接工具。
4. 依次验证握手、初始化、数据帧、位置有效/无效、六类手势、Tap/Double Tap/Touch、记录回放导出。
5. 最后才回到单独烧录的原全功能草图，人工对照真实 HID 与策略镜像。

任何一步失败时保留原始日志、JSONL.gz、截图和配置；不要先修改阈值以“让图好看”，否则会破坏对照证据。

