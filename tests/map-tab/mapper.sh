#!/bin/bash
# mapper.sh file out.png display
export DISPLAY=:$3 HOME=/tmp/h$3; rm -rf $HOME; mkdir -p $HOME; Xvfb :$3 -screen 0 1500x950x24 >/dev/null 2>&1 & X=$!
sleep 1; Mapper "$1" >/tmp/mapper$3.log 2>&1 & M=$!; sleep 7; import -window root "${2%.png}_a.png"; xdotool key Return; sleep .5; xdotool search --name "Mapper" windowmove 0 0 windowsize 1500 950; sleep 1.5; xdotool key ${4:-F4}; sleep 1.5; import -window root "$2"; kill $M $X 2>/dev/null; wait 2>/dev/null; true
