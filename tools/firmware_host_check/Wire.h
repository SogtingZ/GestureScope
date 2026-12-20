#pragma once
#include <cstdint>
#include <cstddef>
#include <vector>

class TwoWire {
 public:
  bool begin() { return true; }
  bool setClock(uint32_t) { return true; }
  void beginTransmission(uint8_t) {}
  size_t write(uint8_t) { return 1; }
  uint8_t endTransmission() { return 0; }
  std::vector<uint8_t> data;
  size_t offset = 0;
  uint8_t requestFrom(uint8_t, uint8_t count) {
    offset = 0;
    if (count == 16) data = {16,0,1,0x15,0xA2,0,0,0,0,0,0,0,0,0,0,0};
    return (uint8_t)data.size();
  }
  int available() { return offset < data.size(); }
  int read() { return data.at(offset++); }
};

extern TwoWire Wire;

