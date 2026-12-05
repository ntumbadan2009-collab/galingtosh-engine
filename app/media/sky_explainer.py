"""Qualitative comparison of sunlight paths; plain vector geometry, no loaded art."""
from math import hypot
from PIL import Image, ImageDraw

def draw_sky(width: int, height: int, progress: float, font) -> Image.Image:
    im = Image.new("RGB", (width, height), "#101a2b")
    draw = ImageDraw.Draw(im)
    portrait = width < height
    for i, (title, glow, from_x, to_x) in enumerate([
        ("SOLEIL HAUT / HIGH SUN", "#96d9ff", .48, .55),
        ("SOLEIL BAS / LOW SUN", "#ffae76", .08, .89),
    ]):
        x0, y0 = (0, i*height/2) if portrait else (i*width/2, 0)
        w, h = (width, height/2) if portrait else (width/2, height)
        p = min(w, h)*.07
        draw.rounded_rectangle((x0+p,y0+p,x0+w-p,y0+h-p),radius=int(p*.8),fill="#172642")
        draw.text((x0+w*.5,y0+h*.15),title,anchor="mm",font=font(max(12,int(p*.59)),True),fill=glow)
        x1, x2 = x0+w*(.10+.8*from_x), x0+w*(.10+.8*to_x)
        y1, y2 = y0+h*.40, y0+h*.80
        sun_y = y0+h*(.25 if i==0 else .36)
        sun_x = x1
        draw.rounded_rectangle((x0+w*.12,y1,x0+w*.88,y2),radius=max(3,int(p*.35)),fill="#28416a")
        draw.line((x0+w*.12,y2,x0+w*.88,y2),fill="#7f9daf",width=max(2,int(p*.12)))
        radius=min(w,h)*.033
        draw.ellipse((sun_x-radius,sun_y-radius,sun_x+radius,sun_y+radius),fill="#ffde8a")
        draw.line((x1,y1,x2,y2),fill="#546785",width=max(2,int(p*.13)))
        f=max(.05,min(1,progress*1.55))
        px,py=x1+(x2-x1)*f,y1+(y2-y1)*f
        draw.line((x1,y1,px,py),fill=glow,width=max(3,int(p*.18)))
        if hypot(px-x1,py-y1)>p*.3:
            r=p*.17; draw.ellipse((px-r,py-r,px+r,py+r),fill="#f8fbff")
    return im
