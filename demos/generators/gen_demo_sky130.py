"""Writes demos/pdktrim_demo_sky130.sch:  python3 gen_demo_sky130.py"""
from pathlib import Path
n=0
def C(s,x,y,r,f,p): return "C {%s} %d %d %d %d {%s}\n"%(s,x,y,r,f,p)
def N(x1,y1,x2,y2,l): return "N %d %d %d %d {\nlab=%s}\n"%(x1,y1,x2,y2,l)
def lab(l,x,y,f=0):
    global n; n+=1; return C("devices/lab_pin.sym",x,y,0,f,"name=p%d sig_type=std_logic lab=%s"%(n,l))
def M(k,t,x,y,f,w,nf):
    return C("sky130_fd_pr/%s.sym"%t,x,y,0,f,"""name=M%d
L=1
W=%d
nf=%d
mult=1
ad="'int((nf+1)/2) * W/nf * 0.29'" 
pd="'2*int((nf+1)/2) * (W/nf + 0.29)'"
as="'int((nf+2)/2) * W/nf * 0.29'" 
ps="'2*int((nf+2)/2) * (W/nf + 0.29)'"
nrd="'0.29 / W'" nrs="'0.29 / W'"
sa=0 sb=0 sd=0
model=%s
spiceprefix=X
"""%(k,w,nf,t))
s="v {xschem version=3.4.4 file_version=1.2\n}\nG {}\nK {}\nV {}\nS {}\nE {}\n"
s+="T {5-transistor OTA as a follower - PDKtrim demo (SKY130)} -280 -330 0 0 0.4 0.4 {}\n"
W=[(-80,-200,60,-200,"A"),(-120,-170,-60,-170,"A"),(-60,-200,-60,-170,"A"),(-120,-170,-120,-90,"A"),
(100,-170,100,-90,"OUT"),(100,-130,180,-130,"OUT"),(180,-130,180,-60,"OUT"),(140,-60,180,-60,"OUT"),(180,-130,240,-130,"OUT"),
(-120,-30,-120,0,"T"),(-120,0,100,0,"T"),(100,-30,100,0,"T"),(-20,0,-20,30,"T"),
(-180,60,-60,60,"NB"),(-220,30,-160,30,"NB"),(-160,30,-160,60,"NB"),(-220,0,-220,30,"NB"),
(-120,-260,100,-260,"VDD"),(-120,-260,-120,-230,"VDD"),(100,-260,100,-230,"VDD"),
(-140,-200,-120,-200,"VDD"),(-140,-260,-140,-200,"VDD"),(-140,-260,-120,-260,"VDD"),(100,-200,120,-200,"VDD"),(120,-260,120,-200,"VDD"),(100,-260,120,-260,"VDD"),
(-220,120,-20,120,"0"),(-220,90,-220,120,"0"),(-20,90,-20,120,"0"),(-240,60,-220,60,"0"),(-240,60,-240,120,"0"),(-240,120,-220,120,"0"),(-20,60,0,60,"0"),(0,60,0,120,"0"),(-20,120,0,120,"0"),
(-120,-60,-90,-60,"0"),(70,-60,100,-60,"0"),(240,-70,240,-50,"0")]
for w in W: s+=N(*w)
s+=M(3,"pfet_01v8",-100,-200,1,8,2)+M(4,"pfet_01v8",80,-200,0,8,2)+M(1,"nfet_01v8",-140,-60,0,10,2)+M(2,"nfet_01v8",120,-60,1,10,2)
s+=M(5,"nfet_01v8",-40,60,0,8,2)+M(6,"nfet_01v8",-200,60,1,4,1)
s+=lab("VDD",-140,-260)+lab("IP",-160,-60)+lab("OUT",240,-130,1)+lab("NB",-220,0)+lab("0",-240,120)+lab("0",-90,-60,1)+lab("0",70,-60)+lab("0",240,-50)
s+=C("devices/vsource.sym",-440,-200,0,0,'name=Vdd value=1.8 savecurrent=false')
s+=C("devices/vsource.sym",-440,-40,0,0,'name=Vip value="dc 0.9 ac 1 pulse(0.88 0.92 1u 1n 1n 5u 10u)" savecurrent=false')
s+=C("devices/isource.sym",-440,120,0,0,'name=Ib value=10u')
s+=lab("VDD",-440,-230)+lab("0",-440,-170)+lab("IP",-440,-70)+lab("0",-440,-10)+lab("VDD",-440,90)+lab("NB",-440,150)
s+=C("devices/capa.sym",240,-100,0,0,'name=CL\nm=1\nvalue=1p\nfootprint=1206\ndevice="ceramic capacitor"')
s+=C("devices/code.sym",-280,170,0,0,'name=TT_MODELS\nonly_toplevel=true\nformat="tcleval( @value )"\nvalue="\n.lib $::SKYWATER_MODELS/sky130.lib.spice tt_mm\n"\nspice_ignore=false')
s+=C("devices/code_shown.sym",340,-260,0,0,'''name=SIMULATION only_toplevel=true value="
.control
set numdgt=10
setseed 7
reset
let k = 0
dowhile k < 100
  op
  let vos = v(out) - v(ip)
  print vos
  reset
  let k = k + 1
end
ac dec 20 1 1g
meas ac f3db when vdb(out)=-3
write ota_ac.raw v(out)
tran 5n 20u
meas tran vmax max v(out)
write ota_tran.raw v(out) v(ip)
.endc
"''')

# result graphs and launchers (Ctrl+click on a launcher loads the data after simulating)
s+="""B 2 700 -330 1180 -80 {flags=graph
y1=0.86
y2=0.94
divy=4
subdivy=1
x1=0
x2=2e-05
divx=5
subdivx=1
node="v(out)
v(ip)"
color="4 7"
dataset=-1
unitx=1
logx=0
logy=0}
"""
s+="""B 2 700 -40 1180 210 {flags=graph
y1=-60
y2=10
divy=7
subdivy=1
x1=0
x2=9
divx=9
subdivx=8
node="\\\\"v(out) dB;v(out) db20()\\\\""
color=4
dataset=-1
unitx=1
logx=1
logy=0}
"""
s+="T {Transient: v(out), v(ip)} 700 -360 0 0 0.3 0.3 {}\n"
s+="T {AC: gain in dB} 700 -70 0 0 0.3 0.3 {}\n"
s+=C("devices/launcher.sym",760,260,0,0,'name=h1\ndescr="Ctrl+click: load transient results"\ntclcommand="catch \\{xschem raw_clear\\}; xschem raw_read $netlist_dir/ota_tran.raw tran; xschem redraw"')
s+=C("devices/launcher.sym",760,310,0,0,'name=h2\ndescr="Ctrl+click: load AC results"\ntclcommand="catch \\{xschem raw_clear\\}; xschem raw_read $netlist_dir/ota_ac.raw ac; xschem redraw"')
s=s.replace('ota_tran.raw',"sky130"+'_tran.raw').replace('ota_ac.raw',"sky130"+'_ac.raw')
open(Path(__file__).resolve().parent.parent / "pdktrim_demo_sky130.sch", "w").write(s)
