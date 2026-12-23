/*
 * Gesture Scope telemetry and gesture firmware for Arduino Nano ESP32.
 *
 * USB HID is disabled by default. See Tuning.h for optional outputs.
 * It reads MGC3130 frames, reports raw validity/gesture/touch data over Serial,
 * and monitors the same decision logic in preview and HID modes.
 *
 * Wiring, as in this project:
 *   A4 SDA, A5 SCL, D2 EIO0/D, D4 MCLR, 3.3V, GND; sensor I2C address 0x42.
 * Serial: 115200 8N1, protocol mgc.telemetry/1.
 */
#include <Arduino.h>
#include <Wire.h>

#if defined(ESP32)
#include <esp_system.h>
#endif

#include "GestureScopeRuntime.h"
#include "build_info.h"
#include "Control.h"
#include "GestureEngine.h"
#include "TelemetryMGC3130.h"

#ifndef GESTURE_SCOPE_FIRMWARE_VERSION
#define GESTURE_SCOPE_FIRMWARE_VERSION "0.3.8"
#endif
#ifndef GESTURE_SCOPE_BUILD_ID
#define GESTURE_SCOPE_BUILD_ID "0000000000000000"
#endif

#ifndef EIO0_PIN
#define EIO0_PIN D2
#endif
#ifndef MCLR_PIN
#define MCLR_PIN D4
#endif

static const uint8_t SAMPLE_RATE_HZ = 20;
static const uint32_t SAMPLE_PERIOD_MS = 1000UL / SAMPLE_RATE_HZ;
static GestureEngine engine;
static String pendingFrame, lastInitMessage;
static uint32_t lastProbe=0;
static int lastInitCode=0;
static uint32_t pendingAt = 0;
static const uint8_t MAX_INIT_ATTEMPTS = 3;

TelemetryMGC3130 sensor(EIO0_PIN, MCLR_PIN);

String bootId;
bool sensorReady = false;
const char *lastInitStep = "boot";
const char *lastInitStatus = "start";
String initOk;
bool lastProgress = false;
bool lastValid = false;
bool lastClipped = false, lastRunning = true;
uint32_t clippedFrames = 0, validFrames = 0;
const char *firmwarePhase = "booting";

uint64_t totalMicros = 0;
uint32_t previousMicros = 0;
uint32_t sampleSeq = 0;
uint32_t eventSeq = 0;
uint32_t loopSamples = 0;
uint32_t lastSampleMs = 0;
uint32_t lastHeartbeatMs = 0;
uint32_t lastStatsMs = 0;
uint32_t loopDurationsUs[64];
uint8_t loopDurationCount = 0;
uint8_t loopDurationCursor = 0;

static uint64_t monotonicMicros() {
  uint32_t now = micros();
  totalMicros += (uint32_t)(now - previousMicros);
  previousMicros = now;
  return totalMicros;
}

static String hex32(uint32_t value) {
  char buffer[9];
  snprintf(buffer, sizeof(buffer), "%08lx", (unsigned long)value);
  return String(buffer);
}

static String makeBootId() {
#if defined(ESP32)
  uint64_t value = ((uint64_t)esp_random() << 32) | (uint64_t)esp_random();
#else
  uint64_t value = ((uint64_t)random() << 32) | (uint32_t)random();
#endif
  return hex32((uint32_t)(value >> 32)) + hex32((uint32_t)value);
}

static String jsonEscape(const String &input) {
  String out;
  out.reserve(input.length() + 8);
  for (size_t i = 0; i < input.length(); ++i) {
    char c = input[i];
    if (c == '"' || c == '\\') {
      out += '\\';
      out += c;
    } else if (c == '\n') {
      out += "\\n";
    } else if ((uint8_t)c >= 0x20) {
      out += c;
    }
  }
  return out;
}

static uint16_t crc16Update(uint16_t crc, uint8_t value) {
  crc ^= (uint16_t)value << 8;
  for (uint8_t bit = 0; bit < 8; ++bit) {
    crc = (crc & 0x8000) ? (uint16_t)((crc << 1) ^ 0x1021) : (uint16_t)(crc << 1);
  }
  return crc;
}

static uint16_t crc16Text(const String &body) {
  uint16_t crc = 0xFFFF;
  for (size_t i = 0; i < body.length(); ++i) crc = crc16Update(crc, (uint8_t)body[i]);
  return crc;
}

static void sendBody(const String &body) {
  uint16_t crc = crc16Text(body);
  Serial.print("@MGC1 ");
  if (crc < 0x1000) Serial.print('0');
  if (crc < 0x0100) Serial.print('0');
  if (crc < 0x0010) Serial.print('0');
  Serial.print(crc, HEX);
  Serial.print(' ');
  Serial.print(body);
  Serial.print('\n');
}

static const char *boolText(bool value) { return value ? "true" : "false"; }

static void sendHello() {
  String body;
  body.reserve(620);
  body += "{\"v\":1,\"type\":\"hello\",\"protocol\":\"mgc.telemetry/1\"";
  body += ",\"firmware_version\":\"";
  body += GESTURE_SCOPE_FIRMWARE_VERSION;
  body += "\",\"build_id\":\"";
  body += GESTURE_SCOPE_BUILD_ID;
  body += "\",\"board\":\"arduino_nano_esp32\",\"sketch\":\"GestureScopeTelemetry\"";
  body += ",\"driver\":\"TelemetryMGC3130/1.1\"";
  body += ",\"boot_id\":\"";
  body += bootId;
  body += "\",\"capabilities\":[\"sample\",\"event\",\"policy_mirror\",\"raw_frames\"]";
  body += ",\"config\":{\"profile\":\"";
  body += controlProfile();
  body += "\",\"sample_rate_hz\":20";
  body += ",\"airwheel_enabled\":false,\"gestures_enabled\":";
  body += boolText(!Tune::positionOnly);
  body += ",\"touch_enabled\":";
  body += boolText(!Tune::positionOnly && Tune::touchEnabled);
  body += ",\"approach_enabled\":";
  body += boolText(Tune::approach);
  body += ",\"position_only\":";
  body += boolText(Tune::positionOnly);
  body += ",\"electrode_telemetry\":";
  body += boolText(Tune::electrodeTelemetry);
  body += ",\"ppt_vertical\":";
  body += boolText(Tune::pptVertical);
  body += ",\"cooldown_ms\":";
  body += String((unsigned)Tune::cooldownMs);
  body += ",\"wheel_step\":";
  body += String(Tune::wheelStep);
  body += ",\"hold_ms\":";
  body += String((unsigned)Tune::holdMs);
  body += ",\"double_ms\":";
  body += String((unsigned)Tune::doubleMs);
  body += ",\"multi\":";
  body += boolText(Tune::multi);
  body += ",\"fallback\":";
  body += boolText(Tune::fallback);
  body += ",\"mapping_version\":\"scope/3\"";
  body += ",\"raw_driver\":\"TelemetryMGC3130/DFRobot raw enum v1\"}}";
  sendBody(body);
}

static void sendInit(const char *step, const char *status, uint8_t attempt, int code, const String &message, uint32_t nowMs) {
  String body;
  lastInitStep = step;lastInitMessage=message;lastInitCode=code;
  lastInitStatus = status;
  if (strcmp(status, "ok") == 0) {
    if (initOk.length()) initOk += ',';
    initOk += '"';
    initOk += step;
    initOk += '"';
  }
  nowMs = (uint32_t)(monotonicMicros() / 1000ULL);
  body.reserve(280);
  body += "{\"v\":1,\"type\":\"init\",\"boot_id\":\"";
  body += bootId;
  body += "\",\"t_ms\":";
  body += String((unsigned long)nowMs);
  body += ",\"seq\":";
  body += String((unsigned long)eventSeq++);
  body += ",\"step\":\"";
  body += step;
  body += "\",\"status\":\"";
  body += status;
  body += "\",\"attempt\":";
  body += String(attempt);
  if (code >= 0) {
    body += ",\"return_code\":";
    body += String(code);
  } else {
    body += ",\"return_code\":null";
  }
  body += ",\"message\":\"";
  body += jsonEscape(message);
  body += "\"}";
  sendBody(body);
}

static int afeApplied[5]={-1,-1,-1,-1,-1};
static void appendAfe(String &body){
  body += ",\"afe_applied\":[";
  for(int i=0;i<5;i++){if(i)body+=",";body+=String(afeApplied[i]);}
  body += "]";
}
static void sendHeartbeat(uint32_t nowMs) {
  String body;
  body.reserve(240);
  body += "{\"v\":1,\"type\":\"heartbeat\",\"boot_id\":\"";
  body += bootId;
  body += "\",\"seq\":";
  body += String((unsigned long)sampleSeq);
  body += ",\"t_ms\":";
  body += String((unsigned long)nowMs);
  body += ",\"build_id\":\"";
  body += GESTURE_SCOPE_BUILD_ID;
  body += "\",\"firmware_version\":\"";
  body += GESTURE_SCOPE_FIRMWARE_VERSION;
  body += "\",\"phase\":\"";
  body += firmwarePhase;
  body += "\",\"init_step\":\"";
  body += lastInitStep;
  body += "\",\"init_status\":\"";
  body += lastInitStatus;
  body += "\",\"control\":\"";
  body += controlProfile();
  body += "\",\"init_ok\":[";
  body += initOk;
  body += "],\"init_message\":\"";
  body += jsonEscape(lastInitMessage);
  body += "\",\"init_code\":";
  body += String(lastInitCode);
  body += ",\"mode\":";
  body += String(Tune::mode);
  body += ",\"position_only\":";
  body += boolText(Tune::positionOnly);
  if(controlEnabled() && Tune::mode==1){
    body += ",\"demo\":\"";
    body += demoNames[static_cast<unsigned>(demo)];
    body += "\"";
  }
  appendAfe(body);
  body += "}";
  sendBody(body);
}

static uint32_t loopPercentile95() {
  if (loopDurationCount == 0) return 0;
  uint32_t sorted[64];
  for (uint8_t i = 0; i < loopDurationCount; ++i) sorted[i] = loopDurationsUs[i];
  for (uint8_t i = 1; i < loopDurationCount; ++i) {
    uint32_t key = sorted[i];
    int j = (int)i - 1;
    while (j >= 0 && sorted[j] > key) {
      sorted[j + 1] = sorted[j];
      --j;
    }
    sorted[j + 1] = key;
  }
  uint8_t index = (uint8_t)(((uint16_t)loopDurationCount * 95 + 99) / 100 - 1);
  return sorted[index];
}

static void sendStats(uint32_t nowMs) {
  const TelemetryMGC3130::Counters &c = sensor.counters();
  const TelemetryMGC3130::FrameDiagnostics &d = sensor.diagnostics();
  String body;
  body.reserve(440);
  body += "{\"v\":1,\"type\":\"stats\",\"boot_id\":\"";
  body += bootId;
  body += "\",\"seq\":";
  body += String((unsigned long)sampleSeq);
  body += ",\"t_ms\":";
  body += String((unsigned long)nowMs);
  body += ",\"tx_dropped\":0,\"sample_rate_hz\":20,\"loop_p95_us\":";
  body += String((unsigned long)loopPercentile95());
  body += ",\"polls\":";
  body += String((unsigned long)c.polls);
  body += ",\"transfer_not_ready\":";
  body += String((unsigned long)c.transfer_not_ready);
  body += ",\"i2c_read_failures\":";
  body += String((unsigned long)c.i2c_read_failures);
  body += ",\"short_reads\":";
  body += String((unsigned long)c.short_reads);
  body += ",\"frames_received\":";
  body += String((unsigned long)c.frames_received);
  body += ",\"matched_frames\":";
  body += String((unsigned long)c.matched_frames);
  body += ",\"clipped_frames\":";
  body += String((unsigned long)clippedFrames);
  body += ",\"valid_frames\":";
  body += String((unsigned long)validFrames);
  body += ",\"unmatched_frames\":";
  body += String((unsigned long)c.unmatched_frames);
  body += ",\"config_writes\":";
  body += String((unsigned long)c.config_writes);
  body += ",\"config_errors\":";
  body += String((unsigned long)c.config_errors);
  body += ",\"last_read_count\":";
  body += String((unsigned)d.count);
  body += ",\"probes\":";
  body += String((unsigned long)sensor.requests);
  body += ",\"probe_errors\":";
  body += String((unsigned long)sensor.requestErrors);
  body += "}";
  sendBody(body);
}

static bool filterReady=false;
static float smooth[3]={};
static uint32_t lastFilterTime=0;
static void updatePositionFilter(const TelemetryMGC3130::FrameDiagnostics &d,uint32_t now){
  if(!d.position_valid || !d.dsp_running || d.clipping){filterReady=false;return;}
  int xyz[3]={sensor.getPositionX(),sensor.getPositionY(),sensor.getPositionZ()};
  if(xyz[0]<=128||xyz[0]>=65407||xyz[1]<=128||xyz[1]>=65407){
    filterReady=false;return;
  }
  for(int i=0;i<3;i++){
    if(!filterReady||now-lastFilterTime>Tune::maxGapMs)smooth[i]=xyz[i];
    else {
      // Longer averaging for small fluctuations, fast tracking during movement.
      const float delta=xyz[i]-smooth[i];
      const float magnitude=delta<0 ? -delta : delta;
      const float response=magnitude>=1200 ? 1.0f : 0.15f+0.85f*magnitude/1200;
      smooth[i]+=Tune::positionAlpha*response*delta;
    }
  }
  lastFilterTime=now;filterReady=true;
}
static void appendFrameFields(String &body, const TelemetryMGC3130::FrameDiagnostics &d, uint8_t rawGesture, uint32_t rawTouchMask, bool compact = false, bool finalTap = false) {
  uint16_t x = sensor.getPositionX();
  uint16_t y = sensor.getPositionY();
  uint16_t z = sensor.getPositionZ();
  bool valid = d.position_valid && sensor.havePositionInfo();
  body += ",\"frame_seq\":";
  body += String((unsigned)d.message_seq);
  body += ",\"raw_hex\":\"";
  body += sensor.rawHex();
  body += "\",\"output_mask\":";
  body += String((unsigned)d.output_mask);
  body += ",\"system_info\":";
  body += String((unsigned)d.system_info);
  body += ",\"sd\":";
  if(d.sd_valid){
    body += "[";
    for(int i=0;i<5;i++){
      if(i)body += ",";
      char number[32];
      snprintf(number,sizeof(number),"%.6g",double(d.sd[i]));
      body += number;
    }
    body += "]";
  } else body += "null";
  body += ",\"cic\":";
  if(d.cic_valid){
    body += "[";
    for(int i=0;i<5;i++){
      if(i)body += ",";
      char number[32];snprintf(number,sizeof(number),"%.6g",double(d.cic[i]+32000.0f));
      body += number;
    }
    body += "]";
  } else body += "null";
  body += ",\"position_valid\":";
  body += boolText(valid);
  body += ",\"dsp_running\":";
  body += boolText(d.dsp_running);
  body += ",\"clipping\":";
  body += boolText(d.clipping);
  body += ",\"gesture_code\":";
  body += String((unsigned)rawGesture);
  if (!compact) {
    body += ",\"gesture_raw\":";
    body += String((unsigned)rawGesture);
  }
  body += ",\"gesture_word\":";
  body += String((unsigned long)d.gesture_word);
  body += ",\"touch_raw\":";
  body += String((unsigned long)(rawTouchMask & 0x7FFFUL));
  if (!compact) {
    body += ",\"touch_word\":";
    body += String((unsigned long)d.touch_word);
  body += ",\"airwheel_raw\":";
  body += String((unsigned)(d.airwheel_word & 0xFF));
  body += ",\"airwheel_valid\":";
  body += boolText(d.airwheel_valid);
  }
  body += ",\"xyz\":";
  if (valid) {
    body += "[";
    body += String((unsigned)x);
    body += ",";
    body += String((unsigned)y);
    body += ",";
    body += String((unsigned)z);
    body += "]";
  } else {
    body += "null";
  }
  body += ",\"filtered_xyz\":";
  if(valid && filterReady){
    body += "[";
    for(int i=0;i<3;i++){if(i)body += ",";body+=String(int(smooth[i]+0.5f));}
    body += "]";
  }else body += "null";
  body += ",\"pointer_active\":";
  body += boolText(engine.following());
  body += ",\"tap_pending\":";
  body += boolText(!finalTap && engine.pendingClick());
  if (engine.dx || engine.dy) {
    body += ",\"mouse_delta\":[";
    body += String(engine.dx);
    body += ',';
    body += String(engine.dy);
    body += ']';
  }
  if (compact) return;
  body += ",\"library_xyz\":[";
  body += String((unsigned)x);
  body += ",";
  body += String((unsigned)y);
  body += ",";
  body += String((unsigned)z);
  body += "],\"read_ok\":true";
}

static void sendSample(const TelemetryMGC3130::FrameDiagnostics &d, uint8_t rawGesture, uint32_t rawTouchMask, uint32_t nowMs) {
  String body;
  body.reserve(760);
  body += "{\"v\":1,\"type\":\"sample\",\"boot_id\":\"";
  body += bootId;
  body += "\",\"seq\":";
  body += String((unsigned long)sampleSeq);
  body += ",\"t_ms\":";
  body += String((unsigned long)nowMs);
  appendFrameFields(body, d, rawGesture, rawTouchMask, true);
  if(demo==Demo::Draw || demo==Demo::Mouse){
    body += ",\"demo_xy\":";
    if(motion.valid){
      body += "[";
      body += String(int(motion.x*10000));
      body += ",";
      body += String(int(motion.y*10000));
      body += "]";
    }else body += "null";
  }
  body += "}";
  sendBody(body);
}

static void reportEvent(const String &fields, const Decision &result, uint32_t observed, uint32_t now) {
  static const char *actions[]={"none","next_page","prev_page","first_page","last_page",
    "scroll_down","scroll_up","left_click","double_click","arm_pointer","track_pointer","page_down","page_up",
    "volume_up","volume_down","brightness_up","brightness_down"};
  const uint8_t action=mappedAction(result);
  dispatchControl(action,now);
  String body;
  body.reserve(940);
  body += "{\"v\":1,\"type\":\"event\",\"boot_id\":\"";
  body += bootId;
  body += "\",\"seq\":";
  body += String((unsigned long)eventSeq++);
  body += ",\"t_ms\":";
  body += String((unsigned long)observed);
  body += ",\"decided_ms\":";
  body += String((unsigned long)now);
  body += fields;
  body += ",\"gesture_id\":\"";
  body += result.id;
  body += "\",\"policy\":{\"decision\":\"";
  body += result.decision;
  body += "\",\"reason\":\"";
  body += result.reason;
  body += "\",\"action_code\":";
  body += String((unsigned)action);
  body += ",\"action_id\":\"";
  body += actions[action];
  body += "\",\"mirror_only\":";
  body += boolText(!controlEnabled());
  body += "}}";
  sendBody(body);
}

static bool scanForSensor() {
  for (uint8_t address = 1; address < 127; ++address) {
    Wire.beginTransmission(address);
    if (Wire.endTransmission() == 0 && address == 0x42) return true;
  }
  return false;
}

static int configureWithRetry(const char *step, int8_t (*operation)(), uint32_t nowMs) {
  sendInit(step, "start", 0, -1, "开始配置", nowMs);
  int result = -1;
  for (uint8_t attempt = 1; attempt <= MAX_INIT_ATTEMPTS; ++attempt) {
    result = operation();
    if (result == 0) {
      sendInit(step, "ok", attempt, result, "配置返回 0", nowMs);
      return 0;
    }
    sendInit(step, "retrying", attempt, sensor.configCode, "等待配置确认，稍后重试", nowMs);
    delay(100);
  }
  String why = sensor.configCode==2000 ? "未收到配置确认，检查 D2 / TS 与上拉" :
               sensor.configCode>=1000 ? "I2C 写入失败，检查供电与接线" : "芯片拒绝参数，核对模块固件";
  sendInit(step, "failed", MAX_INIT_ATTEMPTS, sensor.configCode, why+" #"+String(sensor.configCode), nowMs);
  return -1;
}

static int8_t noOperationGestureEnable() { return sensor.enableGestures(); }
static int8_t noOperationTouchEnable() { return sensor.enableTouchDetection(); }
static int8_t noOperationAirwheelDisable() { return sensor.disableAirWheel(); }

// Sample actual CIC after an AFE change. This is an empty-field experiment,
// not a position calibration. Read the original runtime setting before altering it.
static bool collectCic(float (&mean)[5]){
  int count=0;
  for(int i=0;i<5;i++)mean[i]=0;
  for(int i=0;i<180 && count<12;i++){
    sensor.sensorDataRecv();
    const auto &frame=sensor.diagnostics();
    if(frame.frame_matched && frame.cic_valid){
      for(int k=0;k<5;k++)mean[k]+=frame.cic[k]+32000.0f;
      ++count;
    }
    delay(2);
  }
  if(count<6)return false;
  for(int k=0;k<5;k++)mean[k]/=count;
  return true;
}
static float afeDistance(float value){return value>32000?value-32000:32000-value;}
static bool writeAfe(int channel,int value){
  for(int attempt=0;attempt<3;attempt++){
    if(sensor.setSignalMatching(channel,uint8_t(value))==0)return true;
    delay(60);
  }
  return false;
}

static bool matchAfe(uint32_t now){

  int original[5];
  for(int channel=0;channel<5;channel++){
    original[channel]=sensor.readSignalMatching(channel);
    if(original[channel]<0)return false;
  }
  for(int i=0;i<5;i++)afeApplied[i]=original[i];
  float before[5];
  bool restore=false;
  for(int channel=0;channel<5 && !restore;channel++){
    if(!collectCic(before)){restore=true;break;}
    if(afeDistance(before[channel])<1200)continue;
    int best=original[channel];float bestScore=afeDistance(before[channel]);
    const int offsets[]={-128,-96,-64,-32,-16,16,32,64,96,128};
    for(int delta:offsets){
      int candidate=original[channel]+delta;
      if(candidate<0||candidate>255)continue;
      if(!writeAfe(channel,candidate)){restore=true;break;}
      delay(40);
      float current[5];
      if(!collectCic(current)){restore=true;break;}
      float score=afeDistance(current[channel]);
      if(score+500<bestScore){best=candidate;bestScore=score;}
    }
    if(!restore){
      int coarse=best;
      const int refine[]={-8,8,-4,4,-2,2,-1,1};
      for(int delta: refine){
        int candidate=(delta>=-2 && delta<=2?best:coarse)+delta;
        if(candidate<0||candidate>255)continue;
        if(!writeAfe(channel,candidate)){restore=true;break;}
        delay(40);float current[5];
        if(!collectCic(current)){restore=true;break;}
        float score=afeDistance(current[channel]);
        if(score+120<bestScore){best=candidate;bestScore=score;}
      }
    }
    if(!restore && !writeAfe(channel,best))restore=true;
    if(!restore){
      afeApplied[channel]=best;
      String msg=String("AFE 通道 ")+String(channel)+" 原值 "+String(original[channel])+" 试验值 "+String(best);
      sendInit("afe_channel", "ok", channel+1,best,msg,now);
    }
  }
  // Validate the settled signal, including channels skipped by the search.
  delay(80);
  bool healthy=!restore && collectCic(before);
  for(int i=0;i<5 && healthy;i++)healthy=afeDistance(before[i])<12000;
  if(healthy)return true;
  for(int i=0;i<5;i++){
    afeApplied[i]=writeAfe(i,original[i])?original[i]:-1;
  }
  return false;
}

static bool tuneAfeEmptyField(uint32_t now){
  if(!Tune::afeAutoTune)return true;
  for(int attempt=1;attempt<=3;attempt++){
    if(matchAfe(now)){
      sendInit("afe_auto","ok",attempt,0,"五路空场 CIC 已通过匹配检查",now);
      return true;
    }
    if(attempt<3){
      sendInit("afe_auto","retrying",attempt,-1,"AFE 读写或空场检查异常，移开手后自动重试",now);
      delay(400);
    }
  }
  sendInit("afe_auto","failed",3,-1,"AFE 匹配未通过，请保持空场并重新上电",now);
  return false;
}

void gestureScopeSetup() {
  previousMicros = micros();
  totalMicros = 0;
  Serial.begin(115200);
  beginControl();
  delay(200);
  bootId = makeBootId();
  firmwarePhase = "initializing";
  uint32_t nowMs = (uint32_t)(monotonicMicros() / 1000ULL);
  sendHello();
  sendHeartbeat(nowMs);

  sendInit("i2c_scan", "start", 1, -1, "扫描 I2C 地址 0x42", nowMs);
  Wire.begin();
  bool found = false;
  for (int n = 0; n < 3 && !found; ++n) { found = scanForSensor(); if (!found) delay(250); }
  if (!found) {
    sendInit("i2c_scan", "failed", 1, -1, "未找到 MGC3130 0x42；核对供电、共地与 SDA/SCL", nowMs);
    firmwarePhase = "init_failed";
    return;
  }
  sendInit("i2c_scan", "ok", 1, 0, "找到 0x42", nowMs);

  sendInit("sensor_reset_begin", "start", 1, -1, "复位并执行基线 begin 配置", nowMs);
  sensor.begin();
  sendInit("sensor_reset_begin","ok",1,0,"复位时序完成",nowMs);
  for(uint8_t i=0;i<5;i++){
    if(Tune::afeMatch[i]<0)continue;
    if(Tune::afeMatch[i]>255 || sensor.setSignalMatching(i,uint8_t(Tune::afeMatch[i]))!=0){
      sendInit("afe_match","failed",1,sensor.configCode,"AFE 通道设置失败，请恢复默认 -1",nowMs);
      firmwarePhase="init_failed";return;
    }
    afeApplied[i]=Tune::afeMatch[i];
    sendInit("afe_match","ok",1,0,"应用 AFE RAM 参数",nowMs);
  }
  if(configureWithRetry("airwheel_off",noOperationAirwheelDisable,nowMs) ||
     configureWithRetry(Tune::positionOnly?"gestures_off":"gestures_on",
       [](){return Tune::positionOnly?sensor.disableGestures():noOperationGestureEnable();},nowMs) ||
     configureWithRetry(Tune::positionOnly||!Tune::touchEnabled?"touch_off":"touch_on",
       [](){return Tune::positionOnly||!Tune::touchEnabled?sensor.disableTouchDetection():noOperationTouchEnable();},nowMs) ||
     configureWithRetry(Tune::approach?"approach_on":"approach_off",
       [](){return Tune::approach?sensor.enableApproachDetection():sensor.disableApproachDetection();},nowMs) ||
     configureWithRetry("data_output_enable",[](){return sensor.enableDataOutput();},nowMs) ||
     configureWithRetry("data_output_lock",[](){return sensor.lockDataOutput();},nowMs) ||
     !tuneAfeEmptyField(nowMs) ||
     configureWithRetry("calibrate",[](){return sensor.calibrate();},nowMs)){
    firmwarePhase="init_failed";
    return;
  }
  delay(250);
  nowMs=(uint32_t)(monotonicMicros()/1000ULL);
  lastProbe=nowMs;
  sensorReady = true;
  firmwarePhase = "waiting_for_data";
  lastHeartbeatMs = nowMs;
  lastStatsMs = nowMs;
  lastSampleMs = nowMs - SAMPLE_PERIOD_MS;
}

void gestureScopeLoop() {
  uint32_t loopStartUs = micros();
  uint64_t microsNow = monotonicMicros();
  uint32_t nowMs = (uint32_t)(microsNow / 1000ULL);

  if (!sensorReady) {
    if ((uint32_t)(nowMs - lastHeartbeatMs) >= 1000UL) {
      lastHeartbeatMs = nowMs;
      sendHeartbeat(nowMs);
    }
    delay(5);
    return;
  }

  updateControl(nowMs);
  Decision delayed=engine.tick(nowMs);
  if(delayed.id) reportEvent(pendingFrame,delayed,pendingAt,nowMs);
  sensor.sensorDataRecv();
  const TelemetryMGC3130::FrameDiagnostics &d = sensor.diagnostics();
  if (d.read_ok && d.frame_matched) {
    if(d.clipping)++clippedFrames;
    if(d.position_valid)++validFrames;
    uint8_t rawGesture = sensor.getGestureInfo();
    uint16_t touch = (uint16_t)(d.touch_word & 0x7FFFUL);
    firmwarePhase = d.dsp_running ? "running" : "degraded_dsp_not_running";
    const bool progress = (d.gesture_word & 0x80000000UL) != 0;
    updatePositionFilter(d,nowMs);
    // Rail samples during clipping are still logged as chip-valid, but are unsuitable for movement.
    const bool usablePosition=d.position_valid && (!GESTURE_SCOPE_HID || Tune::mode==1 || filterReady);
    Observation f={nowMs,rawGesture,touch,usablePosition,d.dsp_running,d.clipping,progress,
                   sensor.getPositionX(),sensor.getPositionY(),sensor.getPositionZ()};
    f.sdValid=d.sd_valid;
    for(int i=0;i<5;i++)f.sd[i]=d.sd[i];
    Decision result=Tune::positionOnly ? Decision() : engine.observe(f);
    if(Tune::mode==1)demoPointer(f);
    moveControl(engine.dx, engine.dy);
    if(result.id || result.pending){
      String fields;
      fields.reserve(600);
      appendFrameFields(fields,d,rawGesture,touch,false,result.pending);
      if(result.pending){
        pendingFrame=fields;
        pendingAt=nowMs;
      } else reportEvent(fields,result,nowMs,nowMs);
    }
    if ((uint32_t)(nowMs - lastSampleMs) >= SAMPLE_PERIOD_MS || result.id || progress != lastProgress || d.position_valid != lastValid ||
        d.clipping != lastClipped || d.dsp_running != lastRunning) {
      lastSampleMs = nowMs;
      sendSample(d, rawGesture, touch, nowMs);
      ++sampleSeq;
    }
    lastProgress = progress;
    lastValid = d.position_valid;
    lastClipped = d.clipping;
    lastRunning = d.dsp_running;

  }

  if ((uint32_t)(nowMs - lastHeartbeatMs) >= 1000UL) {
    lastHeartbeatMs = nowMs;
    sendHeartbeat(nowMs);
  }
  if ((uint32_t)(nowMs - lastStatsMs) >= 1000UL) {
    lastStatsMs = nowMs;
    sendStats(nowMs);
  }

  if (!d.transfer_ready) {
    if(Tune::probeMs && nowMs-lastSampleMs>=Tune::probeMs && nowMs-lastProbe>=Tune::probeMs){
      lastProbe=nowMs;
      sensor.requestSnapshot();
    }
    delay(1);
  }
  uint32_t elapsedUs = (uint32_t)(micros() - loopStartUs);
  loopDurationsUs[loopDurationCursor] = elapsedUs;
  loopDurationCursor = (uint8_t)((loopDurationCursor + 1) % 64);
  if (loopDurationCount < 64) ++loopDurationCount;
}

