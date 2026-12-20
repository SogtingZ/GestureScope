/*
 * Gesture Scope 0.3 · Arduino Nano ESP32 + MGC3130 · USB CDC / TinyUSB
 * A4 SDA, A5 SCL, D2 EIO0, D4 MCLR. 115200, MGC1 with CRC.
 * 参数与键鼠总开关见 Tuning.h，默认纯观测。
 * 驱动 TelemetryMGC3130.cpp → 判定 GestureEngine.h → 输出 Control.h
 * 主循环与遥测在 GestureScopeRuntime.cpp，所有文件放在同一草图目录。
 */
#include "GestureScopeRuntime.h"

void setup() { gestureScopeSetup(); }
void loop() { gestureScopeLoop(); }
