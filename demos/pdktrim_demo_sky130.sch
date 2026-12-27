v {xschem version=3.4.4 file_version=1.2
}
G {}
K {}
V {}
S {}
E {}
T {5-transistor OTA as a follower - PDKtrim demo (SKY130)} -280 -330 0 0 0.4 0.4 {}
N -80 -200 60 -200 {
lab=A}
N -120 -170 -60 -170 {
lab=A}
N -60 -200 -60 -170 {
lab=A}
N -120 -170 -120 -90 {
lab=A}
N 100 -170 100 -90 {
lab=OUT}
N 100 -130 180 -130 {
lab=OUT}
N 180 -130 180 -60 {
lab=OUT}
N 140 -60 180 -60 {
lab=OUT}
N 180 -130 240 -130 {
lab=OUT}
N -120 -30 -120 0 {
lab=T}
N -120 0 100 0 {
lab=T}
N 100 -30 100 0 {
lab=T}
N -20 0 -20 30 {
lab=T}
N -180 60 -60 60 {
lab=NB}
N -220 30 -160 30 {
lab=NB}
N -160 30 -160 60 {
lab=NB}
N -220 0 -220 30 {
lab=NB}
N -120 -260 100 -260 {
lab=VDD}
N -120 -260 -120 -230 {
lab=VDD}
N 100 -260 100 -230 {
lab=VDD}
N -140 -200 -120 -200 {
lab=VDD}
N -140 -260 -140 -200 {
lab=VDD}
N -140 -260 -120 -260 {
lab=VDD}
N 100 -200 120 -200 {
lab=VDD}
N 120 -260 120 -200 {
lab=VDD}
N 100 -260 120 -260 {
lab=VDD}
N -220 120 -20 120 {
lab=0}
N -220 90 -220 120 {
lab=0}
N -20 90 -20 120 {
lab=0}
N -240 60 -220 60 {
lab=0}
N -240 60 -240 120 {
lab=0}
N -240 120 -220 120 {
lab=0}
N -20 60 0 60 {
lab=0}
N 0 60 0 120 {
lab=0}
N -20 120 0 120 {
lab=0}
N -120 -60 -90 -60 {
lab=0}
N 70 -60 100 -60 {
lab=0}
N 240 -70 240 -50 {
lab=0}
C {sky130_fd_pr/pfet_01v8.sym} -100 -200 0 1 {name=M3
L=1
W=8
nf=2
mult=1
ad="'int((nf+1)/2) * W/nf * 0.29'" 
pd="'2*int((nf+1)/2) * (W/nf + 0.29)'"
as="'int((nf+2)/2) * W/nf * 0.29'" 
ps="'2*int((nf+2)/2) * (W/nf + 0.29)'"
nrd="'0.29 / W'" nrs="'0.29 / W'"
sa=0 sb=0 sd=0
model=pfet_01v8
spiceprefix=X
}
C {sky130_fd_pr/pfet_01v8.sym} 80 -200 0 0 {name=M4
L=1
W=8
nf=2
mult=1
ad="'int((nf+1)/2) * W/nf * 0.29'" 
pd="'2*int((nf+1)/2) * (W/nf + 0.29)'"
as="'int((nf+2)/2) * W/nf * 0.29'" 
ps="'2*int((nf+2)/2) * (W/nf + 0.29)'"
nrd="'0.29 / W'" nrs="'0.29 / W'"
sa=0 sb=0 sd=0
model=pfet_01v8
spiceprefix=X
}
C {sky130_fd_pr/nfet_01v8.sym} -140 -60 0 0 {name=M1
L=1
W=10
nf=2
mult=1
ad="'int((nf+1)/2) * W/nf * 0.29'" 
pd="'2*int((nf+1)/2) * (W/nf + 0.29)'"
as="'int((nf+2)/2) * W/nf * 0.29'" 
ps="'2*int((nf+2)/2) * (W/nf + 0.29)'"
nrd="'0.29 / W'" nrs="'0.29 / W'"
sa=0 sb=0 sd=0
model=nfet_01v8
spiceprefix=X
}
C {sky130_fd_pr/nfet_01v8.sym} 120 -60 0 1 {name=M2
L=1
W=10
nf=2
mult=1
ad="'int((nf+1)/2) * W/nf * 0.29'" 
pd="'2*int((nf+1)/2) * (W/nf + 0.29)'"
as="'int((nf+2)/2) * W/nf * 0.29'" 
ps="'2*int((nf+2)/2) * (W/nf + 0.29)'"
nrd="'0.29 / W'" nrs="'0.29 / W'"
sa=0 sb=0 sd=0
model=nfet_01v8
spiceprefix=X
}
C {sky130_fd_pr/nfet_01v8.sym} -40 60 0 0 {name=M5
L=1
W=8
nf=2
mult=1
ad="'int((nf+1)/2) * W/nf * 0.29'" 
pd="'2*int((nf+1)/2) * (W/nf + 0.29)'"
as="'int((nf+2)/2) * W/nf * 0.29'" 
ps="'2*int((nf+2)/2) * (W/nf + 0.29)'"
nrd="'0.29 / W'" nrs="'0.29 / W'"
sa=0 sb=0 sd=0
model=nfet_01v8
spiceprefix=X
}
C {sky130_fd_pr/nfet_01v8.sym} -200 60 0 1 {name=M6
L=1
W=4
nf=1
mult=1
ad="'int((nf+1)/2) * W/nf * 0.29'" 
pd="'2*int((nf+1)/2) * (W/nf + 0.29)'"
as="'int((nf+2)/2) * W/nf * 0.29'" 
ps="'2*int((nf+2)/2) * (W/nf + 0.29)'"
nrd="'0.29 / W'" nrs="'0.29 / W'"
sa=0 sb=0 sd=0
model=nfet_01v8
spiceprefix=X
}
C {devices/lab_pin.sym} -140 -260 0 0 {name=p1 sig_type=std_logic lab=VDD}
C {devices/lab_pin.sym} -160 -60 0 0 {name=p2 sig_type=std_logic lab=IP}
C {devices/lab_pin.sym} 240 -130 0 1 {name=p3 sig_type=std_logic lab=OUT}
C {devices/lab_pin.sym} -220 0 0 0 {name=p4 sig_type=std_logic lab=NB}
C {devices/lab_pin.sym} -240 120 0 0 {name=p5 sig_type=std_logic lab=0}
C {devices/lab_pin.sym} -90 -60 0 1 {name=p6 sig_type=std_logic lab=0}
C {devices/lab_pin.sym} 70 -60 0 0 {name=p7 sig_type=std_logic lab=0}
C {devices/lab_pin.sym} 240 -50 0 0 {name=p8 sig_type=std_logic lab=0}
C {devices/vsource.sym} -440 -200 0 0 {name=Vdd value=1.8 savecurrent=false}
C {devices/vsource.sym} -440 -40 0 0 {name=Vip value="dc 0.9 ac 1 pulse(0.88 0.92 1u 1n 1n 5u 10u)" savecurrent=false}
C {devices/isource.sym} -440 120 0 0 {name=Ib value=10u}
C {devices/lab_pin.sym} -440 -230 0 0 {name=p9 sig_type=std_logic lab=VDD}
C {devices/lab_pin.sym} -440 -170 0 0 {name=p10 sig_type=std_logic lab=0}
C {devices/lab_pin.sym} -440 -70 0 0 {name=p11 sig_type=std_logic lab=IP}
C {devices/lab_pin.sym} -440 -10 0 0 {name=p12 sig_type=std_logic lab=0}
C {devices/lab_pin.sym} -440 90 0 0 {name=p13 sig_type=std_logic lab=VDD}
C {devices/lab_pin.sym} -440 150 0 0 {name=p14 sig_type=std_logic lab=NB}
C {devices/capa.sym} 240 -100 0 0 {name=CL
m=1
value=1p
footprint=1206
device="ceramic capacitor"}
C {devices/code.sym} -280 170 0 0 {name=TT_MODELS
only_toplevel=true
format="tcleval( @value )"
value="
.lib $::SKYWATER_MODELS/sky130.lib.spice tt_mm
"
spice_ignore=false}
C {devices/code_shown.sym} 340 -260 0 0 {name=SIMULATION only_toplevel=true value="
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
write sky130_ac.raw v(out)
tran 5n 20u
meas tran vmax max v(out)
write sky130_tran.raw v(out) v(ip)
.endc
"}
B 2 700 -330 1180 -80 {flags=graph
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
B 2 700 -40 1180 210 {flags=graph
y1=-60
y2=10
divy=7
subdivy=1
x1=0
x2=9
divx=9
subdivx=8
node="\\"v(out) dB;v(out) db20()\\""
color=4
dataset=-1
unitx=1
logx=1
logy=0}
T {Transient: v(out), v(ip)} 700 -360 0 0 0.3 0.3 {}
T {AC: gain in dB} 700 -70 0 0 0.3 0.3 {}
C {devices/launcher.sym} 760 260 0 0 {name=h1
descr="Ctrl+click: load transient results"
tclcommand="catch \{xschem raw_clear\}; xschem raw_read $netlist_dir/sky130_tran.raw tran; xschem redraw"}
C {devices/launcher.sym} 760 310 0 0 {name=h2
descr="Ctrl+click: load AC results"
tclcommand="catch \{xschem raw_clear\}; xschem raw_read $netlist_dir/sky130_ac.raw ac; xschem redraw"}
