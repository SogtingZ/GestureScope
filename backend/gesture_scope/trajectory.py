"""Independent geometric hints. Never modify sensor events, HID or trial scoring."""
from collections import deque
from math import atan2, hypot, pi


class Trajectory:
    def __init__(self):
        self.points = deque(maxlen=48)
        self.last = None

    def observe(self, f, host_ms):
        if f.get("type") != "sample":
            return None
        xyz = f.get("xyz")
        if not f.get("position_valid") or not isinstance(xyz, list) or len(xyz)!=3 or not all(isinstance(x,(int,float)) and 0<=x<=65535 for x in xyz):
            self.points.clear()
            self.last = None
            return None
        points=self.points
        # Device times avoid false speed spikes when USB packets arrive in batches.
        now = f.get("t_ms")
        if not isinstance(now,(int,float)):
            now=host_ms
        if points and (points[-1][4]!=f.get("boot_id") or not 0 < now-points[-1][0] <= 180):
            points.clear()
            self.last=None
        points.append((now,xyz[0],xyz[1],host_ms,f.get("boot_id"),f.get("seq")))
        while now-points[0][0]>1800:
            points.popleft()
        if len(points)<5:
            return None
        def result(name, pts):
            return {"class":name,"start_ms":pts[0][3],"end_ms":host_ms,"start_seq":pts[0][5],
                    "end_seq":f.get("seq"),"samples":len(pts),"duration_ms":now-pts[0][0]}
        # Look for a nearly closed path with consistent signed rotation.
        if len(points)>=12:
            for skip in range(0,len(points)-11,2):
                track=list(points)[skip:]
                if now-track[0][0]<400:
                    break
                xs,ys=zip(*[(p[1],p[2]) for p in track])
                w,h=max(xs)-min(xs),max(ys)-min(ys)
                if min(w,h)<6500 or max(w,h)>2*min(w,h) or hypot(xs[-1]-xs[0],ys[-1]-ys[0])>0.32*min(w,h):
                    continue
                cx,cy=(max(xs)+min(xs))/2,(max(ys)+min(ys))/2
                angles=[atan2(y-cy,x-cx) for x,y in zip(xs,ys)]
                turns=[(b-a+pi)%(2*pi)-pi for a,b in zip(angles,angles[1:])]
                if abs(sum(turns))>1.65*pi and abs(sum(turns))>0.8*sum(map(abs,turns)):
                    hint=result("circle_ccw" if sum(turns)>0 else "circle_cw",track)
                    points.clear()
                    self.last=None
                    return hint
        track=[p for p in points if now-p[0]<=650]
        if len(track)<5 or now-track[0][0]<150:
            return None
        dx,dy=track[-1][1]-track[0][1],track[-1][2]-track[0][2]
        path=sum(hypot(b[1]-a[1],b[2]-a[2]) for a,b in zip(track,track[1:]))
        major,minor=max(abs(dx),abs(dy)),min(abs(dx),abs(dy))
        if major<12000 or major<2.5*minor or major<0.84*path:
            return None
        name=("flick_lr" if dx>0 else "flick_rl") if abs(dx)>abs(dy) else ("flick_du" if dy>0 else "flick_ud")
        if self.last and now-self.last[1]<700:
            return None
        self.last=(name,now)
        return result(name,track)
