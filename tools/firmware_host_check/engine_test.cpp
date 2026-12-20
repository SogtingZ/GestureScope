#include <cassert>
#include <cstring>
#include "GestureEngine.h"

static Observation point(uint32_t t, int x=20000, int raw=0, int touch=0, bool valid=true) {
  return Observation{t,(uint8_t)raw,(uint16_t)touch,valid,true,false,false,x,22000,31000};
}
static void check(Decision d,const char *id,int action){
  assert(d.id && !strcmp(d.id,id) && d.action==action);
}
int main(){
  const char* names[]={"garbage","flick_lr","flick_rl","flick_du","flick_ud","circle_cw","circle_ccw"};
  for(int code=1;code<=7;code++){
    GestureEngine g;
    check(g.observe(point(0,0,code,0,false)),names[code-1],0);
    assert(!g.observe(point(20,0,code)).id);
    g.observe(point(60));
    Decision d=g.observe(point(85,0,code));
    assert(!d.action);
  }
  GestureEngine yes;
  for(int i=0;i<5;i++)yes.observe(point(i*45,10000+4000*i));
  check(yes.observe(point(225,30000,2)),"flick_lr",1);
  GestureEngine t;
  check(t.observe(point(0,0,0,16)),"touch",0);
  assert(t.observe(point(30,0,0,512)).pending);
  assert(!t.tick(409).id);
  check(t.tick(410),"tap",7);
  assert(!t.tick(411).id);
  t.observe(point(900));
  t.observe(point(901,0,0,512));
  t.observe(point(932));
  assert(!t.observe(point(940,0,0,512)).id);
  t.observe(point(955));
  check(t.observe(point(1090,0,0,512)),"double_tap",8);
  assert(!t.tick(1600).id);
  check(t.observe(point(1800,0,0,16384)),"double_tap",8);
  GestureEngine g;
  g.observe(point(0));check(g.observe(point(100)),"approach",9);
  for(int n=2;n<10;n++)assert(!g.observe(point(n*100)).id);
  check(g.observe(point(950)),"hover",10);
  Observation moving=point(1000,40000);moving.progress=true;
  g.observe(moving);assert(g.dx==20);
  g.observe(point(1020,0,0,0,false));g.observe(point(1050,40000));assert(!g.dx);
  assert(!g.observe(point(1100,32000,2)).action);
  g.tick(1450);assert(!g.following());
  GestureEngine s;
  for(int i=0;i<5;i++)s.observe(point(i*50,20000+3500*i));
  Decision conflict=s.observe(point(250,38000,3));
  assert(!strcmp(conflict.reason,"opposite_path") && !conflict.action);
  Observation bad=point(1000,2000,2);bad.clipped=true;
  Decision clipped=s.observe(bad);
  check(clipped,"flick_lr",0);
  if(GESTURE_SCOPE_HID){
  assert(!strcmp(clipped.reason,"clipping") && !strcmp(clipped.decision,"quality_blocked"));
  s.observe(point(1050));
  Decision recovering=s.observe(point(1100,1000,3));
  check(recovering,"flick_rl",0); assert(!strcmp(recovering.reason,"recovering"));
  for(int i=0;i<5;i++)s.observe(point(1450+i*40,10000+i*4000));
  check(s.observe(point(1650,30000,2)),"flick_lr",1);
  }
  GestureEngine rescue;
  for(int i=0;i<5;i++)rescue.observe(point(i*45,10000+4000*i));
  Decision guess=rescue.observe(point(225,30000,1));
  check(guess,GESTURE_SCOPE_HID?"garbage":"flick_lr",0);
  assert(!strcmp(guess.decision,GESTURE_SCOPE_HID?"ignored_garbage":"path_candidate"));
  GestureEngine saturated;
  for(int i=0;i<6;i++){
    Observation o=point(i*45,10000+4000*i,i==5?2:0);
    o.clipped=true;
    Decision v=saturated.observe(o);
    if(i==5)check(v,"flick_lr",GESTURE_SCOPE_HID?0:1);
  }
  GestureEngine noPosition;
  Decision candidate=noPosition.observe(point(100,0,5,0,false));
  check(candidate,"flick_ud",0);
  assert(!strcmp(candidate.decision,GESTURE_SCOPE_HID?"conflict":"chip_only"));
  GestureEngine rolling;
  for(int i=0;i<=10;i++)rolling.observe(point(i*50,10000));
  for(int i=1;i<=4;i++)rolling.observe(point(500+i*40,10000+4000*i));
  check(rolling.observe(point(700,30000,2)),"flick_lr",1);
  GestureEngine paused;
  Observation off=point(100,0,0,512);off.running=false;
  Decision pause=paused.observe(off);check(pause,"tap",0);
  assert(!strcmp(pause.reason,"dsp_off") && !paused.tick(500).id);
  GestureEngine jitter;
  for(int i=0;i<500;i++)jitter.observe(point(i*5,10000+i%3));
  assert(!jitter.observe(point(2500,10000,2)).action);
  GestureEngine q;
  q.observe(point(0,0,0,512));bad.running=false;
  check(q.observe(bad),"flick_lr",0);assert(!q.tick(2000).id);
  GestureEngine m;
  for(int i=0;i<4;i++)m.observe(point(i*50,20000+3500*i,0,3));
  Decision multiple=m.observe(point(200,34000,0,3));
  if(Tune::multi)check(multiple,"multi_lr",11);else assert(!multiple.action);
  GestureEngine a;
  for(int i=0;i<5;i++)a.observe(point(i*50,44000-3500*i));
  a.observe(point(230,0,0,0,false));
  Decision alt=a.observe(point(450,0,0,0,false));
  if(Tune::fallback)check(alt,"flick_rl",2);else assert(!alt.action);
}
