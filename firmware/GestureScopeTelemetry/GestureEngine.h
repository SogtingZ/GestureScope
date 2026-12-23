#pragma once
#include "Tuning.h"

// Independent of Arduino so that recorded or synthetic samples can drive the same logic.
struct Observation {
  uint32_t now;
  uint8_t raw;
  uint16_t touch;
  bool valid, running, clipped, progress;
  int x, y, z;
  bool sdValid;
  float sd[5];
};

struct Decision {
  const char *id;            // semantic result, independent of the chip's raw code
  const char *decision;
  const char *reason;
  uint8_t action;
  bool pending;
  Decision(const char *g=nullptr, const char *d="", const char *r="", uint8_t a=0, bool p=false)
    : id(g), decision(d), reason(r), action(a), pending(p) {}
};

class GestureEngine {
  uint8_t lastRaw=0, waitingPad=0, pendingSwipe=0;
  uint16_t lastTouch=0;
  uint32_t lastAction=0, tapTime=0, lastPoint=0, firstPoint=0, holdStart=0, swipeStart=0;
  uint32_t multiStart=0, lastTapResult=0, lastMotion=0;
  bool recovering=false;
  uint32_t lastBad=0;
  bool acted=false, hadTap=false, tracking=false, arrived=false, held=false;
  bool lost=false, overlap=false, multiDone=false, motionAllowed=false, holdReady=false;
  int hx=0,hy=0,hz=0,sx=0,sy=0,px=0,py=0,mouseX=0,mouseY=0;
  int path=0;
  bool pptLatched=false;
  uint8_t pptPending=0;
  uint32_t pptPendingAt=0,pptRestSince=0;
  int pptRestX=0,pptRestY=0;
  struct ElectrodePoint {uint32_t t;float x,y,w,e,s,n;};
  ElectrodePoint electrodeHistory[128];
  unsigned electrodeHead=0,electrodeCount=0;
  uint32_t lastElectrode=0;
  static float amplitude(float value){return value>0?value:0;}
  uint8_t electrodeStroke(const Observation &f){
    if(!Tune::electrodeFallback || !f.sdValid || !f.running){
      electrodeCount=0;return 0;
    }
    if(electrodeCount && f.now-lastElectrode>Tune::maxGapMs)electrodeCount=0;
    if(!electrodeCount)electrodeHead=0;
    const float s=amplitude(f.sd[0]),w=amplitude(f.sd[1]),n=amplitude(f.sd[2]),e=amplitude(f.sd[3]);
    const float x=(e-w)/(e+w+1.0f),y=(n-s)/(n+s+1.0f);
    while(electrodeCount && (electrodeCount==128 || f.now-electrodeHistory[electrodeHead].t>650)){
      electrodeHead=(electrodeHead+1)%128;--electrodeCount;
    }
    electrodeHistory[(electrodeHead+electrodeCount)%128]={f.now,x,y,w,e,s,n};
    ++electrodeCount;lastElectrode=f.now;
    if(electrodeCount<5)return 0;
    // Search an actual crossing. Both opposing electrodes must respond; a dead channel
    // or a common-mode increase cannot be turned into a coordinate or a swipe.
    for(unsigned start=0;start+4<electrodeCount;start++){
      const auto &a=electrodeHistory[(electrodeHead+start)%128];
      if(f.now-a.t<100)continue;
      if(f.now-a.t>650)continue;
      const float dx=x-a.x,dy=y-a.y;
      float ax=dx<0?-dx:dx,ay=dy<0?-dy:dy;
      bool horizontal=ax>ay;
      float first=horizontal?a.x:a.y,last=horizontal?x:y;
      if(!((first<-Tune::electrodeCross && last>Tune::electrodeCross)||
           (first>Tune::electrodeCross && last<-Tune::electrodeCross)))continue;
      if(horizontal? ax<1.6f*ay:ay<1.6f*ax)continue;
      float peak1=0,peak2=0,pathTotal=0,prev=first;
      for(unsigned j=start;j<electrodeCount;j++){
        const auto &p=electrodeHistory[(electrodeHead+j)%128];
        float q=horizontal?p.x:p.y;
        float delta=q-prev;pathTotal+=delta<0?-delta:delta;prev=q;
        float u=horizontal?p.w:p.s,v=horizontal?p.e:p.n;
        if(u>peak1)peak1=u;
        if(v>peak2)peak2=v;
      }
      if(peak1<Tune::electrodeMin || peak2<Tune::electrodeMin ||
         (horizontal?ax:ay)<0.7f*pathTotal)continue;
      return horizontal?(dx>0?2:3):(dy>0?4:5);
    }
    return 0;
  }
  // Compare baseline-subtracted time centroids. Unequal channel gains
  // cancel in each centroid, so a physical crossing need not cross zero.
  uint8_t horizontalTiming(uint32_t now) const {
    unsigned start=0;
    auto point=[&](unsigned j)->const ElectrodePoint&{
      return electrodeHistory[(electrodeHead+j)%128];
    };
    while(start<electrodeCount && now-point(start).t>400)++start;
    if(electrodeCount-start<5 || now-point(start).t<100)return 0;
    float low[4]={},high[4]={},mass[2]={},moment[2]={};
    for(unsigned j=start;j<electrodeCount;j++){
      const auto &p=point(j);
      const float v[]={p.w,p.e,p.s,p.n};
      for(int i=0;i<4;i++){
        if(j==start || v[i]<low[i])low[i]=v[i];
        if(j==start || v[i]>high[i])high[i]=v[i];
      }
    }
    float w=high[0]-low[0],e=high[1]-low[1];
    if(w<30 || e<30)return 0;
    // Two strong vertical channels make the axis ambiguous.
    float weaker=(w<e?w:e);
    if(high[2]-low[2]>0.5f*weaker && high[3]-low[3]>0.5f*weaker)return 0;
    for(unsigned j=start;j<electrodeCount;j++){
      const auto &p=point(j);
      const float v[]={p.w,p.e};
      for(int i=0;i<2;i++){
        float weight=v[i]-low[i];
        mass[i]+=weight;moment[i]+=weight*(now-p.t);
      }
    }
    if(mass[0]<1.25f*w || mass[1]<1.25f*e)return 0;
    float delayMs=moment[0]/mass[0]-moment[1]/mass[1];
    return delayMs>=10?2:delayMs<=-10?3:0;
  }
  static bool pptDirection(uint8_t raw){
    return raw==2||raw==3||(Tune::pptVertical&&(raw==4||raw==5));
  }
  static uint8_t logicalPptDirection(uint8_t raw){
    if(Tune::pptSwapAxes){if(raw==2)raw=4;else if(raw==3)raw=5;else if(raw==4)raw=2;else if(raw==5)raw=3;}
    if(Tune::pptInvertX && (raw==2||raw==3))raw=raw==2?3:2;
    if(Tune::pptInvertY && (raw==4||raw==5))raw=raw==4?5:4;
    return raw;
  }
  static uint8_t pptAction(uint8_t raw){return raw==2||raw==5 ? 1:2;}
  Decision page(uint8_t raw,const char *reason,uint32_t now){
    if(!pptDirection(raw))return Decision(direction(raw),"conflict","mode_filter");
    if(acted && now-lastAction<Tune::pptCooldownMs)
      return Decision(direction(raw),"cooldown_blocked","action_spacing");
    pptLatched=true;acted=true;lastAction=now;pptRestSince=now;pptRestX=px;pptRestY=py;
    pptPending=0;count=0; tracking=false; electrodeCount=0;
    raw=logicalPptDirection(raw);
    return Decision(direction(raw),"recognized",reason,pptAction(raw));
  }
  // Sliding history avoids erasing the start of a swipe at a fixed window boundary.
  struct Point {uint32_t time; int x,y;};
  static constexpr unsigned capacity=128;
  Point history[capacity];
  unsigned head=0,count=0;
  static int mag(int n) { return n<0?-n:n; }
  static int bounded(int n) {
    return n>Tune::maxStep?Tune::maxStep:n< -Tune::maxStep?-Tune::maxStep:n;
  }
  static const char* direction(uint8_t raw) {
    switch(raw){
      case 2:return "flick_lr"; case 3:return "flick_rl"; case 4:return "flick_du";
      case 5:return "flick_ud"; case 6:return "circle_cw"; case 7:return "circle_ccw";
      default:return "garbage";
    }
  }
  Decision allow(const char *id, uint8_t action, const char *reason, uint32_t now) {
    if((Tune::mode==1 && action>2) || (Tune::mode==2 && (action<=4 || action>8)))
      return Decision(id,"conflict","mode_filter");
    if(acted && now-lastAction<Tune::cooldownMs)
      return Decision(id,"cooldown_blocked","action_spacing");
    acted=true; lastAction=now;
    return Decision(id,"recognized",reason,action);
  }
  void anchor(const Observation &f){
    hx=f.x;hy=f.y;hz=f.z;holdStart=f.now;holdReady=true;
  }
  void resetStroke(const Observation &f) {
    sx=px=f.x;sy=py=f.y;swipeStart=f.now;path=0;count=1;
    head=0;
    history[head]={f.now,f.x,f.y};
  }
  void appendPoint(const Observation &f) {
    while(count && (count==capacity || f.now-history[head].time>Tune::swipeMs)){
      unsigned next=(head+1)%capacity;
      if(count>1)path-=mag(history[next].x-history[head].x)+mag(history[next].y-history[head].y);
      head=next;
      --count;
    }
    if(!count){resetStroke(f);return;}
    sx=history[head].x; sy=history[head].y; swipeStart=history[head].time;
    path+=mag(f.x-px)+mag(f.y-py);
    px=f.x;py=f.y;
    history[(head+count)%capacity]={f.now,f.x,f.y};
    ++count;
  }
  static bool interior(int v){return v>128 && v<65407;}
  // A rejected symbol alone never turns a page. Require a recent, continuous
  // interior X segment and independent directional electrode timing.
  bool timedTravel(uint8_t code,uint32_t now) const {
    if(!tracking || count<2 || now-lastPoint>200)return false;
    int travel=0;
    for(unsigned j=0;j<count;j++){
      const auto &p=history[(head+count-1-j)%capacity];
      if(!interior(p.x) || now-p.time>400)break;
      if(!j)continue;
      const auto &next=history[(head+count-j)%capacity];
      travel+=mag(next.x-p.x);
      int dx=code==2?px-p.x:p.x-px;
      const int minimum=j==1?6000:4200;
      if(lastPoint-p.time>=35 && dx>=minimum && 10*dx>=8*travel && mag(py-p.y)*2<=dx)return true;
    }
    return false;
  }
  uint8_t recentSD=0;
  uint32_t sdTime=0;
  // Only corroborate an explicit chip flick. A pinned perpendicular
  // channel cannot contribute travel. Never infer motion on a pinned axis.
  bool shortStroke(uint8_t raw) const {
    const bool horizontal=raw<=3;
    int previous=0,other=0,total=0,cross=0;
    unsigned points=0;
    for(unsigned j=0;j<count;j++){
      const Point &p=history[(head+count-1-j)%capacity];
      if(lastPoint-p.time>420)break;
      int a=horizontal?p.x:p.y,b=horizontal?p.y:p.x;
      if(!interior(a))break;
      if(points){
        total+=mag(a-previous);
        cross+=mag(b-other);
      }
      previous=a;other=b;
      if(++points<4 || lastPoint-p.time<80)continue;
      int delta=(horizontal?px:py)-a;
      if(raw==3||raw==5)delta=-delta;
      if(delta>=7000 && delta>=2*cross && 10*delta>=8*total)return true;
    }
    return false;
  }
  uint8_t stroke() const {
    if(Tune::mode==1){
      for(unsigned j=0;j<count;j++){
        const auto &p=history[(head+j)%capacity];
        if(!interior(p.x)||!interior(p.y))return 0;
      }
    }
    const int x=px-sx, y=py-sy;
    const int ax=mag(x),ay=mag(y), major=ax>ay?ax:ay, minor=ax>ay?ay:ax;
    const uint32_t span=lastPoint-swipeStart;
    if(count<5 || span<110 || span>Tune::swipeMs || major<(Tune::mode==1?Tune::pptTravel:Tune::swipeTravel) ||
       major<3*minor || 100LL*major<76LL*path)return 0;
    return ax>ay?(x>0?2:3):(y>0?4:5);
  }
  void leave(){
    tracking=arrived=held=holdReady=overlap=multiDone=motionAllowed=false;
    count=0;pendingSwipe=0;
  }
  // Preview only. Keep these histories separate from keyboard motion evidence.
  struct LoopPoint { uint32_t time; float x,y; };
  LoopPoint loop[48];
  int loopSize=0;
  bool pressing=false, armed=false, previewPending=false;
  uint32_t downAt=0, releasedAt=0, lastPreviewFrame=0;
  float peak=0;
  uint32_t aboveAt=0;
  int depth=0, pressX=0, pressY=0;
  bool steadyPress=false;
  static constexpr uint32_t previewDoubleMs=660;

  // Independent Z pulse history. Never consume a frame before the existing
  // direction, loop and touch classifiers have made their decision.
  struct DepthPulse {
    uint32_t highAt=0, start=0;
    int low=0, x=0, y=0, entryX=0, entryY=0;
    float center=0;
    bool active=false;

    bool update(const Observation &f){
      if(!f.valid || !f.sdValid || f.touch || f.raw || f.clipped || !f.running){
        active=false;
        highAt=0;
        return false;
      }
      if(!active){
        if(f.z>=17000)highAt=f.now;
        if(!highAt || f.now-highAt>230 || f.z>10500 || f.sd[4]<100 ||
           f.sd[1]+f.sd[3]<320 || f.sd[1]<90 || f.sd[3]<90)return false;
        active=true;
        start=f.now;
        highAt=0;
        low=f.z;
        entryX=x=f.x;
        entryY=y=f.y;
        center=f.sd[4];
        return false;
      }
      if(mag(f.x-entryX)>6000 || mag(f.y-entryY)>14000){
        active=false;
        return false;
      }
      if(f.z<low){
        low=f.z;
        x=f.x;
        y=f.y;
      }
      if(f.sd[4]>center)center=f.sd[4];
      if(f.now-start>450){active=false;return false;}
      if(f.z-low<6000 || f.sd[4]>center*0.82f)return false;
      active=false;
      if(f.z>=17000)highAt=f.now;
      return f.now-start>=35 && low<9500 && mag(f.x-x)<3200 && mag(f.y-y)<9000;
    }
  } pulse;
  bool depthPending=false, paired=false;
  uint32_t depthAt=0;

  uint8_t circlePreview(const Observation &f){
    const float *sd=f.sd;
    const float horizontal=sd[3]+sd[1], vertical=sd[2]+sd[0];
    if(horizontal<60 || vertical<45 || sd[4]<20){
      loopSize=0;
      return 0;
    }
    if(loopSize && f.now-loop[loopSize-1].time<35)return 0;
    if(loopSize==48){
      for(int i=1;i<48;i++)loop[i-1]=loop[i];
      --loopSize;
    }
    // Normalize opposite pairs so hand height has less influence on rotation.
    LoopPoint end={f.now,(sd[3]-sd[1])/horizontal,(sd[2]-sd[0])/vertical};
    loop[loopSize++]=end;
    float left=end.x,right=end.x,bottom=end.y,top=end.y,area=0,travel=0;
    for(int i=loopSize-2;i>=0;i--){
      const LoopPoint &a=loop[i], &b=loop[i+1];
      const uint32_t age=f.now-a.time;
      if(age>1700)break;
      if(a.x<left)left=a.x;
      if(a.x>right)right=a.x;
      if(a.y<bottom)bottom=a.y;
      if(a.y>top)top=a.y;
      const float dx=a.x-end.x,dy=a.y-end.y;
      const float cross=dx*(b.y-end.y)-dy*(b.x-end.x);
      area+=cross;
      travel+=cross<0?-cross:cross;
      const float w=right-left,h=top-bottom;
      if(age<560 || w<0.14f || h<0.18f || dx*dx/(w*w)+dy*dy/(h*h)>0.10f)continue;
      const float size=area<0?-area:area;
      if(size>1.12f*w*h && size>0.84f*travel){
        loopSize=0;
        return area<0?6:7;
      }
    }
    return 0;
  }

  Decision preview(const Observation &f){
    if(f.now-lastPreviewFrame>Tune::maxGapMs || !f.sdValid || f.touch || f.raw==6 || f.raw==7){
      loopSize=0;
      aboveAt=0;
      pressing=armed=previewPending=false;
    }
    lastPreviewFrame=f.now;
    if(!f.sdValid || f.touch || f.raw==6 || f.raw==7)return Decision();
    const float center=f.sd[4];
    if(f.valid && armed && f.z<8500 && center>135 && f.sd[3]>255 &&
       f.sd[1]>145 && aboveAt && (f.now-aboveAt<220 || (center>400 && f.z<1800))){
      armed=false;
      pressing=true;
      downAt=f.now;
      peak=center;
      depth=f.z;
      pressX=f.x;
      pressY=f.y;
      steadyPress=true;
      loopSize=0;
    }
    if(f.raw>=1 && f.raw<=5 && !pressing)previewPending=false;
    if(pressing){
      if(f.valid && f.z<depth)depth=f.z;
      if(center>peak)peak=center;
      if(f.valid && (mag(f.x-pressX)>3800 || mag(f.y-pressY)>9500))steadyPress=false;
      // A slow release is common on the cover. Limit the extension to a stationary press.
      if(f.now-downAt>(steadyPress?520u:280u))pressing=false;
      else if(center<peak*0.70f && (!f.valid || f.z>depth+4800)){
        pressing=false;
        armed=false;
        if(f.now-downAt<35 || !f.valid || mag(f.x-pressX)>3800)return Decision();
        if(previewPending && !paired && f.now-releasedAt>=Tune::tapDebounceMs){
          previewPending=false;
          return Decision("double_tap","recognized","sd_double");
        }
        releasedAt=f.now;
        previewPending=true;
        return Decision(nullptr,"","",0,true);
      }
      return Decision();
    }
    if(!f.valid || f.z>9500 || (center<300 && f.z>5000 && f.sd[3]<240)){
      aboveAt=f.now;
      armed=true;
    }
    if(!previewPending){
      uint8_t rotation=circlePreview(f);
      if(rotation)return Decision(direction(rotation),"recognized","sd_loop");
    }
    return Decision();
  }

 public:
  int dx=0,dy=0;
  bool following() const { return held && Tune::pointer && Tune::mode!=1; }
  bool pendingClick() const { return waitingPad!=0 || (previewPending && !paired) || depthPending; }
  // Called even when the chip sends no new frame. No delay() in the click timer.
  Decision tick(uint32_t now) {
    if(tracking && now-lastPoint>=Tune::leaveMs)leave();
    if(now-lastPreviewFrame>Tune::maxGapMs)previewPending=depthPending=paired=false;
    if(previewPending && now-releasedAt>=previewDoubleMs){
      previewPending=false;
      if(!paired)return Decision("tap","recognized","sd_tap");
      paired=false;
    }
    if(depthPending && now-depthAt>=previewDoubleMs){
      depthPending=false;
      return Decision("tap","recognized","z_tap");
    }
    if(waitingPad && now-tapTime>=Tune::doubleMs){
      waitingPad=0;hadTap=true;lastTapResult=now;
      return allow("tap",7,"tap_confirmed",now);
    }
    return Decision();
  }
  Decision observe(const Observation &f) {
    if(Tune::mode!=1)return classify(f);
    if(f.now-lastPreviewFrame>Tune::maxGapMs){
      pulse=DepthPulse();
      depthPending=paired=false;
    }
    const bool released=pulse.update(f);
    Decision primary=classify(f);
    if(!previewPending)paired=false;
    if(primary.id || recovering || f.touch || (f.raw>=2 && f.raw<=7)){
      pulse=DepthPulse();
      depthPending=false;
      return primary;
    }
    if(primary.pending)pulse=DepthPulse();
    if(!primary.pending && (!released || pressing))return primary;

    // Preserve the original pending window used by loop recognition. Only
    // suppress its delayed click when the two detectors have already paired.
    if(depthPending){
      depthPending=false;
      if(f.now-depthAt>=Tune::tapDebounceMs){
        paired=primary.pending;
        return Decision("double_tap","recognized","z_double");
      }
    }
    if(primary.pending){
      paired=false;
      return primary;
    }
    if(previewPending){
      if(paired || f.now-releasedAt<Tune::tapDebounceMs)return primary;
      paired=true;
      return Decision("double_tap","recognized","z_double");
    }
    depthAt=f.now;
    depthPending=true;
    return Decision(nullptr,"","",0,true);
  }

 private:
  Decision classify(const Observation &f) {
    dx=dy=0;
    const uint32_t now=f.now;
    const bool newGesture=f.raw && f.raw!=lastRaw;
    const uint16_t edge=f.touch & ~lastTouch;
    const uint8_t taps=(edge>>5)&31, doubles=(edge>>10)&31, contact=f.touch&31;
    lastRaw=f.raw;lastTouch=f.touch;
    const uint8_t electrode=electrodeStroke(f);
    const bool good=f.running && !((GESTURE_SCOPE_HID || Tune::rejectClipping) && f.clipped);
    if(!good){recovering=true;lastBad=now;}
    if(recovering && now-lastBad>=Tune::recoveryMs)recovering=false;
    if(!good || recovering){
      loopSize=0;
      aboveAt=0;
      pressing=armed=previewPending=false;
      bool cancelled=waitingPad!=0;
      waitingPad=0; leave();
      // Preserve what the chip reported. Quality controls output, never the raw label.
      electrodeCount=0;pptPending=0;recentSD=0;
      if(cancelled || newGesture || edge){
        const char *candidate=doubles?"double_tap":taps?"tap":
          newGesture?(f.raw<=7?direction(f.raw):"unknown"):(edge&31)?"touch":"tap_cancelled";
        return Decision(candidate,"quality_blocked",!f.running?"dsp_off":f.clipped?"clipping":"recovering");
      }
      return Decision();
    }
    if(tracking && now-lastPoint>=Tune::leaveMs)leave();
    if(Tune::mode==1 && pptLatched){
      bool moving=f.raw||f.progress||(f.valid&&(mag(f.x-pptRestX)>1800||mag(f.y-pptRestY)>1800));
      if(moving){pptRestSince=now;pptRestX=f.x;pptRestY=f.y;}
      if(!moving && now-lastAction>=Tune::pptCooldownMs && now-pptRestSince>=Tune::pptRearmMs){
        pptLatched=false;count=0;tracking=false;electrodeCount=0;
      }
    }
    const bool gap=lost || !tracking || now-lastPoint>Tune::maxGapMs;
    const bool multiple=contact && (contact & (contact-1));
    if(!multiple || !f.valid || gap)overlap=false;
    if(multiple && f.valid && !overlap){overlap=true;multiStart=now;}
    const bool newEntry=f.valid && !tracking;
    if(f.valid){
      lost=false;
      if(gap){
        if(!arrived)firstPoint=now;
        resetStroke(f);anchor(f);
        mouseX=f.x;mouseY=f.y;
        motionAllowed=!f.raw && !f.touch && !f.progress && !waitingPad;
      } else {
        appendPoint(f);
      }
      tracking=true;lastPoint=now;
      if(newEntry)multiDone=false;
      pendingSwipe=0;
    } else {
      lost=true;holdReady=false;
      if(Tune::fallback && motionAllowed && !following() && !f.progress && !f.raw && !f.touch && !gap)
        pendingSwipe=stroke();
    }
    if(f.raw || f.touch || waitingPad){
      pendingSwipe=0;motionAllowed=false;
    }
    // During pointer tracking a moving hand can set bit 31. Keep the pointer responsive.
    const bool busy=f.raw || f.touch || waitingPad || (f.progress && !following());
    if(busy) {
      holdReady=false;mouseX=f.x;mouseY=f.y;lastMotion=now;
    }
    // Chip Double Tap has priority over Tap and over contact level.
    if(Tune::mode!=1 && (doubles || taps)){
      if(hadTap && now-lastTapResult<Tune::doubleMs && doubles && !waitingPad)
        return Decision("double_tap","same_state","late_double");
      if(doubles || (waitingPad && (waitingPad&taps) && now-tapTime>=Tune::tapDebounceMs)){
        waitingPad=0;hadTap=true;lastTapResult=now;
        return allow("double_tap",8,doubles?"chip_double":"two_taps",now);
      }
      if(!waitingPad){
        waitingPad=taps;tapTime=now;
        return Decision(nullptr,"","",0,true);
      }
      return Decision();
    }
    const uint8_t geometric = tracking && now-lastPoint<=Tune::maxGapMs ? stroke() : 0;
    if(Tune::mode==1){
      Decision extra=preview(f);
      if(extra.id || extra.pending)return extra;
      if(f.touch || (f.raw>=6 && f.raw<=7)){
        recentSD=pptPending=electrodeCount=count=0;tracking=false;
        if(doubles||taps)return Decision(doubles?"double_tap":"tap","recognized","ppt_preview");
        if(newGesture && f.raw>=6)return Decision(direction(f.raw),"recognized","ppt_preview");
        return Decision();
      }
      if(pptLatched){recentSD=0;return Decision();}
      if(electrode){recentSD=electrode;sdTime=now;}
      if(now-sdTime>180)recentSD=0;
      // A pure geometric swing at the chip's coordinate limits can look like repeated swipes.
      // Require independent SD evidence for a path-only turn and wait for hand exit.
      if(f.valid && geometric && electrode==geometric && pptDirection(geometric)){
        pptPending=geometric;pptPendingAt=now;
      }
      if(geometric && electrode && geometric!=electrode)pptPending=0;
      if(newGesture){
        pptPending=0;
        if(f.raw==1){
          if(pptDirection(geometric) && electrode==geometric)return page(geometric,"ppt_path_recovery",now);
          uint8_t timed=horizontalTiming(now);
          if(timed && (!geometric || geometric==timed) &&
             (!recentSD || recentSD>=4 || recentSD==timed) && timedTravel(timed,now))
            return page(timed,"ppt_timed_recovery",now);
          return Decision("garbage","ignored_garbage","garbage_model");
        }
        if(!pptDirection(f.raw))return Decision(direction(f.raw),"conflict","mode_filter");
        if(f.raw<=3 && (!geometric || geometric==f.raw) &&
           (!recentSD || recentSD>=4) && horizontalTiming(now)==f.raw)
          return page(f.raw,"ppt_timing",now);
        if((geometric && geometric!=f.raw)||(recentSD && recentSD!=f.raw))
          return Decision(direction(f.raw),"conflict","opposite_path");
        if(geometric==f.raw)return page(f.raw,"ppt_confirmed",now);
        if(recentSD==f.raw && !f.clipped)return page(f.raw,"ppt_sd",now);
        if(tracking && now-lastPoint<=Tune::maxGapMs && shortStroke(f.raw))
          return page(f.raw,"ppt_short",now);
        if(Tune::pptChipFallback)return page(f.raw,"ppt_chip",now);
        return Decision(direction(f.raw),"conflict","missing_path");
      }
      if(pptPending && now-pptPendingAt>700)pptPending=0;
      if(!f.valid && !f.raw && !f.progress && pptPending && now-lastPoint>=150)
        return page(pptPending,"ppt_path",now);
      return Decision();
    }
    if(Tune::multi && !multiDone && !following() && !waitingPad && overlap && now-multiStart>=Tune::multiMs &&
       (geometric==2 || geometric==3) && (!f.raw || f.raw==geometric)){
      multiDone=true;
      return allow(geometric==2?"multi_lr":"multi_rl",geometric==2?11:12,"electrode_overlap",now);
    }
    if(newGesture){
      const char *id=direction(f.raw);
      if(f.raw==1){
        // Never reinterpret a chip rejection as an HID command.
        if(!GESTURE_SCOPE_HID && Tune::recoverSwipe && geometric && !following() &&
           !waitingPad && !contact && !multiDone && !f.progress && !f.touch &&
           (!acted || now-lastAction>=Tune::cooldownMs)){
          count=0; tracking=false; holdReady=false; arrived=false;
          return Decision(direction(geometric),"path_candidate","garbage_path");
        }
        if(!GESTURE_SCOPE_HID && electrode && !following() && !f.touch && !f.progress &&
           (!acted || now-lastAction>=Tune::cooldownMs)){
          electrodeCount=0;
          return Decision(direction(electrode),"path_candidate","electrode_path");
        }
        return Decision(id,"ignored_garbage","garbage_model");
      }
      if(f.raw<2 || f.raw>7)return Decision("unknown","unbound","unmapped_raw");
      if(following())return Decision(id,"conflict","pointer_active");
      if(waitingPad || contact || multiDone)return Decision(id,"conflict","touch_priority");
      if(Tune::directionGuard && f.raw<=5 && geometric && geometric!=f.raw)
        return Decision(id,"conflict","opposite_path");
      if(f.raw<=5 && !geometric && electrode==f.raw && !f.clipped){
        electrodeCount=0;return allow(id,f.raw-1,"electrode_confirmed",now);
      }
      if(Tune::requirePath && (f.raw<=5 ? geometric!=f.raw :
           (!tracking || count<5 || now-lastPoint>Tune::maxGapMs || path<Tune::swipeTravel)))
        return Decision(id,GESTURE_SCOPE_HID?"conflict":"chip_only","missing_path");
      return allow(id,f.raw-1,"chip",now);
    }
    if((edge&31) && !waitingPad)return Decision("touch","contact","no_click_on_contact");
    if(!f.valid){
      if(pendingSwipe && now-lastPoint>=Tune::fallbackWaitMs && !f.progress){
        uint8_t raw=pendingSwipe;pendingSwipe=0;motionAllowed=false;
        return allow(direction(raw),raw-1,"path_fallback",now);
      }
      return Decision();
    }
    if(busy)return Decision();
    if(!holdReady || mag(f.x-hx)>Tune::holdRadius || mag(f.y-hy)>Tune::holdRadius || mag(f.z-hz)>Tune::holdRadius)
      anchor(f);
    if(!arrived && now-firstPoint>=Tune::arriveMs){
      arrived=true;
      return Decision("approach","state","position_dwell",9);
    }
    if(arrived && !held && now-holdStart>=Tune::holdMs){
      held=true;mouseX=f.x;mouseY=f.y;lastMotion=now;
      return Decision("hover","state","stable_xyz",following()?10:0);
    }
    if(following() && !gap && now-lastMotion>=16){
      int x=f.x-mouseX,y=f.y-mouseY;
      dx=mag(x)>Tune::deadZone?bounded(x/Tune::countsPerPixel):0;
      dy=mag(y)>Tune::deadZone?bounded(-y/Tune::countsPerPixel):0;
      if(dx)mouseX=f.x;
      if(dy)mouseY=f.y;
      lastMotion=now;
    }
    return Decision();
  }
};
