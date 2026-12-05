"""Render a bounded list of vector primitives, never source code or text."""
from math import atan2, cos, sin
from PIL import Image, ImageDraw
from app.core.motion_policy import drawing_valid

COLORS = {"blue":(95,182,252), "teal":(81,225,193), "gold":(255,208,123),
          "orange":(253,145,111), "light":(250,249,249), "muted":(100,128,168),
          "violet":(180,163,255)}
BG=(16,26,43)

def draw_illustration(w:int,h:int,shapes:list,progress:float)->Image.Image:
    if not drawing_valid(shapes): raise ValueError("Dessin non valide.")
    im=Image.new("RGB",(w,h),BG)
    draw=ImageDraw.Draw(im)
    line=max(2,min(w,h)//75)
    zoom=0.95+0.05*min(1,progress*2)
    for i,v in enumerate(shapes):
        x1,y1,x2,y2=tuple(scale*(.5+(v[k]/100-.5)*zoom*.92) for k,scale in
                           (("x1",w),("y1",h),("x2",w),("y2",h)))
        kind=v["shape"]
        f=max(0,min(1,progress*5+.25-i/len(shapes)*1.2))
        if not f: continue
        col=tuple(int(a+(b-a)*f) for a,b in zip(BG,COLORS[v["color"]]))
        box=(x1,y1,x2,y2)
        if kind in {"circle","ellipse","ring"}:
            if kind=="circle":
                r=min(x2-x1,y2-y1)/2; cx=(x1+x2)/2;cy=(y1+y2)/2
                box=(cx-r,cy-r,cx+r,cy+r)
            draw.ellipse(box,fill=None if kind=="ring" else col,outline=col,width=line)
        elif kind=="rect":
            draw.rounded_rectangle(box,radius=line*2,fill=col)
        elif kind=="triangle":
            draw.polygon([((x1+x2)/2,y1),(x2,y2),(x1,y2)],fill=col)
        else:
            draw.line(box,fill=col,width=line)
            if kind=="arrow":
                a=atan2(y2-y1,x2-x1);k=line*3
                draw.polygon([(x2,y2),(x2-k*cos(a-.6),y2-k*sin(a-.6)),
                              (x2-k*cos(a+.6),y2-k*sin(a+.6))],fill=col)
    return im
