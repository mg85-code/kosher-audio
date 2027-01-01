# Tap the first on-screen element whose text or description matches a pattern.
import re, subprocess, sys, time
pat = re.compile(sys.argv[1], re.I)
for attempt in range(6):
    subprocess.run(["adb","shell","uiautomator","dump","/sdcard/ui.xml"], capture_output=True)
    xml = subprocess.run(["adb","shell","cat","/sdcard/ui.xml"], capture_output=True, text=True).stdout
    for m in re.finditer(r'<node [^>]*>', xml):
        n = m.group(0)
        t = (re.search(r' text="([^"]*)"', n) or [None,""])[1]; d = (re.search(r'content-desc="([^"]*)"', n) or [None,""])[1]
        if pat.search(t) or pat.search(d):
            x1,y1,x2,y2 = map(int, re.search(r'bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', n).groups())
            subprocess.run(["adb","shell","input","tap",str((x1+x2)//2),str((y1+y2)//2)])
            print("tapped", repr(t or d)); sys.exit(0)
    time.sleep(3)
print("NOT FOUND", sys.argv[1]); open((sys.argv[2] if len(sys.argv)>2 else "out")+"/ui-last.xml","w").write(xml)
