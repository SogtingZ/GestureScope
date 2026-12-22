/*
 * Instrumented DFRobot_MGC3130 derivative. See TelemetryMGC3130.h and
 * LICENSE_DFRobot_MGC3130.txt. Register writes and high-level decode follow
 * the upstream MIT-licensed implementation; extra raw fields are diagnostic.
 */
#include "TelemetryMGC3130.h"
#include "Tuning.h"
#include <math.h>

TelemetryMGC3130::TelemetryMGC3130(uint8_t DPin, uint8_t MCLRPin, TwoWire *pWire) {
  _deviceAddr = TELEMETRY_MGC3130_IIC_ADDR;
  _pWire = pWire;
  _tsPin = DPin;
  _resPin = MCLRPin;
  position = false;
  lastTimeStamp = 0;
  lastTouch = 0;
  nowTimeStamp = 0;
  nowTouch = 0;
  memset(&info, 0, sizeof(info));
  memset(&_diag, 0, sizeof(_diag));
  memset(&_counters, 0, sizeof(_counters));
}

uint16_t TelemetryMGC3130::little16(const uint8_t *p) {
  return (uint16_t)p[0] | ((uint16_t)p[1] << 8);
}

uint32_t TelemetryMGC3130::little32(const uint8_t *p) {
  return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

void TelemetryMGC3130::tsInput(void) { pinMode(_tsPin, INPUT); }
void TelemetryMGC3130::tsOutput(void) {
#ifdef ESP32
  pinMode(_tsPin, OUTPUT_OPEN_DRAIN);
#else
  pinMode(_tsPin, OUTPUT);
#endif
 }
void TelemetryMGC3130::tsWrite(uint8_t mode) { digitalWrite(_tsPin, mode); }
uint8_t TelemetryMGC3130::tsRead(void) { return digitalRead(_tsPin); }

void TelemetryMGC3130::reset(void) {
  pinMode(_resPin, OUTPUT);
  digitalWrite(_resPin, LOW);
  delay(250);
  digitalWrite(_resPin, HIGH);
  delay(2000);
}

bool TelemetryMGC3130::begin(void) {
  _pWire->begin();
#if defined(ESP32) || defined(ESP8266)
  _pWire->setClock(Tune::i2cClock);
#endif
  tsInput();
  reset();
  // Configure each feature once in the runtime, with its own diagnostic.
  return true;
}

int8_t TelemetryMGC3130::calibrate() {
  const uint8_t cmd[12]={0,0x10};
  return configureRuntime(cmd,sizeof(cmd));
}

int8_t TelemetryMGC3130::setSignalMatching(uint8_t electrode, uint8_t value) {
  if(electrode>=5)return -1;
  const uint8_t cmd[12]={uint8_t(0x50+electrode),0,0,0,value,0,0,0,0,0,0,0};
  return configureRuntime(cmd,sizeof(cmd));
}
int TelemetryMGC3130::readSignalMatching(uint8_t electrode){
  if(electrode>=5)return -1;
  const uint8_t msg[12]={12,0,0,0x06,0xA2,0,0,0,uint8_t(0x50+electrode),0,0,0};
  _pWire->beginTransmission(_deviceAddr);
  for(unsigned i=0;i<sizeof(msg);i++)_pWire->write(msg[i]);
  if(_pWire->endTransmission())return -1;
  int value=-1;bool acknowledged=false;
  for(int i=0;i<180;i++){
    if(tsRead()!=LOW){delay(1);continue;}
    uint8_t response[72]={};
    uint8_t count=readConfig(response,sizeof(response));
    if(count<16)continue;
    if(response[3]==0xA2 && little16(response+4)==0x50+electrode){
      uint32_t result=little32(response+8);
      if(result<=255)value=int(result);
    }
    if(response[3]==0x15 && response[4]==0x06){
      if(little16(response+6)!=0)return -1;
      acknowledged=true;
    }
    if(value>=0 && acknowledged)return value;
  }
  return -1;
}
static uint8_t electrodeMaskHigh(){
  return (Tune::electrodeTelemetry?0x10:0) | (Tune::cicTelemetry?0x08:0);
}
static uint8_t dataMaskLow(){return Tune::mode==1?0x13:0x1E;}
void TelemetryMGC3130::requestSnapshot(){
  // One-shot 0x91 only when the usual change-driven stream goes quiet.
  const uint8_t cmd[12]={0xA2,0,0,0,dataMaskLow(),electrodeMaskHigh(),0,0,0x3F,0x18,0,0};
  ++requests;
  if(setRuntimeParameter(cmd,sizeof(cmd))!=sizeof(cmd))++requestErrors;
}

uint8_t TelemetryMGC3130::setRuntimeParameter(const void *pBuf, size_t size) {
  const uint8_t *bytes = (const uint8_t *)pBuf;
  _pWire->beginTransmission(_deviceAddr);
  _pWire->write((uint8_t)0x10);
  _pWire->write((uint8_t)0x00);
  _pWire->write((uint8_t)0x00);
  _pWire->write((uint8_t)0xA2);
  for (size_t i = 0; i < size; ++i) _pWire->write(bytes[i]);
  uint8_t error = _pWire->endTransmission();
  if(error){configCode=1000+error;return 0;}
  ++_counters.config_writes;
  return (uint8_t)size;
}

uint8_t TelemetryMGC3130::readConfig(void *pBuf, size_t size) {
  uint8_t *out = (uint8_t *)pBuf;
  tsOutput();
  tsWrite(LOW);
  uint8_t received = _pWire->requestFrom(_deviceAddr, (uint8_t)size);
  size_t index = 0;
  while (_pWire->available() && index < size) out[index++] = (uint8_t)_pWire->read();
  while (index < size) out[index++] = 0;
  tsInput();  // release, never actively drive high
  delay(1);
  return received;
}

int8_t TelemetryMGC3130::configureRuntime(const uint8_t *pBuf, size_t size) {
  uint8_t recvBuf[16];
  memset(recvBuf, 0, sizeof(recvBuf));
  // Pending boot / sensor messages are not acknowledgements.
  if (setRuntimeParameter(pBuf, size) == size) {
    configCode=2000; // acknowledgement timeout
    for (int n = 0; n < 180; ++n) {
      if (tsRead() != LOW) { delay(1); continue; }
      if (readConfig(recvBuf, 16) != 16 || recvBuf[0] != 16 ||
          recvBuf[3] != 0x15 || recvBuf[4] != 0xA2) continue;
      configCode=little16(recvBuf+6);
      if (configCode == 0) return 0;
      break;
    }
  }
  ++_counters.config_errors;
  return -1;
}

int8_t TelemetryMGC3130::enableTouchDetection(void) {
  const uint8_t buf[] = {0x97, 0x00, 0x00, 0x00, 0x08, 0x00, 0x00, 0x00, 0x08, 0x00, 0x00, 0x00};
  return configureRuntime(buf, sizeof(buf));
}
int8_t TelemetryMGC3130::disableTouchDetection(void) {
  const uint8_t buf[] = {0x97, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x08, 0x00, 0x00, 0x00};
  return configureRuntime(buf, sizeof(buf));
}
int8_t TelemetryMGC3130::enableApproachDetection(void) {
  const uint8_t buf[] = {0x97, 0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00};
  return configureRuntime(buf, sizeof(buf));
}
int8_t TelemetryMGC3130::disableApproachDetection(void) {
  const uint8_t buf[] = {0x97, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00};
  return configureRuntime(buf, sizeof(buf));
}
int8_t TelemetryMGC3130::enableAirWheel(void) {
  const uint8_t buf[] = {0x90, 0x00, 0x00, 0x00, 0x20, 0x00, 0x00, 0x00, 0x20, 0x00, 0x00, 0x00};
  return configureRuntime(buf, sizeof(buf));
}
int8_t TelemetryMGC3130::disableAirWheel(void) {
  const uint8_t buf[] = {0x90, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x20, 0x00, 0x00, 0x00};
  return configureRuntime(buf, sizeof(buf));
}
int8_t TelemetryMGC3130::enableGestures(void) {
  const uint8_t buf[] = {0x85, 0x00, 0x00, 0x00, uint8_t(Tune::mode==1?(Tune::pptVertical?0x1F:0x07):0x7F), 0x00, 0x00, 0x00, 0x7F, 0x00, 0x00, 0x00};
  return configureRuntime(buf, sizeof(buf));
}
int8_t TelemetryMGC3130::disableGestures(void) {
  const uint8_t buf[] = {0x85, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x7F, 0x00, 0x00, 0x00};
  return configureRuntime(buf, sizeof(buf));
}
int8_t TelemetryMGC3130::enableDataOutput(void) {
  // Also report clipping and DSP transitions (bits 17,18), even without new XYZ.
  const uint8_t buf[] = {0xA0, 0x00, 0x00, 0x00, dataMaskLow(), electrodeMaskHigh(), 0x06, 0x00, 0x3F, 0x18, 0x07, 0x80};
  return configureRuntime(buf, sizeof(buf));
}
int8_t TelemetryMGC3130::lockDataOutput(void) {
  const uint8_t buf[] = {0xA1, 0x00, 0x00, 0x00, dataMaskLow(), electrodeMaskHigh(), 0x00, 0x00, 0x3F, 0x18, 0x00, 0x00};
  return configureRuntime(buf, sizeof(buf));
}

uint16_t TelemetryMGC3130::getPositionX(void) { return info.xPosition; }
uint16_t TelemetryMGC3130::getPositionY(void) { return info.yPosition; }
uint16_t TelemetryMGC3130::getPositionZ(void) { return info.zPosition; }
uint8_t TelemetryMGC3130::getGestureInfo(void) { return (uint8_t)(info.gestureInfo & 0xFF); }
bool TelemetryMGC3130::havePositionInfo(void) { return position; }

uint16_t TelemetryMGC3130::getTouchInfo(void) {
  uint16_t data = info.touchInfo & 0xFFFF;
  if (info.touchInfo & 0x3E0) {
    if ((nowTouch == lastTouch) && (nowTimeStamp == lastTimeStamp)) data = info.touchInfo & 0xFC1F;
  }
  if (info.touchInfo & 0x7C00) {
    if ((nowTouch == lastTouch) && (nowTimeStamp == lastTimeStamp)) data = info.touchInfo & 0x83FF;
  }
  lastTouch = nowTouch;
  lastTimeStamp = nowTimeStamp;
  return data;
}

uint8_t TelemetryMGC3130::readSensor(void *pBuf, size_t size) {
  uint8_t *out = (uint8_t *)pBuf;
  tsOutput();
  tsWrite(LOW);
  uint8_t received = _pWire->requestFrom(_deviceAddr, (uint8_t)size);
  size_t index = 0;
  while (_pWire->available() && index < size) out[index++] = (uint8_t)_pWire->read();
  while (index < size) out[index++] = 0;
  tsInput();  // release, never actively drive high
  delay(1);
  return received;
}

void TelemetryMGC3130::sensorDataRecv(void) {
  ++_counters.polls;
  memset(&_diag, 0, sizeof(_diag));
  memset(&info, 0, sizeof(info));
  position = false;
  _diag.requested = 24 + (Tune::electrodeTelemetry?20:0) + (Tune::cicTelemetry?20:0) + 4;
  _diag.transfer_ready = (tsRead() == LOW);
  if (!_diag.transfer_ready) {
    ++_counters.transfer_not_ready;
    return;
  }
  uint8_t pbuf[72];
  memset(pbuf, 0, sizeof(pbuf));
  uint8_t received = readSensor(pbuf, _diag.requested);
  _diag.count = received;
  _diag.read_ok = received >= 8 && pbuf[0] >= 8 && pbuf[0] <= received;
  if (!_diag.read_ok) {
    if (received == 0) ++_counters.i2c_read_failures;
    else ++_counters.short_reads;
    return;
  }
  if(pbuf[3]==0x15 && pbuf[4]==0xA2){
    if(little16(pbuf+6)!=0)++requestErrors;
    return;
  }
  ++_counters.frames_received;
  _diag.raw_len = pbuf[0];
  memcpy(_diag.raw, pbuf, _diag.raw_len);
  _diag.length = pbuf[0];
  _diag.header_flags = pbuf[1];
  _diag.message_seq = pbuf[2];
  _diag.message_id = pbuf[3];
  _diag.output_mask = little16(&pbuf[4]);
  _diag.timestamp = pbuf[6];
  _diag.system_info = pbuf[7];
  _diag.position_valid = (pbuf[7] & 0x01) != 0;
  _diag.airwheel_valid = (pbuf[7] & 0x02) != 0;
  _diag.raw_data_valid = (pbuf[7] & 0x04) != 0;
  _diag.noise_power_valid = (pbuf[7] & 0x08) != 0;
  _diag.environmental_noise = (pbuf[7] & 0x10) != 0;
  _diag.clipping = (pbuf[7] & 0x20) != 0;
  _diag.dsp_running = (pbuf[7] & 0x80) != 0;
  // DS40001718E table 4-10. Optional fields change every subsequent offset.
  const uint16_t mask = _diag.output_mask;
  uint8_t offset = 8 + ((mask & 1) ? 2 : 0);
  const unsigned required = offset + ((mask & 2) ? 4 : 0) + ((mask & 4) ? 4 : 0)
                            + ((mask & 8) ? 2 : 0) + ((mask & 16) ? 6 : 0)
                            + ((mask & 32)?4:0) + ((mask & 0x800)?20:0) + ((mask & 0x1000)?20:0);
  if (pbuf[3] != 0x91 || !(mask & 0x1E) || required > _diag.length) {
    ++_counters.unmatched_frames;
    return;
  }
  _diag.frame_matched = true;
  ++_counters.matched_frames;
  if (mask & 2) { _diag.gesture_word = little32(pbuf + offset); offset += 4; }
  if (mask & 4) { _diag.touch_word = little32(pbuf + offset); offset += 4; }
  if (mask & 8) { _diag.airwheel_word = little16(pbuf + offset); offset += 2; }
  info.gestureInfo = _diag.gesture_word;
  info.touchInfo = _diag.touch_word;
  nowTimeStamp = (uint16_t)(_diag.touch_word >> 16);
  nowTouch = (uint16_t)_diag.touch_word;
  _diag.airwheel_valid &= (mask & 8) != 0;
  _diag.position_valid &= (mask & 16) != 0;
  if (_diag.airwheel_valid) info.airWheelInfo = _diag.airwheel_word;
  if (_diag.position_valid) {
    position = true;
    info.xPosition = little16(pbuf + offset);
    info.yPosition = little16(pbuf + offset + 2);
    info.zPosition = little16(pbuf + offset + 4);
    _diag.library_x = info.xPosition;
    _diag.library_y = info.yPosition;
    _diag.library_z = info.zPosition;
  }
  if(mask & 16)offset+=6;
  if(mask & 32)offset+=4;
  // Float32 data are IEEE 754 little endian, S,W,N,E,C. Never pass NaN/Inf to JSON.
  if(mask & 0x800){
    _diag.cic_valid=true;
    for(int i=0;i<5;i++){
      uint32_t bits=little32(pbuf+offset+i*4);
      memcpy(&_diag.cic[i],&bits,sizeof(bits));
      _diag.cic_valid &= isfinite(_diag.cic[i]);
    }
    offset+=20;
  }
  if(mask & 0x1000){
    _diag.sd_valid=_diag.raw_data_valid;
    for(int i=0;i<5;i++){
      uint32_t bits=little32(pbuf+offset+i*4);
      memcpy(&_diag.sd[i],&bits,sizeof(bits));
      _diag.sd_valid &= isfinite(_diag.sd[i]);
    }
  }
}

String TelemetryMGC3130::rawHex(void) const {
  static const char digits[] = "0123456789abcdef";
  String out;
  out.reserve(_diag.raw_len * 2);
  for (uint8_t i = 0; i < _diag.raw_len; ++i) {
    out += digits[(_diag.raw[i] >> 4) & 0x0F];
    out += digits[_diag.raw[i] & 0x0F];
  }
  return out;
}

