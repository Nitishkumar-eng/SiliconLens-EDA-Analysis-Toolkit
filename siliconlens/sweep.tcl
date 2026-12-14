# Run in Yosys. Every configuration starts from the same parsed RTL.
yosys read_verilog $::env(LENS_RTL)
yosys design -save original
foreach width [split $::env(LENS_WIDTHS) ,] {
    foreach depth [split $::env(LENS_DEPTHS) ,] {
        yosys design -load original
        yosys chparam -set DATA_WIDTH $width -set DEPTH $depth $::env(LENS_TOP)
        yosys synth -top $::env(LENS_TOP) -noabc
        yosys check -assert
        yosys tee -o [file join $::env(LENS_OUT) w${width}d${depth}.txt] stat
    }
}
