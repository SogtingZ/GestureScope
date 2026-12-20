// Host test bus. Never accesses the physical device.
#include "Arduino.h"
#include "Wire.h"
#include "GestureScopeRuntime.h"

HardwareSerial Serial;
TwoWire Wire;
static unsigned long ticks = 0;
unsigned long micros() { return ticks; }
void delay(unsigned long ms) { ticks += ms * 1000; }
void pinMode(uint8_t, uint8_t) {}
void digitalWrite(uint8_t, uint8_t) {}
int digitalRead(uint8_t) { return LOW; }
long random(long) { return 0; }

int main() {
  gestureScopeSetup();
  Wire.data = {24,8,59,0x91,30,1,56,0x81,0,0,0,128,0,0,0,0,0,0,90,166,18,83,107,10};
  gestureScopeLoop();
  delay(55);
  Wire.data[2]++;
  Wire.data[8]=2;
  Wire.data[11]=0;
  gestureScopeLoop();
  delay(60);
  Wire.data = {14,0,61,0x91,16,0,57,129,0,0,20,0,30,0};
  gestureScopeLoop();
  delay(60);
  Wire.data = {12,0,62,0x91,2,0,58,129,3,0,0,0};
  gestureScopeLoop();
  delay(1100);
  Wire.data = {24,8,63,0x91,30,1,56,0x81,0,0,0,0};
  gestureScopeLoop();
  return 0;
}
