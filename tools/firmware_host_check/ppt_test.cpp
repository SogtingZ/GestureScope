#include "GestureEngine.h"
#include <cassert>
#include <cstring>
Observation sample(uint32_t t, uint8_t raw=0, bool clipped=false){
  return Observation{t,raw,0,false,true,clipped,false,0,0,0,false,{}};
}
int main(){
  GestureEngine e;
  auto first=e.observe(sample(0,2));
  assert(first.action==1 && !strcmp(first.reason,"ppt_chip"));
  assert(e.observe(sample(30,2)).action==0);
  assert(e.observe(sample(500,5)).action==0);
  e.observe(sample(900));
  assert(e.observe(sample(920,4)).action==2);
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
    if(i==5)assert(result.action==2 && !strcmp(result.reason,"ppt_sd_recovery"));
  }
  GestureEngine bad;
  for(int i=0;i<6;i++){
    auto f=sample(30*i,i==5?1:0);
    f.sdValid=true;f.sd[0]=float(60-11*i);
    assert(!bad.observe(f).action);
  }
}
