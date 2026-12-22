/*
 * Telemetry-oriented derivative of DFRobot_MGC3130 (MIT License).
 * Original copyright (c) 2010 DFRobot Co.Ltd, author yangfeng.
 * Upstream: https://github.com/DFRobot/DFRobot_MGC3130
 *
 * Changes: exposes the most recently read Sensor_Data_Output frame and
 * read/validation counters without altering the original getter semantics.
 * See LICENSE_DFRobot_MGC3130.txt in this sketch directory.
 */
#ifndef GESTURE_SCOPE_TELEMETRY_MGC3130_H
#define GESTURE_SCOPE_TELEMETRY_MGC3130_H

#include <Arduino.h>
#include <Wire.h>

#define TELEMETRY_MGC3130_IIC_ADDR 0x42

class TelemetryMGC3130 {
 public:
  typedef struct {
    uint32_t gestureInfo;
    uint32_t touchInfo;
    uint32_t airWheelInfo;
    uint16_t xPosition;
    uint16_t yPosition;
    uint16_t zPosition;
  } __attribute__((packed)) sInfo_t;

  typedef struct {
    bool transfer_ready;
    bool read_ok;
    bool frame_matched;
    uint8_t requested;
    uint8_t count;
    uint8_t length;
    uint8_t header_flags;
    uint8_t message_seq;
    uint8_t message_id;
    uint8_t raw[72];
    uint8_t raw_len;
    uint16_t output_mask;
    uint8_t timestamp;
    uint8_t system_info;
    bool position_valid;
    bool airwheel_valid;
    bool raw_data_valid;
    bool noise_power_valid;
    bool sd_valid, cic_valid;
    float sd[5], cic[5];
    bool environmental_noise;
    bool clipping;
    bool dsp_running;
    uint32_t gesture_word;
    uint32_t touch_word;
    uint16_t airwheel_word;
    uint16_t library_x;
    uint16_t library_y;
    uint16_t library_z;
  } FrameDiagnostics;

  typedef struct {
    uint32_t polls;
    uint32_t transfer_not_ready;
    uint32_t i2c_read_failures;
    uint32_t short_reads;
    uint32_t frames_received;
    uint32_t matched_frames;
    uint32_t unmatched_frames;
    uint32_t config_writes;
    uint32_t config_errors;
  } Counters;

  TelemetryMGC3130(uint8_t DPin, uint8_t MCLRPin, TwoWire *pWire = &Wire);

  bool begin(void);
  int8_t enableDataOutput(void);
  int8_t lockDataOutput(void);
  int8_t calibrate();
  int8_t setSignalMatching(uint8_t electrode, uint8_t value);
  int readSignalMatching(uint8_t electrode);
  void requestSnapshot();
  int configCode = 0;
  uint32_t requests = 0, requestErrors = 0;
  void reset(void);
  void sensorDataRecv(void);

  int8_t enableGestures(void);
  int8_t disableGestures(void);
  int8_t disableAirWheel(void);
  int8_t enableAirWheel(void);
  int8_t disableApproachDetection(void);
  int8_t enableApproachDetection(void);
  int8_t disableTouchDetection(void);
  int8_t enableTouchDetection(void);

  uint16_t getPositionX(void);
  uint16_t getPositionY(void);
  uint16_t getPositionZ(void);
  uint16_t getTouchInfo(void);
  uint8_t getGestureInfo(void);
  bool havePositionInfo(void);

  const FrameDiagnostics &diagnostics(void) const { return _diag; }
  const Counters &counters(void) const { return _counters; }
  String rawHex(void) const;

 private:
  int8_t configureRuntime(const uint8_t *pBuf, size_t size);

  void tsInput(void);
  void tsOutput(void);
  void tsWrite(uint8_t mode);
  uint8_t tsRead(void);
  uint8_t readConfig(void *pBuf, size_t size);
  uint8_t readSensor(void *pBuf, size_t size);
  uint8_t setRuntimeParameter(const void *pBuf, size_t size);
  static uint32_t little32(const uint8_t *p);
  static uint16_t little16(const uint8_t *p);

  TwoWire *_pWire;
  uint8_t _deviceAddr;
  uint8_t _tsPin;
  uint8_t _resPin;
  sInfo_t info;
  bool position;
  uint16_t lastTimeStamp;
  uint16_t nowTimeStamp;
  uint16_t lastTouch;
  uint16_t nowTouch;
  FrameDiagnostics _diag;
  Counters _counters;
};

#endif

