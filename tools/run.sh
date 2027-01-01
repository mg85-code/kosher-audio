#!/bin/bash
# run.sh <apks file> <out dir>: install (over any current version), open, play, record crashes.
APKS=$1; O=$2; mkdir -p $O
adb shell getprop ro.build.version.release > $O/android.txt
java -jar bt.jar install-apks --apks=dl/$APKS > $O/install.txt 2>&1
adb shell dumpsys package app.jewdio.twa | grep -E "versionCode|versionName" > $O/version.txt
adb shell dumpsys package com.android.chrome | grep -m1 versionName > $O/chrome.txt
adb logcat -c
adb shell am force-stop app.jewdio.twa; adb shell am force-stop com.android.chrome
adb shell am start -W -n app.jewdio.twa/.LauncherActivity > $O/start.txt 2>&1
sleep 2; adb exec-out screencap -p > $O/1-open.png
sleep 15; adb exec-out screencap -p > $O/2-after15s.png
W=$(adb shell wm size | grep -o '[0-9]*x[0-9]*' | tail -1); X=$(( ${W%x*} / 2 )); HH=${W#*x}
python3 tools/ui_tap.py 'Swipe up to open|Open Jewdio' $O > $O/steps.txt 2>&1; sleep 3
python3 tools/ui_tap.py '^Skip$' $O >> $O/steps.txt 2>&1; sleep 4
adb exec-out screencap -p > $O/3-home.png
W=$(adb shell wm size | grep -o '[0-9]*x[0-9]*' | tail -1); WW=${W%x*}; HH=${W#*x}
adb shell input tap $(( WW * 105 / 400 )) $(( HH * 425 / 800 )); echo tapped-first-tile >> $O/steps.txt; sleep 6
adb exec-out screencap -p > $O/3b-episode.png
python3 tools/ui_tap.py '^(Play|Listen|Resume|Play episode)' $O >> $O/steps.txt 2>&1
adb shell uiautomator dump /sdcard/u2.xml >/dev/null 2>&1; adb shell cat /sdcard/u2.xml > $O/ui-after-play.xml
sleep 20; adb exec-out screencap -p > $O/4-playing.png
adb shell dumpsys media_session > $O/media-full.txt; grep -iE "state=PlaybackState" $O/media-full.txt | grep -c "PLAYING" > $O/media.txt
adb shell dumpsys audio | grep -iE "AudioPlaybackConfiguration.*(started|state:started)" | head -10 > $O/audio.txt
adb shell input keyevent KEYCODE_HOME; sleep 2
adb shell am start -W -n app.jewdio.twa/.LauncherActivity > $O/start-again.txt 2>&1
sleep 6; adb exec-out screencap -p > $O/5-reopen.png
adb shell pm get-app-links app.jewdio.twa > $O/applinks.txt 2>&1
adb shell dumpsys activity activities | grep -E "topResumedActivity|mResumedActivity" > $O/top.txt
adb logcat -d -b crash > $O/crash.txt
adb logcat -d -v brief | grep -E "AndroidRuntime|FATAL|jewdio|TrustedWebActivity|TwaLauncher|verif" | head -300 > $O/logcat-key.txt
