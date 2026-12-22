#include "GestureEngine.h"
#include <cassert>
#include <cstring>
Observation sample(uint32_t t, uint8_t raw=0, bool clipped=false){
  return Observation{t,raw,0,false,true,clipped,false,0,0,0,false,{}};
}
int main(){
  GestureEngine e;
  auto first=e.observe(sample(0,2));
  assert(first.action==0 && !strcmp(first.reason,"missing_path"));
  assert(e.observe(sample(30,2)).action==0);
  assert(e.observe(sample(500,5)).action==0);
  e.observe(sample(900));
  assert(e.observe(sample(920,4)).action==0);
  GestureEngine c;
  auto clipped=c.observe(sample(0,2,true));
  assert(!clipped.action && !strcmp(clipped.reason,"clipping"));
  GestureEngine n;
  assert(n.observe(sample(0,1)).action==0);
  // Sensor reports no XYZ but both SD electrodes cross with a clean signal.
  GestureEngine sd;
  for(int i=0;i<6;i++){
    auto f=sample(30*i,i==5?1:0);
    f.sdValid=true;
    f.sd[0]=float(60-11*i);
    f.sd[2]=float(5+11*i);
    auto result=sd.observe(f);
    if(i==5)assert(result.action==0); // garbage needs independent XYZ evidence too
  }
  GestureEngine verified;
  for(int i=0;i<6;i++){
    auto f=sample(30*i,i==5?4:0);
    f.sdValid=true;f.sd[0]=float(60-11*i);f.sd[2]=float(5+11*i);
    auto result=verified.observe(f);
    if(i==5)assert(result.action==2 && !strcmp(result.reason,"ppt_sd"));
  }
  assert(!verified.observe(sample(180,4)).action);
  assert(!verified.observe(sample(1200,4)).action);
  GestureEngine bad;
  for(int i=0;i<6;i++){
    auto f=sample(30*i,i==5?1:0);
    f.sdValid=true;f.sd[0]=float(60-11*i);
    assert(!bad.observe(f).action);
  }

  GestureEngine rail,reverse,pinned;
  for(int i=0;i<4;i++){
    auto f=sample(30*i,i==3?2:0);
    f.valid=true;f.x=12000+i*3000;f.y=65533;
    assert(rail.observe(f).action==(i==3?1:0));
    f.x=40000-i*3000;
    assert(!reverse.observe(f).action);
    f.x=65533;
    assert(!pinned.observe(f).action);
  }
  auto tap=sample(180);tap.touch=32;
  auto t=rail.observe(tap);
  assert(!t.action && !strcmp(t.id,"tap"));
  auto circle=rail.observe(sample(240,6));
  assert(!circle.action && !strcmp(circle.id,"circle_cw"));

  for(int mode=0;mode<4;mode++){
    GestureEngine timing;
    float w[]={10,35,90,50,15,10,10};
    float e[]={30,55,110,190,125,40,30};
    for(int i=0;i<7;i++){
      auto f=sample(50*i,i==6?(mode==1?3:2):0);
      f.sdValid=true;f.sd[1]=w[i];f.sd[3]=mode==2?2*w[i]:e[i];
      if(mode==3){f.sd[0]=w[i];f.sd[2]=e[i];}
      auto result=timing.observe(f);
      assert(result.action==((mode==0 && i==6)?1:0));
    }
  }

  // Rejected chip symbol plus timed movement. Avoid pinned, contradictory,
  // single-point, clipped, stale and strong vertical signals.
  for(int mode=0;mode<10;mode++){
    GestureEngine g;
    float w[]={10,35,90,50,15,10,10};
    float e[]={30,55,110,190,125,40,30};
    for(int i=0;i<7;i++){
      auto f=sample(50*i,i==6?1:0,mode==5 && i==6);
      f.sdValid=true; f.sd[1]=mode==1?e[i]:w[i];f.sd[3]=mode==1?w[i]:e[i];
      f.valid=mode==6?i<2:i>=5;
      f.x=30000+(i-5)*(mode==1||mode==2?-7000:7000);f.y=65533;
      if(mode==8)f.x=30000+(i-5)*5000;
      if(mode==9)f.y=30000+(i-5)*6000;
      if(mode==3)f.x=65533;
      if(mode==4)f.valid=i==6;
      if(mode==7){f.sd[0]=w[i];f.sd[2]=e[i];}
      auto d=g.observe(f);
      if(i==6 && mode<2){
        assert(d.action==mode+1 && !strcmp(d.reason,"ppt_timed_recovery"));
      }else assert(!d.action);
    }
  }
}
