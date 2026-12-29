"""Fork-only paired hardware checks. All scores are diagnostic, with no Pages job."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
from unittest.mock import patch

import win32api
from coverage_probe import (emu, tests, runs, which, basic, apu, color, sgb, CGB, DMG, SGB)

color_cases = tuple(n for n,t in tests.items() if t.model == CGB)
assert len(color_cases) == 94

def describe(exe):
    p = Path(exe)
    try:
        v = win32api.GetFileVersionInfo(str(p.resolve()),'\\')
    except Exception:
        v = dict(FileVersionMS=0, FileVersionLS=0)
    ms, ls = v['FileVersionMS'],v['FileVersionLS']
    description = dict(exe=p.name, version=f"{ms>>16}.{ms&65535}.{ls>>16}.{ls&65535}",
                       sha256=hashlib.sha256(p.read_bytes()).hexdigest())
    print('Version',description,flush=True)
    Path('binary.json').write_text(json.dumps(description))

def compare_bgb():
    describe('emu/bgb/bgb.exe')
    launch = subprocess.Popen
    def set_detection(args,**kw):
        if args[0].lower().endswith('bgb.exe'):
            i = args.index('detectgba=0')
            args = args.copy()
            args[i] = 'detectgba=' + str(flag)
            shutil.copyfile('emulators/bgb.ini','emu/bgb/bgb.ini')
        return launch(args,**kw)
    with patch('subprocess.Popen', set_detection):
        for flag in (0,1):
            runs('DetectGBA='+str(flag), color_cases + (which[0],basic[1]) + sgb)

def sameboy_profiles():
    describe('emu/sameboy/sameboy.exe')
    directory = Path('emu/sameboy')
    for file in sorted(directory.glob('cgb*boot.bin')):
        print('CGB boot',file.name,hashlib.sha256(file.read_bytes()).hexdigest())
    launch = subprocess.Popen
    def set_model(args, **kw):
        if args[0].lower().endswith('sameboy.exe'):
            args = [args[0],'--model',revision,*args[1:]]
        return launch(args,**kw)
    with patch('subprocess.Popen',set_model):
        for revision in ('cgb-c','cgb-d','cgb-e'):
            runs(revision,color_cases[:1])
            from coverage_probe import output
            if not output[revision][color_cases[0]]['screenshot']:
                raise RuntimeError('No model diagnostic for '+revision)
            runs(revision,color_cases[1:])

def bgb_options():
    import time
    import pyautogui
    import win32gui
    import win32process
    from coverage_probe import start, store
    import util
    describe('emu/bgb/bgb.exe')
    p = start(which[1])
    assert p
    try:
        hwnd = util.findWindow(emu.title_check)
        win32gui.SetForegroundWindow(hwnd)
        def capture(label):
            time.sleep(.4)
            win = win32gui.GetForegroundWindow()
            if win32process.GetWindowThreadProcessId(win)[1] != p.pid:
                print('BGB lost foreground',label)
                return None
            x,y,x2,y2=win32gui.GetWindowRect(win)
            name = win32gui.GetWindowText(win)
            if min(x,y) < 0 or x2-x>1250 or y2-y>960: return None
            img=pyautogui.screenshot(region=(x,y,x2-x,y2-y))
            store('windows',label,'INFO',img,title=name,size=img.size)
            return name
        pyautogui.press('f11')
        title=capture('options')
        if not title or 'option' not in title.lower():
            pyautogui.press('esc')
            x,y=win32gui.ClientToScreen(hwnd,(23,23))
            pyautogui.rightClick(x,y)
            time.sleep(.28)
            pyautogui.press('o')
            title=capture('menu')
        if title and 'option' in title.lower():
            for i in range(1,18):
                pyautogui.hotkey('ctrl','tab')
                if not capture(f'options {i}'): break
            pyautogui.press('esc')
            time.sleep(.25)
        win32gui.PostMessage(hwnd,0x10,0,0)
        try: p.wait(4)
        except subprocess.TimeoutExpired: p.terminate()
        ini=Path('emu/bgb/bgb.ini').read_text(encoding='latin-1')
        keys=[line.split('=')[0] for line in ini.splitlines() if '=' in line]
        print('Option keys',sorted(set(keys)),flush=True)
    finally:
        if p.poll() is None:p.terminate()

if __name__ == '__main__':
    check = {'bgb': bgb_options, 'SameBoy': sameboy_profiles}.get(emu.name)
    if not check:
        raise ValueError(f'No hardware diagnostic registered for {emu.name}')
    emu.setup()
    try:
        check()
    finally:
        emu.undoSetup()
