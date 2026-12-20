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
  check(s.observe(bad),"blocked",0);
  GestureEngine q;
  q.observe(point(0,0,0,512));bad.running=false;
  check(q.observe(bad),"blocked",0);assert(!q.tick(2000).id);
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
