"""Writes demos/pdktrim_demo_gf180.sch or demos/pdktrim_demo_ihp.sch:  python3 gen_demo_gf180_ihp.py gf180|ihp"""
import sys
from pathlib import Path
n=0
def C(s,x,y,r,f,p): return "C {%s} %d %d %d %d {%s}\n"%(s,x,y,r,f,p)
def N(x1,y1,x2,y2,l): return "N %d %d %d %d {\nlab=%s}\n"%(x1,y1,x2,y2,l)
def lab(l,x,y,f=0):
    global n; n+=1; return C("devices/lab_pin.sym",x,y,0,f,"name=p%d sig_type=std_logic lab=%s"%(n,l))
CFG={
 "gf180":dict(titulo="GF180MCU 3.3 V",n="nfet_03v3",p="pfet_03v3",w="{}u",l="1u",extra="",vdd=3.3,vcm=1.5,
   mod=".include $::180MCU_MODELS/design.ngspice\n.lib $::180MCU_MODELS/sm141064.ngspice typical\n.param sw_stat_mismatch=1",pre=""),
 "ihp":dict(titulo="IHP SG13G2 1.2 V (PSP103 via OSDI)",n="sg13_lv_nmos",p="sg13_lv_pmos",w="{}u",l="1u",extra="ng=1 mm_ok=1",vdd=1.2,vcm=0.8,
   mod=".lib cornerMOSlv.lib mos_tt_mismatch",pre=""),
}
k=sys.argv[1]; c=CFG[k]
def M(i,t,x,y,f,w):
    s="nmos4" if t=="n" else "pmos4"
    return C(f"devices/{s}.sym",x,y,0,f,f"name=M{i}\nmodel={c[t]}\nw={c['w'].format(w)}\nl={c['l']}\nm=1\nspiceprefix=X\nextra=\"{c['extra']}\"")
s="v {xschem version=3.4.4 file_version=1.2\n}\nG {}\nK {}\nV {}\nS {}\nE {}\n"
s+="T {5-transistor OTA, %s - PDKtrim demo} -280 -330 0 0 0.4 0.4 {}\n"%c["titulo"]
W=[(-80,-200,60,-200,"A"),(-120,-170,-60,-170,"A"),(-60,-200,-60,-170,"A"),(-120,-170,-120,-90,"A"),
(100,-170,100,-90,"OUT"),(100,-130,180,-130,"OUT"),(180,-130,180,-60,"OUT"),(140,-60,180,-60,"OUT"),(180,-130,240,-130,"OUT"),
(-120,-30,-120,0,"T"),(-120,0,100,0,"T"),(100,-30,100,0,"T"),(-20,0,-20,30,"T"),
(-180,60,-60,60,"NB"),(-220,30,-160,30,"NB"),(-160,30,-160,60,"NB"),(-220,0,-220,30,"NB"),
(-120,-260,100,-260,"VDD"),(-120,-260,-120,-230,"VDD"),(100,-260,100,-230,"VDD"),
(-140,-200,-120,-200,"VDD"),(-140,-260,-140,-200,"VDD"),(-140,-260,-120,-260,"VDD"),(100,-200,120,-200,"VDD"),(120,-260,120,-200,"VDD"),(100,-260,120,-260,"VDD"),
(-220,120,-20,120,"0"),(-220,90,-220,120,"0"),(-20,90,-20,120,"0"),(-240,60,-220,60,"0"),(-240,60,-240,120,"0"),(-240,120,-220,120,"0"),(-20,60,0,60,"0"),(0,60,0,120,"0"),(-20,120,0,120,"0"),
(-120,-60,-90,-60,"0"),(70,-60,100,-60,"0"),(240,-70,240,-50,"0")]
for w in W: s+=N(*w)
s+=M(3,"p",-100,-200,1,8)+M(4,"p",80,-200,0,8)+M(1,"n",-140,-60,0,10)+M(2,"n",120,-60,1,10)+M(5,"n",-40,60,0,8)+M(6,"n",-200,60,1,4)
s+=lab("VDD",-140,-260)+lab("IP",-160,-60)+lab("OUT",240,-130,1)+lab("NB",-220,0)+lab("0",-240,120)+lab("0",-90,-60,1)+lab("0",70,-60)+lab("0",240,-50)
s+=C("devices/vsource.sym",-440,-200,0,0,f'name=Vdd value={c["vdd"]} savecurrent=false')
s+=C("devices/vsource.sym",-440,-40,0,0,f'name=Vip value="dc {c["vcm"]} ac 1 pulse({c["vcm"]-0.02:.2f} {c["vcm"]+0.02:.2f} 1u 1n 1n 5u 10u)" savecurrent=false')
s+=C("devices/isource.sym",-440,120,0,0,'name=Ib value=10u')
s+=lab("VDD",-440,-230)+lab("0",-440,-170)+lab("IP",-440,-70)+lab("0",-440,-10)+lab("VDD",-440,90)+lab("NB",-440,150)
s+=C("devices/capa.sym",240,-100,0,0,'name=CL\nm=1\nvalue=1p\nfootprint=1206\ndevice="ceramic capacitor"')
s+=C("devices/code_shown.sym",-280,170,0,0,f'name=MODELS only_toplevel=true\nformat="tcleval( @value )"\nvalue="\n{c["mod"]}\n"')
s+=C("devices/code_shown.sym",340,-260,0,0,f'''name=SIMULATION only_toplevel=true value="
.control
{c["pre"]}set numdgt=10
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
y1=%.2f
y2=%.2f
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
"""%(c["vcm"]-0.04,c["vcm"]+0.04)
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
s=s.replace('ota_tran.raw',k+'_tran.raw').replace('ota_ac.raw',k+'_ac.raw')
open(Path(__file__).resolve().parent.parent / f"pdktrim_demo_{k}.sch", "w").write(s)
