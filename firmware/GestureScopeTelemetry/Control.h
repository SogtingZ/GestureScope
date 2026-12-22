#pragma once
#include "Tuning.h"
#include "GestureEngine.h"
#include <string.h>

enum class Demo { Ppt, Mouse, Volume, Brightness, Draw, Pause };
static Demo demo=Demo::Ppt;
static const char *demoNames[]={"ppt","mouse","volume","brightness","draw","pause"};

static uint8_t mappedAction(const Decision &event){
  if(Tune::mode!=1)return event.action;
  if(strcmp(event.decision,"recognized") || !event.id)return 0;
  const bool clockwise=!strcmp(event.id,"circle_cw");
  const bool rotating=clockwise || !strcmp(event.id,"circle_ccw");
  switch(demo){
    case Demo::Ppt:
      if(!strcmp(event.id,"flick_rl"))return 3;
      if(!strcmp(event.id,"flick_lr"))return 4;
      if(rotating)return clockwise?5:6;
      return event.action;
    case Demo::Volume: return rotating?(clockwise?13:14):0;
    case Demo::Brightness: return rotating?(clockwise?15:16):0;
    case Demo::Mouse:
      if(!strcmp(event.id,"tap"))return 7;
      if(!strcmp(event.id,"double_tap"))return 8;
      return 0;
    default: return 0;
  }
}
#if GESTURE_SCOPE_HID
#if ARDUINO_USB_MODE
#error "Select Arduino Nano ESP32 / USB Mode / Normal mode (TinyUSB)"
#endif
#include "USB.h"
#include "USBHIDKeyboard.h"
#include "USBHIDMouse.h"
#include "USBHIDConsumerControl.h"
static USBHIDConsumerControl media;
static USBHIDKeyboard scopeKeyboard;
static USBHIDMouse scopeMouse;
static bool pressed=false, secondClick=false;
static uint32_t pressedAt=0, clickedAt=0;
static void beginControl() {
  scopeKeyboard.begin();
  scopeMouse.begin();
  media.begin();
  USB.begin();
  delay(1500);
}
static bool anchored=false;
static void readDemo(){
  static char line[32];
  static size_t length=0;
  for(int n=0;n<64 && Serial.available();++n){
    int ch=Serial.read();
    if(ch=='\n'){
      if(length<sizeof(line)){
        line[length]=0;
        for(unsigned i=0;i<sizeof(demoNames)/sizeof(*demoNames);i++){
          if(length!=5+strlen(demoNames[i]) || strncmp(line,"DEMO ",5) || strcmp(line+5,demoNames[i]))continue;
          demo=static_cast<Demo>(i);
          anchored=false;
          secondClick=false;
          if(pressed)scopeKeyboard.releaseAll();
          pressed=false;
        }
      }
      length=0;
    }else if(length<sizeof(line))line[length++]=ch;
  }
}

static void demoPointer(bool valid,int x,int y,uint32_t now){
  static int lastX,lastY;
  static uint32_t lastTime;
  if(demo!=Demo::Mouse || !valid){anchored=false;return;}
  if(anchored && now-lastTime<25)return;
  if(anchored && now-lastTime<=Tune::maxGapMs && !secondClick){
    int dx=constrain((x-lastX)/65,-65,65);
    int dy=constrain((lastY-y)/110,-55,55);
    if(abs(dx)>2 || abs(dy)>2)scopeMouse.move(dx,dy,0);
    else {lastTime=now;return;}
  }
  lastX=x;lastY=y;lastTime=now;anchored=true;
}

static void updateControl(uint32_t now) {
  if(Tune::mode==1)readDemo();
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
  if(action>=13 && action<=16){
    const uint16_t codes[]={CONSUMER_CONTROL_VOLUME_INCREMENT,CONSUMER_CONTROL_VOLUME_DECREMENT,
      CONSUMER_CONTROL_BRIGHTNESS_INCREMENT,CONSUMER_CONTROL_BRIGHTNESS_DECREMENT};
    media.press(codes[action-13]);
    media.release();
  }
  // 9 and 10 change local state only. Mouse movement uses moveControl().
}
#else
static void demoPointer(bool,int,int,uint32_t) {}
static void beginControl() {}
static void updateControl(uint32_t) {}
static void moveControl(int,int) {}
static void dispatchControl(uint8_t,uint32_t) {}
#endif
static bool controlEnabled(){return GESTURE_SCOPE_HID!=0;}
static const char *controlProfile(){return controlEnabled()?"keyboard_mouse":"diagnostic_no_hid";}
