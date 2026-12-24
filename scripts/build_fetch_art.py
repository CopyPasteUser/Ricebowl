#!/usr/bin/env python3
"""Draw the four pictures of RiceBowl's terminal greeting (``ricebowl de fetch``).

Original RiceBowl artwork, drawn here from first principles with cairo: no network,
no input images, fixed seeds. MIT licence like the rest of the repository. It does not
reproduce any product's logo; the Phantom hat is an own drawing.

* ``win10.ans``     Cobalt: four glossy tiles
* ``meridian.ans``  porcelain bowl with rice, salmon, egg, nori and steam
* ``phantom.ans``   tilted top hat with a card and a star on torn red paper
* ``luna0-7.ans``   night hills under the moon, one file per moon phase (0 new, 4 full)

Each picture is drawn large, reduced to 2x2 dots per character cell and written as
quadrant blocks with two 24-bit colours per cell.

    python3 scripts/build_fetch_art.py      # needs python3-cairo and Pillow
"""
import math
import random
from pathlib import Path

import cairo
from PIL import Image

OUT = Path(__file__).resolve().parent.parent / "ricebowl/de/resources/fetch"
Q = {0:" ",1:"▘",2:"▝",3:"▀",4:"▖",5:"▌",6:"▞",7:"▛",8:"▗",9:"▚",10:"▐",11:"▜",12:"▄",13:"▙",14:"▟",15:"█"}
SX, SY = 12, 24          # px per dot (a dot is half a cell wide, half a cell high = 1:2)
def canvas(cols, rows):
    s = cairo.ImageSurface(cairo.FORMAT_ARGB32, cols*2*SX, rows*2*SY)
    c = cairo.Context(s); c.scale(2*SX, 2*SX)      # user unit = one cell width = half a cell height
    return s, c
def dots(s, cols, rows):
    im = Image.frombuffer("RGBa", (s.get_width(), s.get_height()), bytes(s.get_data()), "raw", "BGRa", s.get_stride(), 1)
    im = im.resize((cols*2, rows*2), Image.BOX).convert("RGBA")
    return im
def quant(im, cols, rows, thr=110):
    out=[]
    for y in range(rows):
        row=[]
        for x in range(cols):
            p=[im.getpixel((x*2+i%2, y*2+i//2)) for i in range(4)]
            on=[i for i in range(4) if p[i][3]>=thr]
            mean=lambda ids: tuple(round(sum(p[i][k] for i in ids)/len(ids)) for k in range(3))
            if not on: row.append((" ",None,None)); continue
            if len(on)<4: row.append((Q[sum(1<<i for i in on)],mean(on),None)); continue
            best=None
            for m in range(1,16):
                a=[i for i in range(4) if m>>i&1]; b=[i for i in range(4) if not m>>i&1]
                ca=mean(a); cb=mean(b) if b else ca
                e=sum((p[i][k]-(ca if i in a else cb)[k])**2 for i in range(4) for k in range(3))
                if m==15: e-=30   # prefer the plain full block when it is as good
                if best is None or e<best[0]: best=(e,m,ca,cb)
            _,m,ca,cb=best
            row.append(("█",ca,None) if m==15 else (Q[m],ca,cb))
        out.append(row)
    return out
def ansi(cells):
    """One text line per row; colours are only written when they change."""
    lines = []
    for row in cells:
        text, last = "", (None, None)
        for char, fore, back in row:
            codes = []
            if fore and fore != last[0]:
                codes.append("38;2;%d;%d;%d" % fore)
            if back != last[1]:
                codes.append("48;2;%d;%d;%d" % back if back else "49")
            if codes:
                text += "\x1b[" + ";".join(codes) + "m"
            last = (fore or last[0], back)
            text += char
        lines.append(text.rstrip(" ") + "\x1b[0m")
    return lines
def rgb(h): return tuple(int(h[i:i+2],16)/255 for i in (0,2,4))
def lin(x0,y0,x1,y1,*st):
    g=cairo.LinearGradient(x0,y0,x1,y1)
    for o,h,*a in st: g.add_color_stop_rgba(o,*rgb(h),a[0] if a else 1)
    return g
def rad(x,y,r,*st,fx=None,fy=None):
    g=cairo.RadialGradient(x if fx is None else fx,y if fy is None else fy,0,x,y,r)
    for o,h,*a in st: g.add_color_stop_rgba(o,*rgb(h),a[0] if a else 1)
    return g
def poly(c,pts):
    c.move_to(*pts[0]); [c.line_to(*p) for p in pts[1:]]; c.close_path()
def ell(c,x,y,rx,ry,rot=0):
    c.save(); c.translate(x,y); c.rotate(rot); c.scale(rx,ry); c.new_sub_path(); c.arc(0,0,1,0,2*math.pi); c.restore()
def col(c,h,a=1): c.set_source_rgba(*rgb(h),a)


def meridian():
    C,R=36,18; s,c=canvas(C,R); rnd=random.Random(7)
    # steam: wide soft ribbons
    c.set_line_cap(cairo.LINE_CAP_ROUND)
    for x,y0,h,h2 in ((13.4,8.2,7.4,"6C7A8A"),(18.6,7.8,8,"8D9DB0"),(23.4,9,6.6,"6C7A8A")):
        c.set_line_width(1.15); c.move_to(x,y0)
        c.curve_to(x-3.2,y0-h*.36,x+3.2,y0-h*.62,x-.2,y0-h)
        c.set_source(lin(0,y0,0,y0-h,(0,h2),(1,"4A535E"))); c.stroke()
    # nori sheets behind the rice
    for pts,a,b in (([(5.6,15),(7.6,6.6),(12.6,7.6),(12,16)],"2F5A45","14291F"),([(9.4,15),(11.6,5.9),(15.2,6.9),(14.6,16)],"3C6E55","1A3428")):
        poly(c,pts); c.set_source(lin(pts[1][0],pts[1][1],pts[3][0],pts[3][1],(0,a),(1,b))); c.fill()
    # rice mound
    def mound():
        c.move_to(4.2,18); c.curve_to(6,12.5,10,9.8,14,9.4); c.curve_to(18,8.3,24,9.3,27,12); c.curve_to(30,14,31.4,16,31.8,18); c.close_path()
    mound(); c.set_source(lin(0,9,0,18.5,(0,"FFFDF6"),(.55,"E9E1CF"),(1,"B9AE98"))); c.fill()
    c.save(); mound(); c.clip()
    y=8.6; j=0
    while y<18.4:
        x=3+(j%2)*1.05
        while x<33:
            rot=rnd.uniform(-1.0,1.0); px=x+rnd.uniform(-.3,.3); py=y+rnd.uniform(-.2,.2)
            ell(c,px+.1,py+.42,1.02,.52,rot); col(c,rnd.choice(("9C8E74","B0A288","8E8068"))); c.fill()
            ell(c,px,py,.9,.45,rot); col(c,rnd.choice(("FFFFFF","FFFDF4","F3ECDB"))); c.fill()
            x+=2.1
        y+=1.02; j+=1
    c.restore()
    # chopsticks, resting in the rice on the right
    for (x0,y0,x1,y1) in ((25.2,15.6,34.6,1.0),(27.8,16.2,35.9,3.4)):
        dx,dy=x1-x0,y1-y0; n=math.hypot(dx,dy); nx,ny=-dy/n,dx/n
        poly(c,[(x0+nx*.4,y0+ny*.4),(x1+nx*.68,y1+ny*.68),(x1-nx*.68,y1-ny*.68),(x0-nx*.4,y0-ny*.4)])
        c.set_source(lin(x0,y0,x1,y1,(0,"A8472E"),(.66,"D06844"),(.67,"F6CD76"),(.77,"F6CD76"),(.78,"7E3020"),(1,"A8472E"))); c.fill()
    # salmon slices, fanned
    for x,y,r in ((11.2,14.0,-.42),(13.4,12.9,-.34),(15.7,12.2,-.26)):
        c.save(); c.translate(x,y); c.rotate(r)
        def slab():
            c.new_sub_path(); c.arc(0,-1.1,1.5,math.pi,0); c.line_to(1.5,3.4); c.line_to(-1.5,3.4); c.close_path()
        c.save(); c.translate(.45,.3); slab(); col(c,"7E3A22"); c.fill(); c.restore()
        slab(); c.set_source(lin(-1.5,0,1.5,0,(0,"E8683E"),(.4,"FF9A6B"),(1,"F57F50"))); c.fill_preserve()
        c.save(); c.clip(); c.set_line_width(.5); col(c,"FFD9C2")
        for k in (-1.2,1.0,3.2): c.move_to(-2,k+.7); c.line_to(2,k-.5); c.stroke()
        c.restore(); c.restore()
    # egg half
    ell(c,21.6,14.35,3.35,2.85,.12); col(c,"8E8068"); c.fill()
    ell(c,21.5,13.9,3.25,2.7,.12); c.set_source(rad(21,13.2,3.6,(0,"FFFFFF"),(.7,"FFFFFF"),(1,"E4DBC8"))); c.fill()
    ell(c,21.6,14.05,1.85,1.6,.12); c.set_source(rad(21.6,14.05,1.95,(0,"FFD257"),(.55,"FCA321"),(1,"D66C0C"),fx=21,fy=13.4)); c.fill()
    # spring onion rings
    for x,y in ((7.4,16.1),(17.4,16.2),(18.2,10.6),(28.8,15.4),(25.4,12.4)):
        ell(c,x,y,.95,.85); col(c,"2F9444"); c.fill(); ell(c,x,y,.42,.42); col(c,"D2F5BE"); c.fill()
    # bowl
    def body():
        c.move_to(2.6,17.4); c.curve_to(3.2,24.5,8.4,30.2,13.2,31.6); c.line_to(22.8,31.6); c.curve_to(27.6,30.2,32.8,24.5,33.4,17.4); c.close_path()
    poly(c,[(12.6,31),(23.4,31),(22.7,34),(13.3,34)]); c.set_source(lin(12.6,0,23.4,0,(0,"3C6EA8"),(.35,"D7E6F7"),(1,"284D7C"))); c.fill()
    body(); c.set_source(lin(2.6,0,33.4,0,(0,"8FA9C6"),(.22,"F7FBFF"),(.5,"E4EEF9"),(1,"6F8DB0"))); c.fill()
    c.save(); body(); c.clip()
    # wave scales in blue
    r=3.1
    for j,y in enumerate((29.6,27.5,25.4)):
        for i in range(-1,9):
            x=i*r*2+(r if j%2 else 0)-1
            for rr,h in ((r,"2F6DB5"),(r*.72,"F2F8FF"),(r*.42,"4C8FD8")):
                c.new_sub_path(); c.arc(x,y+1.2,rr,math.pi,0); c.close_path(); col(c,h); c.fill()
    c.rectangle(0,20.3,36,1.05); col(c,"2F6DB5"); c.fill()
    c.rectangle(0,30.5,36,2); col(c,"2F6DB5"); c.fill()
    # shade + gloss over the whole body
    c.rectangle(0,17,36,16); c.set_source(lin(2.6,0,33.4,0,(0,"0A1C36",.45),(.2,"FFFFFF",.16),(.45,"FFFFFF",0),(1,"0A1C36",.62))); c.fill()
    c.rectangle(0,17,36,16); c.set_source(lin(0,17,0,32,(0,"0A1C36",0),(1,"0A1C36",.28))); c.fill()
    c.restore()
    # rim
    c.new_sub_path(); c.arc(2.9,17.7,1,math.pi/2,3*math.pi/2); c.arc(33.1,17.7,1,-math.pi/2,math.pi/2); c.close_path()
    c.set_source(lin(2,0,34,0,(0,"5B86B8"),(.25,"FFFFFF"),(.6,"CFE1F5"),(1,"4A719F"))); c.fill()
    return s,C,R
def phantom():
    C,R=38,19; s,c=canvas(C,R)
    red,dred,wh,bk="E3061A","8E0310","F7F5F2","0B0B0E"
    # torn red shards
    SH=[(.3,30),(9,22),(2.6,17.5),(12,14),(5.4,4.4),(17,8),(21.6,.2),(26,7.4),(36.6,1.4),(32,12),(37.9,16),(32,21),(37.4,33),(26,28.5),(19.4,37.8),(14,29)]
    poly(c,SH); col(c,red); c.fill()
    # halftone dots fading in from the lower right and upper left tips
    c.save(); poly(c,SH); c.clip()
    for j in range(20):
        for i in range(21):
            x=i*2+(j%2); y=j*2
            d=min(math.hypot(x-36,y-30),math.hypot(x-6,y-5)); r=.95*max(0,1-d/17)
            if r>.12: ell(c,x,y,r,r); col(c,"5E0109"); c.fill()
    c.restore()
    c.save(); c.translate(18.8,19.6); c.rotate(.27)
    def crown(g=0):
        c.move_to(-7.6-g,6+g); c.curve_to(-7-g,0,-7.6-g,-6,-9.2-g,-12.4-g); c.curve_to(-4,-14.6-g,4,-14.6-g,9.2+g,-12.4-g); c.curve_to(7.6+g,-6,7+g,0,7.6+g,6+g); c.close_path()
    def brim(g=0):
        c.move_to(-16-g,3.2-g*.6); c.curve_to(-13.5,1.6-g,-10,4.2-g,-7.4,5.2-g); c.curve_to(-3,6.8-g,3,6.8-g,7.4,5.2-g); c.curve_to(10,4.2-g,13.5,1.6-g,16+g,3.2-g*.6)
        c.curve_to(15.5+g,8+g,8,11.6+g,0,11.6+g); c.curve_to(-8,11.6+g,-15.5-g,8+g,-16-g,3.2-g*.6); c.close_path()
    for f in (crown,brim): f(1.0); col(c,wh); c.fill()
    crown(); c.set_source(lin(-9,0,9,0,(0,"050507"),(.18,"17171C"),(.3,"4A4A55"),(.4,"22222A"),(.75,"0B0B0E"),(1,"2B2B33"))); c.fill()
    # top opening
    c.save(); crown(); c.clip(); ell(c,0,-12.6,9,1.35); col(c,"5C5C68"); c.fill(); ell(c,0,-12.45,7.9,.85); col(c,"17171C"); c.fill()
    # comic hatching on the lit side
    c.set_line_width(.42); col(c,"8D8D99")
    for k in range(7): c.move_to(-6.6+k*.15,-9.6+k*1.45); c.line_to(-3.6-k*.25,-10.4+k*1.45); c.stroke()
    c.restore()
    # calling card tucked behind the band
    c.save(); c.translate(-3.3,-3.2); c.rotate(-.3)
    c.rectangle(-2.7,-4.2,5.4,8.4); col(c,"050507"); c.fill()
    c.rectangle(-2.2,-3.7,4.4,8); col(c,wh); c.fill()
    poly(c,[(0,-2.9),(1.35,-.7),(0,1.5),(-1.35,-.7)]); col(c,red); c.fill()
    c.restore()
    # band
    c.save(); crown(); c.clip(); c.move_to(-10,-.2); c.curve_to(-4,2,4,2,10,-.2); c.line_to(10,5); c.curve_to(4,7,-4,7,-10,5); c.close_path()
    c.set_source(lin(-8,0,8,0,(0,"7A020D"),(.3,"FF2A3C"),(.6,"E3061A"),(1,"6B020B"))); c.fill()
    c.restore()
    brim(); c.set_source(lin(-16,0,16,0,(0,"2B2B33"),(.25,"15151A"),(.5,"060608"),(.8,"15151A"),(1,"3A3A44"))); c.fill()
    c.set_line_width(.5); col(c,"7C7C88"); c.move_to(-14.6,4.6); c.curve_to(-12,8.2,-6,10.3,0,10.3); c.stroke()
    # star pin
    def star(x,y,r,rot,h):
        poly(c,[(x+(r if k%2==0 else r*.42)*math.sin(rot+k*math.pi/5),y-(r if k%2==0 else r*.42)*math.cos(rot+k*math.pi/5)) for k in range(10)]); col(c,h); c.fill()
    star(4.6,2.3,5.1,-.27,bk); star(4.6,2.3,4.0,-.27,'FFD23F'); star(4.6,2.3,2.2,-.27,'FFF3B8')
    c.restore()
    return s,C,R
def luna(phase=.5):
    C,R=36,18; s,c=canvas(C,R); rnd=random.Random(5)
    ell(c,18,18,17.8,17.8); c.clip()
    c.set_source(lin(0,0,0,26,(0,"050E40"),(.45,"16379A"),(.8,"3A74E0"),(1,"9CC4FF"))); c.paint()
    mx,my,mr=21,12,8.5
    lit=(1-math.cos(2*math.pi*phase))/2
    n=0
    while n<30:
        x,y=rnd.randrange(2,68)*.5,rnd.randrange(1,20)
        if math.hypot(x-mx,y-my)<mr*1.25: continue
        n+=1; h=rnd.choice(("FFFFFF","BFD4FF","FFF3C4","8FB0FF")); c.rectangle(x,y,.5,1); col(c,h); c.fill()
    for x,y in ((7,9),(31.5,4),(12,3)):
        col(c,"FFFFFF"); c.rectangle(x,y,1,1); c.fill(); col(c,"9DB9FF",.75)
        for dx,dy,w,hh in ((-.5,0,.5,1),(1,0,.5,1),(0,-1,1,1),(0,1,1,1)): c.rectangle(x+dx,y+dy,w,hh); c.fill()
    # glow follows the lit part
    ell(c,mx,my,mr*1.6,mr*1.6); c.set_source(rad(mx,my,mr*1.6,(0,"FFF6D0",.8*lit),(.6,"FFF1C0",.5*lit),(1,"FFF1C0",0))); c.fill()
    c.save(); ell(c,mx,my,mr,mr); c.clip()
    c.set_source(rad(mx,my,mr*1.1,(0,"FFFFFA"),(.6,"FBEFC4"),(1,"E3C685"),fx=mx-3,fy=my-3)); c.paint()
    for x,y,r in ((-3.4,-2.4,2),(2.2,-4.6,1.4),(3.5,1.4,2.3),(-1.4,3.6,1.6),(-5.6,2,1.1),(5.8,-2.4,.9)):
        ell(c,mx+x,my+y,r,r*.95); col(c,"BFA062"); c.fill(); ell(c,mx+x+.3,my+y+.35,r*.8,r*.7); col(c,"E6CF96"); c.fill()
    # unlit part: earthshine
    if lit<.985:
        k=math.cos(2*math.pi*phase); side=1 if phase<.5 else -1       # waxing: right side lit
        pts=[]
        for i in range(61):
            a=-math.pi/2+math.pi*i/60; pts.append((mx-side*mr*1.03*math.cos(a),my+mr*1.03*math.sin(a)))
        for i in range(60,-1,-1):
            a=-math.pi/2+math.pi*i/60; pts.append((mx+side*mr*1.0*k*math.cos(a),my+mr*1.03*math.sin(a)))
        poly(c,pts); col(c,"1A2C6B",.88); c.fill()
    c.restore()
    # far hills
    c.move_to(0,24.4); c.curve_to(6,20.4,12,20.6,18,23.4); c.curve_to(25,26,31,22.6,36,20.6); c.line_to(36,36); c.line_to(0,36); c.close_path()
    c.set_source(lin(0,20,0,31,(0,"3A9A5E"),(1,"124E38"))); c.fill()
    # near hill with a path to the house
    c.move_to(0,31); c.curve_to(7,24.4,17,23.6,25,27.4); c.curve_to(30,29.6,33,29,36,28); c.line_to(36,36); c.line_to(0,36); c.close_path()
    c.set_source(lin(0,24,0,36,(0,"9BEA55"),(.35,"4DB83A"),(1,"14702F"))); c.fill()
    c.move_to(26.2,27.8); c.curve_to(25,30,19,30.5,17.5,36); c.line_to(23,36); c.curve_to(23,32,27.5,31,27.8,28.4); c.close_path(); c.set_source(lin(0,27,0,36,(0,"F4E3B0"),(1,"B99B5E"))); c.fill()
    # tree
    c.rectangle(8.5,20.6,1,6); col(c,"5A3A20"); c.fill()
    for x,y,r in ((9,17.4,3.1),(6.6,19.8,2.5),(11.5,19.8,2.6)): ell(c,x,y,r,r); col(c,"0C3D2E"); c.fill()
    for x,y,r in ((10,16.6,1.9),(12.2,19,1.5),(7.3,19,1.2)): ell(c,x,y,r,r); col(c,"2F8A4C"); c.fill()
    # house with lit window and door
    c.rectangle(24.5,23.6,5.5,5); c.set_source(lin(24.5,0,30,0,(0,"FFF6DF"),(1,"C9B68F"))); c.fill()
    c.rectangle(29,19.6,1,2.6); col(c,"8E2C1A"); c.fill()
    poly(c,[(23.2,24),(27.2,19.8),(31.2,24)]); c.set_source(lin(23,0,31,0,(0,"F2603F"),(1,"A83219"))); c.fill()
    c.rectangle(28,25,1.5,2); col(c,"FFC21F"); c.fill()
    c.rectangle(25.5,25,1.5,4); col(c,"6B4325"); c.fill()
    return s,C,R
def cobalt():
    C,R=30,15; s,c=canvas(C,R)
    def rr(x,y,w,h,r):
        c.new_sub_path()
        for a,(px,py) in enumerate(((x+w-r,y+r),(x+w-r,y+h-r),(x+r,y+h-r),(x+r,y+r))): c.arc(px,py,r,(a-1)*math.pi/2,a*math.pi/2)
        c.close_path()
    W=12.4; g=3.2
    for cx,cy,a,b,e in ((0,0,"1E93F2","0067BE","00407A"),(1,0,"9BE0FF","3FB0F6","1B78B8"),(0,1,"0C78D2","004C98","002F62"),(1,1,"5BBEFA","167FD8","0A4F8E")):
        x=1+cx*(W+g); y=cy*(W+g+.4)
        rr(x,y+1,W,W,3.2); col(c,e); c.fill()
        rr(x,y,W,W,3.2); c.set_source(lin(x,y,x+W,y+W,(0,a),(1,b))); c.fill()
        c.save(); rr(x,y,W,W,3.2); c.clip()
        ell(c,x+W*.2,y-W*.1,W*.95,W*.62,-.25); c.set_source(lin(x,y,x,y+W*.6,(0,"FFFFFF",.38),(1,"FFFFFF",.08))); c.fill()
        c.restore()
    return s,C,R


def write(name, picture):
    surface, cols, rows = picture
    surface.flush()
    lines = ansi(quant(dots(surface, cols, rows), cols, rows))
    (OUT / f"{name}.ans").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    write("win10", cobalt())
    write("meridian", meridian())
    write("phantom", phantom())
    for step in range(8):
        write(f"luna{step}", luna(step / 8))
