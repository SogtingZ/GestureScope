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
      if(rotating)return clockwise?5:6;
      if(!strcmp(event.id,"tap"))return 7;
      if(!strcmp(event.id,"double_tap"))return 8;
      return 0;
    default: return 0;
  }
}
// Virtual coordinates for the two continuous demos only. Never replace sensor XYZ.
struct DemoMotion {
  bool valid=false;
  bool tracking=false;
  float x=0,y=0,anchorX=0,anchorY=0;
  uint32_t updated=0,reported=0;
  int previousZ=0;
  float depthSpeed=0;
  int dx=0,dy=0;

  static float limit(float value,float range){
    return value>range?range:value< -range?-range:value;
  }
  static float magnitude(float value){return value<0?-value:value;}

  void update(const Observation &f){
    dx=dy=0;
    const float south=f.sd[0],west=f.sd[1],north=f.sd[2],east=f.sd[3];
    const float horizontal=east+west,vertical=north+south;
    if(!f.valid || !f.running || f.clipped || !f.sdValid ||
       (demo==Demo::Mouse && (f.z>32000 || horizontal<75 || vertical<42))){
      valid=false;
      tracking=false;
      return;
    }
    // Normalize opposite pairs to retain motion when chip Y saturates.
    // Center and span reflect the observed working area of this electrode board.
    const float weightX=0.8f*limit(horizontal>0?horizontal/75:0,1);
    const float weightY=0.8f*limit(vertical>0?vertical/42:0,1);
    const float ratioX=horizontal>1?(east-west)/horizontal:0;
    const float ratioY=vertical>1?(north-south)/vertical:0;
    const float targetX=0.5f+weightX*limit((ratioX-0.17f)/0.82f,0.75f)+
                        (1-weightX)*limit((f.x-36500)/26000.0f,0.6f);
    const float targetY=0.5f-weightY*limit((ratioY+0.17f)/1.48f,0.75f)-
                        (1-weightY)*(f.y-30000)/65535.0f;
    const uint32_t dt=f.now-updated;
    updated=f.now;
    if(!valid || dt>Tune::maxGapMs){
      previousZ=f.z;
      depthSpeed=0;
      x=anchorX=targetX;
      y=anchorY=targetY;
      valid=true;
      tracking=false;
      reported=f.now;
      return;
    }
    if(!dt)return;
    // Height changes distort both planar axes. Attenuate the transient
    // before it reaches the canvas, and re-anchor the relative mouse.
    const float zRate=magnitude(f.z-previousZ)/dt;
    previousZ=f.z;
    depthSpeed+=(zRate-depthSpeed)*dt/(32.0f+dt);
    const float lift=limit(depthSpeed/130.0f,1.0f);
    const float offsetX=targetX-x,offsetY=targetY-y;
    const float distance=magnitude(offsetX)+magnitude(offsetY);
    const float moving=limit(distance/0.065f,1.0f);
    const float tau=100.0f-82.0f*moving;
    const float alpha=(1.0f-0.88f*lift*lift)*dt/(dt+tau);
    const float step=(demo==Demo::Draw?0.0022f:0.003f)*dt;
    x+=limit(alpha*(offsetX-limit(offsetX,0.002f)),step);
    y+=limit(alpha*(offsetY-limit(offsetY,0.003f)),step);
    if(demo==Demo::Draw)return;
    if(depthSpeed>85){
      tracking=false;
      reported=f.now;
      return;
    }
    if(f.now-reported<16)return;
    const uint32_t elapsed=f.now-reported;
    reported=f.now;
    if(!tracking){
      tracking=true;
      anchorX=x;
      anchorY=y;
      return;
    }
    // A small dead band absorbs tremor. Keep fractional travel for slow movement.
    const float vx=x-anchorX,vy=y-anchorY;
    const float speed=(magnitude(vx)+magnitude(vy))/elapsed;
    const float gain=340+820*limit(speed/0.0015f,1.0f);
    const float cap=limit(elapsed*1.25f,42);
    dx=int(limit((vx-limit(vx,0.0035f))*gain,cap));
    dy=int(limit((vy-limit(vy,0.0045f))*gain*0.72f,cap));
    if(dx)anchorX=magnitude(dx)>=int(cap)?x:anchorX+dx/gain;
    if(dy)anchorY=magnitude(dy)>=int(cap)?y:anchorY+dy/(gain*0.72f);
  }
};
static DemoMotion motion;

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
          motion.valid=false;
          secondClick=false;
          if(pressed)scopeKeyboard.releaseAll();
          pressed=false;
        }
      }
      length=0;
    }else if(length<sizeof(line))line[length++]=ch;
  }
}

static void demoPointer(const Observation &f){
  if(demo!=Demo::Mouse && demo!=Demo::Draw)return;
  motion.update(f);
  if(demo==Demo::Mouse && !secondClick && (motion.dx || motion.dy))
    scopeMouse.move(motion.dx,motion.dy,0);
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
static void demoPointer(const Observation &) {}
static void beginControl() {}
static void updateControl(uint32_t) {}
static void moveControl(int,int) {}
static void dispatchControl(uint8_t,uint32_t) {}
#endif
static bool controlEnabled(){return GESTURE_SCOPE_HID!=0;}
static const char *controlProfile(){return controlEnabled()?"keyboard_mouse":"diagnostic_no_hid";}
