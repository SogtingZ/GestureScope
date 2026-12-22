#pragma once
#include <stdint.h>

// 0 只观测，1 允许真正的 USB 键鼠输出。修改后须重新生成构建头并烧录。
#ifndef GESTURE_SCOPE_HID
#define GESTURE_SCOPE_HID 0
#endif
namespace Tune {
// 0 全部，1 仅水平翻页，2 鼠标。模式不能绕开 HID 总开关。
constexpr int mode = 0;
constexpr bool positionOnly = false; // 仅作定位对照，关闭芯片手势和触摸
constexpr bool approach = true;
constexpr bool electrodeTelemetry = true; // Five SD channels in the 0x91 payload.
constexpr bool cicTelemetry = true; // Optional raw baseline during AFE tuning.
constexpr bool afeAutoTune = false; // Empty-field calibration preset only; RAM settings revert on reset.
constexpr uint32_t i2cClock = 400000; // GestIC supports 400 kHz; use 100000 on long/noisy wiring.
constexpr int afeMatch[5] = {-1,-1,-1,-1,-1}; // S,W,N,E,C; -1 keeps module settings, 0..255 RAM-only.
constexpr bool pptVertical = true; // Down = next slide, up = previous.
constexpr bool pptChipFallback = false; // Clean chip result may page when position drops out.
constexpr uint32_t pptCooldownMs = 1000;
constexpr uint32_t pptRearmMs = 350;
constexpr bool pptSwapAxes = false; // Change only after two labeled axis tests.
constexpr bool pptInvertX = false;
constexpr bool pptInvertY = false;
constexpr int pptTravel = 10000; // Smaller than generic motion threshold.
constexpr float positionAlpha = 0.55f; // EMA used only for display of consecutive valid XYZ.
constexpr bool touchEnabled = true; // 沿用组员实测设置
constexpr float electrodeMin = 8.0f; // SD amplitude per opposing electrode, tune with measured baselines.
constexpr float electrodeCross = 0.25f; // Require a change from one side to its opposite.
constexpr bool electrodeFallback = true;
constexpr bool recoverSwipe = true; // 仅观测，芯片拒识时保留独立轨迹候选
static_assert(!positionOnly || !GESTURE_SCOPE_HID, "Position test cannot use HID");
constexpr bool requirePath = true;   // 划动需要方向匹配的轨迹，画圈至少需要连续定位
constexpr uint32_t probeMs = 100;    // 空闲时请求状态快照，0 关闭
constexpr uint32_t recoveryMs = 450; // 削顶或 DSP 停止后的静默期
static_assert(mode>=0 && mode<=2 && (!probeMs || probeMs>=100), "Check mode / probe period");
constexpr uint32_t cooldownMs = 320;       // 翻页、画圈等动作之间的最短间隔
constexpr uint32_t doubleMs = 380;         // 等待第二次 Tap，同电极优先
constexpr uint32_t tapDebounceMs = 65;     // 短于此值的抖动不算第二击
constexpr uint32_t clickSpacingMs = 95;    // USB 双击的两次按键间隔
constexpr uint32_t arriveMs = 100;         // 连续有效位置多久算进入感应区
constexpr uint32_t leaveMs = 350;          // 无有效定位，退出鼠标跟随
constexpr uint32_t maxGapMs = 150;         // 超过后禁止跨断流累积位移
constexpr uint32_t holdMs = 950;           // 稳定悬停进入指针模式
constexpr int holdRadius = 2100;           // 悬停容差，XYZ 未标定计数
constexpr int deadZone = 135;              // 鼠标抖动死区
constexpr int countsPerPixel = 72;         // 增大时鼠标变慢
constexpr int maxStep = 20;                // 单次鼠标最大位移
constexpr int wheelStep = 3;               // 每次画圈的滚轮步数
constexpr bool pointer = true;             // 只测 PPT 可设 false，悬停只记录
constexpr bool rejectClipping = GESTURE_SCOPE_HID != 0;      // 信号削顶时禁止键鼠输出
constexpr bool directionGuard = true;      // 仅当轨迹强烈矛盾时拦截原生划动
constexpr int swipeTravel = 13000;         // 轨迹辅助判断的最小主轴位移
constexpr uint32_t swipeMs = 580;          // 最大划动用时
constexpr bool multi = false;              // 实验：多电极水平划动，不能计数手指
constexpr uint32_t multiMs = 50;           // 同时触发多个电极的最短时间
constexpr bool fallback = false;           // 实验：未收到芯片结果且已离场才尝试轨迹补判
constexpr uint32_t fallbackWaitMs = 230;   // 等待芯片迟到的结果
static_assert(!fallback || (fallbackWaitMs > maxGapMs && fallbackWaitMs < leaveMs), "Check fallback window");
static_assert(doubleMs > tapDebounceMs && holdMs > arriveMs && maxGapMs < leaveMs, "Check timing");
static_assert(deadZone >= 0 && countsPerPixel > 0 && maxStep > 0 && maxStep < 128, "Check pointer");
static_assert(wheelStep>0 && wheelStep<128 && cooldownMs > clickSpacingMs && cooldownMs>60, "Check HID timing");
}
