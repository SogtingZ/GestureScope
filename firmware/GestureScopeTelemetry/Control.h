#pragma once
#include "Tuning.h"
#if GESTURE_SCOPE_HID
#if ARDUINO_USB_MODE
#error "Select Arduino Nano ESP32 / USB Mode / Normal mode (TinyUSB)"
#endif
#include "USB.h"
#include "USBHIDKeyboard.h"
#include "USBHIDMouse.h"
static USBHIDKeyboard scopeKeyboard;
static USBHIDMouse scopeMouse;
static bool pressed=false, secondClick=false;
static uint32_t pressedAt=0, clickedAt=0;
static void beginControl() {
  scopeKeyboard.begin();
  scopeMouse.begin();
  USB.begin();
  delay(1500);
}
static void updateControl(uint32_t now) {
  if(pressed && now-pressedAt>=60){
    scopeKeyboard.releaseAll();
    pressed=false;
  }
  if(secondClick && now-clickedAt>=Tune::clickSpacingMs){
    scopeMouse.click();
    secondClick=false;
  }
}
static void moveControl(int dx,int dy){
  if(!secondClick && (dx || dy))scopeMouse.move(dx,dy,0);
}
static void dispatchControl(uint8_t action, uint32_t now) {
  const uint8_t keys[]={0,KEY_RIGHT_ARROW,KEY_LEFT_ARROW,KEY_HOME,KEY_END};
  if((action>=1 && action<=4) || action==11 || action==12){
    scopeKeyboard.press(action==11?KEY_PAGE_DOWN:action==12?KEY_PAGE_UP:keys[action]);
    pressed=true;pressedAt=now;
  } else if(action==5 || action==6){
    scopeMouse.move(0,0,action==5?-Tune::wheelStep:Tune::wheelStep);
  } else if(action==7 || action==8){
    scopeMouse.click();
    clickedAt=now;secondClick=action==8;
  }
  // 9 and 10 change local state only. Mouse movement uses moveControl().
}
#else
static void beginControl() {}
static void updateControl(uint32_t) {}
static void moveControl(int,int) {}
static void dispatchControl(uint8_t,uint32_t) {}
#endif
static bool controlEnabled(){return GESTURE_SCOPE_HID!=0;}
static const char *controlProfile(){return controlEnabled()?"keyboard_mouse":"diagnostic_no_hid";}
