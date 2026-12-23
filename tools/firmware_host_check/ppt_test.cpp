#include "GestureEngine.h"
#include <cassert>
#include <cmath>
#include <initializer_list>
#include <cstring>
Observation sample(uint32_t t, uint8_t raw=0, bool clipped=false){
  return Observation{t,raw,0,false,true,clipped,false,0,0,0,false,{}};
}
int main(){
  for(int sign : {-1,1}){
    GestureEngine loop;
    int hits=0;
    for(int i=0;i<=20;i++){
      auto f=sample(i*50);
      f.sdValid=true;
      float angle=sign*i*0.314159f;
      f.sd[0]=100-30*sin(angle);
      f.sd[2]=100+30*sin(angle);
      f.sd[1]=100-30*cos(angle);
      f.sd[3]=100+30*cos(angle);
      f.sd[4]=150;
      auto result=loop.observe(f);
      if(result.id){
        assert(!result.action && !strcmp(result.id,sign<0?"circle_cw":"circle_ccw"));
        ++hits;
      }
    }
    assert(hits==1);
  }
  for(int presses=1;presses<=2;presses++){
    GestureEngine clicks;
    for(int i=0;i<=17;i++){
      auto f=sample(1000+i*50);
      f.sdValid=f.valid=true;
      bool down=i==1 || (presses==2 && i==6);
      f.z=down?0:12000;
      f.sd[1]=down?250:70;
      f.sd[4]=down?550:210;
      f.sd[3]=down?950:280;
      auto delayed=clicks.tick(f.now);
      auto result=clicks.observe(f);
      assert(!result.action && !delayed.action);
      if(i==16 && presses==1)assert(delayed.id && !strcmp(delayed.id,"tap"));
      else assert(!delayed.id);
      if(i==7 && presses==2)assert(result.id && !strcmp(result.id,"double_tap"));
      else assert(!result.id);
    }
  }
  // A weak first pulse misses the east threshold. A stronger second pulse
  // must pair with it without a second delayed single-click event.
  for(int scenario=0;scenario<4;scenario++){
    GestureEngine clicks;
    int singles=0,doubles=0;
    for(int i=0;i<30;i++){
      auto f=sample(1000+i*50);
      f.sdValid=f.valid=true;
      const bool weak=i==2 || i==3;
      const bool strong=scenario==1 && (i==10 || i==11);
      f.z=strong?1000:weak?8100:22000;
      f.x=scenario==2 && i>=4?43000:30000;
      f.y=14000;
      f.clipped=scenario==3 && i==3;
      f.sd[1]=weak?270:strong?390:50;
      f.sd[3]=weak?236:strong?500:60;
      f.sd[4]=weak?136:strong?250:65;
      for(auto result:{clicks.tick(f.now),clicks.observe(f)}){
        if(result.id && !strcmp(result.id,"tap"))++singles;
        if(result.id && !strcmp(result.id,"double_tap"))++doubles;
      }
    }
    assert(singles==(scenario==0));
    assert(doubles==(scenario==1));
  }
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
