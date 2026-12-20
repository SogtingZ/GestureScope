// Minimal host-only declarations for syntax/type checking the Arduino sketch.
// This is NOT an Arduino runtime and cannot validate target-core linkage or hardware behavior.
#pragma once
#include <cstdint>
#include <cstddef>
#include <cstdio>
#include <cstring>
#include <string>

#define HEX 16
#define DEC 10
#define LOW 0
#define HIGH 1
#define INPUT 0
#define OUTPUT 1
#define D2 5
#define D4 7

typedef uint8_t byte;

class String {
 public:
  std::string value;
  String() = default;
  String(const char *text) : value(text ? text : "") {}
  String(char c) : value(1, c) {}
  String(int v) : value(std::to_string(v)) {}
  String(unsigned int v) : value(std::to_string(v)) {}
  String(long v) : value(std::to_string(v)) {}
  String(unsigned long v) : value(std::to_string(v)) {}
  size_t length() const { return value.size(); }
  void reserve(size_t) {}
  char operator[](size_t i) const { return value[i]; }
  String &operator+=(const String &other) { value += other.value; return *this; }
  String &operator+=(const char *text) { value += text; return *this; }
  String &operator+=(char c) { value.push_back(c); return *this; }
  const char *c_str() const { return value.c_str(); }
};

inline String operator+(const String &a, const String &b) { String out(a); out += b; return out; }
inline String operator+(const String &a, const char *b) { String out(a); out += b; return out; }
inline String operator+(const char *a, const String &b) { String out(a); out += b; return out; }

class HardwareSerial {
 public:
  void begin(unsigned long) {}
  void print(const String &s) { std::printf("%s",s.c_str()); }
  void print(const char *s) { std::printf("%s",s); }
  void print(char c) { std::putchar(c); }
  void print(unsigned long, int = DEC) {}
  void print(int n, int mode = DEC) { std::printf(mode==HEX?"%X":"%d",n); }
  void println(const String &) {}
  void println(const char *) {}
};

extern HardwareSerial Serial;
extern unsigned long micros();
extern void delay(unsigned long);
extern void pinMode(uint8_t, uint8_t);
extern void digitalWrite(uint8_t, uint8_t);
extern int digitalRead(uint8_t);
extern long random(long);

