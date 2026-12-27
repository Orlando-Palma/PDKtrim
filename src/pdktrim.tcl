# PDKtrim for xschem: trims the PDK models to the ones the schematic uses and makes the chosen tools
# (xschem's Simulate button, a terminal command) simulate with them.
# Installed by install_pdktrim.py. Everything lives in the ::pdktrim namespace; no xschem procedure is redefined.
# Substitution in Simulate changes the ngspice command only while each simulation is launched
# (enter/leave traces on ::simulate), so xschem's simulation settings (simrc) never store it.

namespace eval ::pdktrim {
  variable dir [file dirname [file normalize [info script]]]
  variable cache [file join $::env(HOME) .cache pdktrim]
  variable conf [file join $dir pdktrim.conf]
  variable link [file join $::env(HOME) .local bin pdktrim-ngspice]
  variable ng system
  variable subst_sim 0
  variable subst_term 0
  variable saved {}

  if {[file exists $conf]} {
    set f [open $conf]
    foreach l [split [read $f] \n] {
      if {[regexp {^ngspice=(.*)$} $l -> v]} {set ng $v}
      if {[regexp {^simulate=([01])$} $l -> v]} {set subst_sim $v}
    }
    close $f
    if {$ng eq {sistema}} {set ng system}
    if {$ng ne {system} && ![file executable $ng]} {set ng system}
  }
  catch {set subst_term [expr {[file readlink $link] eq [file join $dir bin pdktrim-ngspice]}]}

  proc save {} {
    variable conf; variable ng; variable subst_sim
    set f [open $conf w]; puts $f "ngspice=$ng\nsimulate=$subst_sim"; close $f
    label
  }
  proc wrapper {} {variable dir; file join $dir bin pdktrim-ngspice}
  proc executable {} {variable ng; expr {$ng eq {system} ? {ngspice} : $ng}}
  proc py {args} {
    variable dir; variable cache
    exec python3 [file join $dir pdktrim.py] {*}$args --ngspice [executable] --cache $cache 2>@1
  }

  # available ngspice builds, besides the one xschem already uses
  proc ngspice_list {} {
    set l {}
    foreach p [list $::env(HOME)/ngspice*/bin/ngspice $::env(HOME)/mtpdk/ngspice*/bin/ngspice \
                    /home/claude/mtpdk/ngspice*/bin/ngspice /opt/ngspice*/bin/ngspice] {
      foreach f [lsort [glob -nocomplain $p]] {
        if {[file executable $f] && $f ni $l} {lappend l $f}
      }
    }
    return $l
  }

  proc notify {txt {icon info}} {
    puts "PDKtrim: $txt"
    if {[info exists ::has_x]} {
      tk_messageBox -parent [xschem get topwindow] -title PDKtrim -icon $icon -type ok -message $txt
    }
  }

  # ---- substitution in Simulate ---------------------------------------------------------------
  proc on_enter {args} {
    variable subst_sim; variable saved
    if {!$subst_sim} return
    set ::env(PDKTRIM_XSCHEM) 1
    set saved {}
    foreach k [array names ::sim spice,*,cmd] {
      lappend saved $k $::sim($k)
      regsub -all {(^|[\s\{"'])ngspice(?=\s)} $::sim($k) "\\1[wrapper]" ::sim($k)
    }
  }
  proc on_leave {args} {
    variable saved
    foreach {k v} $saved {set ::sim($k) $v}
    set saved {}
  }
  proc hook {} {
    variable hooked
    if {[info exists hooked] || [info commands ::simulate] eq {}} return
    trace add execution ::simulate enter ::pdktrim::on_enter
    trace add execution ::simulate leave ::pdktrim::on_leave
    set hooked 1
  }

  proc terminal_cmd {} {
    variable subst_term; variable link
    if {$subst_term} {
      file mkdir [file dirname $link]
      if {[file exists $link] || [catch {file type $link}] == 0} {
        notify "$link already exists and does not belong to PDKtrim; leaving it alone." warning
        set subst_term 0; return
      }
      file link -symbolic $link [wrapper]
      set path [split $::env(PATH) :]
      set t "Done: in the terminal, use pdktrim-ngspice instead of ngspice, with the same arguments.\nThe ngspice command does not change."
      if {[file dirname $link] ni $path} {
        append t "\n\n~/.local/bin is not in your PATH. Close and reopen the terminal; if it is still missing, use the full path:\n$link"
      }
      notify $t
    } else {
      if {![catch {file readlink $link} d] && $d eq [wrapper]} {file delete $link}
      notify {The pdktrim-ngspice command was removed.}
    }
  }

  # ---- netlist of the schematic ---------------------------------------------------------------
  proc netlist {} {
    if {[xschem get netlist_type] ne {spice}} {notify {The netlist type must be SPICE.} warning; return {}}
    set_sim_defaults
    if {![sim_is_ngspice]} {notify {The simulator configured in xschem must be ngspice.} warning; return {}}
    if {[set_netlist_dir 0] eq {}} {return {}}
    xschem netlist
    set f [netlist_file]
    if {![file exists $f]} {notify "xschem did not write $f" error; return {}}
    return $f
  }
  proc netlist_file {} {
    set s [xschem get netlist_name]
    if {$s eq {}} {set s [file tail [xschem get schname]]}
    file join $::netlist_dir [file rootname [file tail $s]].spice
  }

  # ---- 1. trim ----------------------------------------------------------------------------------
  proc trim {} {
    # in the background: the first time it reads the whole PDK and can take a while; xschem stays responsive
    variable dir; variable cache
    set f [netlist]
    if {$f eq {}} return
    puts {PDKtrim: trimming; the result opens in a window (the first time with a PDK takes longer).}
    execute 1 sh -c {python3 "$@" 2>&1; true} pdktrim [file join $dir pdktrim.py] $f --review \
      --ngspice [executable] --cache $cache
  }
  proc open_models {} {
    set r [file rootname [netlist_file]]
    set l [lsearch -all -inline -not -exact [glob -nocomplain $r.pdktrim.*] $r.pdktrim.spice]
    if {$l eq {}} {notify {There are no trimmed models for this schematic yet: use Trim PDK for this schematic first.}; return}
    textwindow [lindex $l 0] ro
  }
  proc show_cache {} {catch {py --cache-list} t; viewdata $t ro}
  proc clear_cache {} {
    variable cache
    set l [glob -nocomplain -directory $cache *.lib *.json]
    file delete {*}$l
    notify "Cache cleared: [expr {[llength $l] / 2}] libraries."
  }

  # ---- 2. compare -------------------------------------------------------------------------------
  proc compare {} {
    variable dir; variable cache
    set f [netlist]
    if {$f eq {}} return
    puts {PDKtrim: 4 simulations (2 full and 2 trimmed); the result opens in a window.}
    execute 1 sh -c {python3 "$@" 2>&1; true} pdktrim [file join $dir pdktrim.py] $f --compare --repeat 2 \
      --estimate 1000 --ngspice [executable] --cache $cache
  }

  # ---- 3. help and status -----------------------------------------------------------------------
  proc scope {} {
    viewdata {PDKTRIM: WHAT IS SUBSTITUTED AND WHAT IS NOT

Substituted, only if you tick the matching box:
  - xschem's Simulate button, when the simulator is ngspice: interactive in a terminal or
    batch, with or without -r. Pre-layout and post-layout: a testbench that includes the
    extracted netlist (.include or a symbol that includes it) is trimmed the same way, with the
    devices of the extracted netlist.
  - Terminal: only the pdktrim-ngspice command. The ngspice command stays the same.

Never touched:
  - The netlist on disk: the Netlist button and any tool that reads it (LVS, DRC, netgen,
    Magic, KLayout) always see the full library. PDKtrim simulates a copy,
    <cell>.pdktrim.spice.
  - Xyce or any other simulator configured in xschem.
  - CACE, scripts or menus of other tools that call ngspice on their own.
  - xschem's simulation settings: the command is changed only while each simulation is
    launched and restored right away.

The netlist is simulated as is, untrimmed, with a message in the console, when:
  - the netlist has no .lib <file> <section> lines;
  - an included file (for example a post-layout extracted netlist) loads its own .lib;
  - the definition of some device is missing;
  - the netlist already uses a trimmed library;
  - any error happens while trimming (encrypted models, old ngspice, etc.).
} ro
  }

  proc check {} {
    variable dir; variable cache; variable ng; variable subst_sim; variable subst_term
    catch {exec python3 [file join $dir pdktrim.py] --version 2>@1} pv
    set t "$pv\nInstalled in: $dir\nCache: $cache\nChosen ngspice: $ng\n"
    catch {exec [executable] -v 2>@1} v
    append t [expr {[regexp {ngspice-[0-9.+]+} $v v] ? "Version: $v (41 or later is needed)\n" : "ngspice does NOT respond: $v\n"}]
    catch {exec python3 --version 2>@1} v
    append t "Python: $v\nNetlist folder: $::netlist_dir\n"
    set ini {}
    foreach d [list $::netlist_dir $::env(HOME)] {
      if {$ini eq {} && [file exists $d/.spiceinit]} {set ini $d/.spiceinit}
    }
    append t ".spiceinit: [expr {$ini eq {} ? {NONE (PDKs usually need: set ngbehavior=hsa)} : $ini}]\n"
    append t "Substitution in Simulate: [expr {$subst_sim ? {ON} : {off}}]\n"
    append t "pdktrim-ngspice command: [expr {$subst_term ? {installed} : {no}}]\n"
    append t "Hooked to Simulate: [expr {[info exists ::pdktrim::hooked] ? {yes} : {NO}}]"
    notify $t
    return $t
  }

  proc help {} {
    variable dir
    set f [open [file join $dir MANUAL.txt]]; set t [read $f]; close $f
    viewdata $t ro
  }

  # ---- menu -------------------------------------------------------------------------------------
  proc label {} {
    variable subst_sim; variable button
    if {![info exists button]} return
    set txt [expr {$subst_sim ? {PDKtrim (on)} : {PDKtrim}}]
    lassign $button kind w i
    if {$kind eq {button}} {$w configure -text $txt} else {catch {$w entryconfigure $i -label $txt}}
  }

  # recent xschem: the menu bar is a menu. xschem 3.4.x: the menu bar is a frame with menubuttons.
  proc menu {{tries 0}} {
    variable button
    if {![info exists ::has_x]} return
    hook
    set b [xschem get top_path].menubar
    if {![winfo exists $b]} {
      if {$tries > 0} {after 500 [list ::pdktrim::menu [expr {$tries - 1}]]}
      return
    }
    if {[winfo exists $b.pdktrim]} return
    if {[winfo class $b] eq {Menu}} {
      set m $b.pdktrim
      ::menu $m -tearoff 0
      if {[catch {$b insert Netlist cascade -label PDKtrim -menu $m}]} {$b add cascade -label PDKtrim -menu $m}
      set button [list cascade $b [$b index PDKtrim]]
    } else {
      set m $b.pdktrim.menu
      menubutton $b.pdktrim -text PDKtrim -menu $m -padx 3 -pady 0
      catch {$b.pdktrim configure -font [$b.simulation cget -font]}
      ::menu $m -tearoff 0
      if {[catch {pack $b.pdktrim -side left -after $b.simulation}]} {pack $b.pdktrim -side left}
      set button [list button $b.pdktrim]
    }
    $m add command -label {Trim PDK for this schematic} -command ::pdktrim::trim
    $m add command -label {Open trimmed model file} -command ::pdktrim::open_models
    ::menu $m.cache -tearoff 0
    $m add cascade -label {Cache} -menu $m.cache
    $m.cache add command -label {Show cache contents} -command ::pdktrim::show_cache
    $m.cache add command -label {Clear cache} -command ::pdktrim::clear_cache
    $m add separator
    $m add command -label {Estimate savings for 1000 simulations} -command ::pdktrim::compare
    $m add separator
    ::menu $m.subst -tearoff 0
    $m add cascade -label {Substitute full PDK with trimmed in} -menu $m.subst
    $m.subst add checkbutton -label {xschem Simulate button} -variable ::pdktrim::subst_sim -command ::pdktrim::save
    $m.subst add checkbutton -label {pdktrim-ngspice command in the terminal} -variable ::pdktrim::subst_term \
      -command ::pdktrim::terminal_cmd
    $m.subst add separator
    $m.subst add command -label {What is substituted and what is not} -command ::pdktrim::scope
    ::menu $m.ng -tearoff 0
    $m add cascade -label ngspice -menu $m.ng
    foreach n [concat system [ngspice_list]] {
      $m.ng add radiobutton -label [expr {$n eq {system} ? {The one xschem uses} : $n}] \
        -variable ::pdktrim::ng -value $n -command ::pdktrim::save
    }
    $m add command -label {Check installation} -command ::pdktrim::check
    $m add separator
    $m add command -label Help -command ::pdktrim::help
    label
    variable subst_sim
    if {$subst_sim} {puts {PDKtrim: substitution is on for the Simulate button.}}
  }
}
