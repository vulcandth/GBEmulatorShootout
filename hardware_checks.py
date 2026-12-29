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

if __name__ == '__main__':
    check = {'bgb': compare_bgb, 'SameBoy': sameboy_profiles}.get(emu.name)
    if not check:
        raise ValueError(f'No hardware diagnostic registered for {emu.name}')
    emu.setup()
    try:
        check()
    finally:
        emu.undoSetup()
