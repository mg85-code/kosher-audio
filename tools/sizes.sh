#!/bin/bash
# sizes.sh: open Jewdio (v9) with different phone text/display sizes and screenshot Home and Browse.
java -jar bt.jar install-apks --apks=dl/v9.apks > out/install.txt 2>&1
adb shell wm density > out/density.txt; adb shell wm size > out/size.txt
D0=$(adb shell wm density | grep -o '[0-9]*' | tail -1)
for cfg in "1.0 $D0" "1.3 $D0" "1.0 $(( D0 * 115 / 100 ))" "1.3 $(( D0 * 115 / 100 ))"; do
  set -- $cfg; F=$1; DEN=$2; N="f${F}-d${DEN}"
  adb shell settings put system font_scale $F; adb shell wm density $DEN; sleep 3
  adb shell am force-stop app.jewdio.twa; adb shell am force-stop com.android.chrome; sleep 1
  adb shell am start -W -n app.jewdio.twa/.LauncherActivity > /dev/null 2>&1; sleep 12
  python3 tools/ui_tap.py '^Skip$' out >/dev/null 2>&1; sleep 2
  adb exec-out screencap -p > out/$N-home.png
  python3 tools/ui_tap.py '^Browse$' out >/dev/null 2>&1; sleep 4
  adb exec-out screencap -p > out/$N-browse.png
  python3 tools/ui_tap.py '^Home$' out >/dev/null 2>&1; sleep 1
done
adb shell settings put system font_scale 1.0; adb shell wm density reset
