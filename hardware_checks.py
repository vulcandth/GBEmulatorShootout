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

def compare_bgb(group=None):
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
            runs('DetectGBA='+str(flag), group or color_cases + (which[0],basic[1]) + sgb)

def sameboy_profiles(group=color_cases,revisions=('cgb-c','cgb-d','cgb-e')):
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
        for revision in revisions:
            runs(revision,group[:1])
            from coverage_probe import output
            if not output[revision][group[0]]['screenshot']:
                raise RuntimeError('No model diagnostic for '+revision)
            runs(revision,group[1:])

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
        if not title or 'control panel' not in title.lower():
            pyautogui.press('esc')
            x,y=win32gui.ClientToScreen(hwnd,(23,23))
            pyautogui.rightClick(x,y)
            time.sleep(.28)
            pyautogui.press('o')
            title=capture('menu')
        if title and 'control panel' in title.lower():
            panel = win32gui.GetForegroundWindow()
            x,y,x2,y2=win32gui.GetWindowRect(panel)
            pyautogui.click(x+int((x2-x)*.38),y+int((y2-y)*.115))
            capture('system')
            for i in range(1,9):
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

def register_cases():
    from test import PCM
    controls = ('acid/cgb-acid2.gbc','blargg/cgb_sound/01-registers.gb','samesuite/dma/gbc_dma_cont.gb')
    pcm = tuple(n for n in color_cases if PCM in tests[n].required_features)
    assert len(pcm)==57
    assert PCM not in emu.features
    runs('controls', controls)
    # Only this experiment bypasses feature filtering in main. Keep every
    # original ROM, feature request, model selection and reference unchanged.
    runs('all-pcm',pcm)

def gameroy_modes():
    from copy import copy
    runs('control', (which[0], 'acid/dmg-acid2.gb'))
    for n in ('acid/cgb-acid2.gbc','acid/cgb-acid-hell.gbc','blargg/cgb_sound/01-registers.gb'):
        # The runner accepts DMG only. Record its actual reaction to native
        # Color cartridges as a negative control. Do not create CGB scores.
        tests[n]=copy(tests[n])
        tests[n].model=DMG
        runs('mono-hardware', (n,))

def timing_controls():
    from copy import copy
    from testroms import mealybug as m
    from util import compareImage
    cgb_d = {t.rom: t for t in m.cgbds}
    names=[]
    for case in m.cgbcs:
        alt = cgb_d.get(case.rom)
        if not alt or compareImage(case.pass_result[0],alt.pass_result[0]):
            continue
        # Wait until the end regardless of which model the first frames resemble.
        t = copy(case)
        t.early_exit = False
        name = Path(t.rom).name
        tests[name] = t
        names.append(name)
    assert len(names)==7
    return (which[1],) + tuple(names)

def bgb_timing_controls():
    compare_bgb(timing_controls())
    bgb_options()

def sameboy_timing_controls():
    sameboy_profiles(timing_controls(),('cgb-c','cgb-d','cgb-e','agb-a'))

def frequency_checks():
    from test import PCM, Test
    assert PCM in emu.features
    group = [which[1]]
    for suffix in ('cgb0BC', 'cgbDE', 'A'):
        name = f'samesuite/apu/channel_1/channel_1_freq_change_timing-{suffix}.gb'
        # Read the ROM's own verdict on the final frame. Two variants do not
        # have reference screenshots. Never share the DE reference with them.
        tests[name] = Test(name, model=CGB, runtime=1.5, required_features=(PCM,), early_exit=False)
        group.append(name)
    if emu.name == 'bgb':
        compare_bgb(group)
    elif emu.name == 'SameBoy':
        sameboy_profiles(group, ('cgb-c', 'cgb-d', 'cgb-e', 'agb-a'))
    else:
        runs('adapter', group)

def mgba_options_without_hybrid(launch):
    def original_options(args, **kw):
        # Recreate the old control by omitting the two hybrid options.
        kept = [args[0]]
        for i in range(1, len(args)-1, 2):
            if not args[i+1].startswith(('cgb.hybridModel=', 'cgb.sgbModel=')):
                kept.extend(args[i:i+2])
        return launch([*kept, args[-1]], **kw)
    return original_options

def mgba_launch():
    import util
    from coverage_probe import clock
    describe(Path(emu.path)/'mgba-sdl.exe')
    launch = subprocess.Popen
    firmware = []
    def set_options(args, **kw):
        return launch([*args[:-1], *firmware, args[-1]], **kw)
    mixed = tuple(n for n in tests if n.startswith('ashiepaws/'))
    controls = which + mixed + (color[0], apu[0], color[-1])
    with patch('subprocess.Popen', mgba_options_without_hybrid(launch)):
        runs('original', controls)
    with patch('subprocess.Popen', set_options):
        runs('hybrid', controls)
        firmware = ['-C', 'useBios=1', '-C', 'skipBios=0']
        for name, model in [('gb', 'dmg'), ('gbc', 'cgb')]:
            path = Path(emu.path)/(model+'_boot.bin')
            util.download(f'https://gbdev.gg8.se/files/roms/bootroms/{model}_boot.bin',str(path))
            firmware += ['-C', name+'.bios='+str(path.resolve())]
        emu.startup_time = 5.5
        runs('hybrid-boot', controls)
        firmware = ['-C', 'fpsTarget='+str(4194304/70224), '-C','audioSync=1', '-C','videoSync=0']
        runs('hardware-rate', clock+('cpp/latch-rtc-test.gb','cpp/rtc-invalid-banks-test.gb'))

def ares_saves():
    from coverage_probe import clock
    paths = Path('emu/ares')
    group = clock + tuple(n for n in tests if n.startswith('cpp/') and ('rtc' in n or 'mbc' in n))
    launch = subprocess.Popen
    def sidecars():
        print('Save files', [(f.name,f.stat().st_size) for f in paths.rglob('*')
            if f.is_file() and f.suffix.lower() in ('.ram','.rtc','.sav','.srm')],flush=True)
    def separate(args,**kw):
        rom = Path(args[-1])
        # ares replaces the window title with the cartridge's filename.
        # Keep the substring that the stock adapter uses to find its window.
        dest = rom.with_name(f'ares-isolated-{len(files)}'+rom.suffix)
        files.append(dest)
        shutil.copyfile(rom,dest)
        return launch([*args[:-1],str(dest)],**kw)
    files = []
    for n in group:
        runs('shared', (n,))
        sidecars()
    with patch('subprocess.Popen', separate):
        for n in group:
            runs('isolated', (n,))
            sidecars()

def gameroy_realtime():
    group = [
        'blargg/oam_bug/2-causes.gb',
        'blargg/oam_bug/4-scanline_timing.gb',
        'blargg/oam_bug/5-timing_bug.gb',
        'blargg/oam_bug/8-instr_effect.gb',
        'daid/ppu_scanline_bgp.gb (DMG)',
        'daid/stop_instr.gb (DMG)',
        'ashiepaws/bully.gb (DMG)',
        'ashiepaws/strikethrough.gb',
        'cpp/rtc-invalid-banks-test.gb',
        'cpp/latch-rtc-test.gb',
        'mealybug-tearoom-tests/ppu/m3_lcdc_bg_en_change.gb (DMG)',
        'mealybug-tearoom-tests/ppu/m3_lcdc_obj_en_change.gb (DMG)',
        'mealybug-tearoom-tests/ppu/m3_lcdc_obj_en_change_variant.gb (DMG)',
        'mealybug-tearoom-tests/ppu/m3_lcdc_obj_size_change.gb (DMG)',
        'mealybug-tearoom-tests/ppu/m3_lcdc_obj_size_change_scx.gb (DMG)',
        'mealybug-tearoom-tests/ppu/m3_lcdc_win_en_change_multiple.gb (DMG)',
        'mealybug-tearoom-tests/ppu/m3_lcdc_win_en_change_multiple_wx.gb (DMG)',
        'mealybug-tearoom-tests/ppu/m3_scx_high_5_bits.gb (DMG)',
        'mealybug-tearoom-tests/ppu/m3_scy_change.gb (DMG)',
    ]
    launch = subprocess.Popen
    def normal(args,**kw):
        assert '--frame-skip' in args
        return launch([arg for arg in args if arg != '--frame-skip'],**kw)
    emu.speed = 1
    with patch('subprocess.Popen', normal):
        runs('realtime', [which[0], 'acid/dmg-acid2.gb', basic[1]] + group)

def vba_capture():
    import time
    from copy import copy
    import pyautogui
    import win32gui
    import win32process
    from PIL import Image
    import util
    from coverage_probe import start, store
    describe('emu/vba/VisualBoyAdvance-SDL.exe')
    folder = Path('emu/vba')
    config = emu.config.replace('video=0','video=1').replace('borderOn=1','borderOn=0')
    for scale in (2,1,3):
        emu.config = config.replace('video=1',f'video={scale-1}').replace('disableStatus=0','disableStatus=1')
        for i,name in enumerate(('daid/stop_instr_gbc_mode3.gb','acid/dmg-acid2.gb',color[0],
                                'blargg/cpu_instrs/04-op_r,imm.gb', 'samesuite/apu/channel_1/channel_1_restart.gb',
                                'ashiepaws/strikethrough.gb')):
            case = copy(tests[name])
            prefix = f'screen-{scale}x-{i}'
            dest = folder/(prefix+Path(case.rom).suffix)
            shutil.copyfile(case.rom,dest)
            case.rom = str(dest)
            tests[name]=case
            p = start(name)
            assert p
            try:
                time.sleep(2.5 if name.startswith('blargg') else .95)
                screen = util.getScreenshot(emu.title_check)
                store(f'window-{scale}',name,'INFO',screen,size=screen.size)
                hwnd = win32gui.GetForegroundWindow()
                if win32process.GetWindowThreadProcessId(hwnd)[1] != p.pid:
                    raise RuntimeError('SDL window lost foreground')
                pyautogui.keyDown('f12')
                time.sleep(.15)
                pyautogui.keyUp('f12')
                time.sleep(.42)
                native=list(folder.glob(prefix+'*.png'))+list(folder.glob(prefix+'*.bmp'))
                if native:
                    with Image.open(sorted(native)[-1]) as image:
                        store(f'native-{scale}',name,'INFO',image.convert('RGB'),size=image.size)
                else:
                    print('No native screenshot',prefix,[p.name for p in folder.glob('*.png')][:3])
            finally:
                emu.endProcess(p)

def color_controls():
    if emu.name == 'SameBoy':
        sameboy_profiles(color_cases, ('agb-a',))
        return
    assert emu.name == 'bgb'
    describe('emu/bgb/bgb.exe')
    launch = subprocess.Popen
    def realtime(args,**kw):
        assert 'detectgba=0' in args and 'SystemMode=1' in args
        shutil.copyfile('emulators/bgb.ini','emu/bgb/bgb.ini')
        args = args.copy()
        args[args.index('SoundOut=null')]='SoundOut=auto'
        return launch([*args[:-1], '-set','WaitloopDetect=0',args[-1]], **kw)
    emu.speed = 1
    with patch('subprocess.Popen',realtime):
        runs('realtime',color_cases)

def vba_border():
    from copy import copy
    import time
    import pyautogui
    from PIL import Image
    import win32gui
    import win32process
    import util
    from coverage_probe import start, store
    describe('emu/vba/VisualBoyAdvance-SDL.exe')
    folder = Path('emu/vba')
    emu.config = emu.config.replace('video=1','video=0').replace('disableStatus=0','disableStatus=1').replace('borderOn=0','borderOn=1')
    selected = which + ('daid/stop_instr_gbc_mode3.gb','acid/dmg-acid2.gb',color[0],
                         'blargg/cpu_instrs/04-op_r,imm.gb','samesuite/apu/channel_1/channel_1_restart.gb',
                         'ashiepaws/strikethrough.gb') + sgb
    selected += tuple(n for n in tests if n.startswith('mealybug-tearoom-tests/'))
    for i,name in enumerate(selected):
        case = copy(tests[name])
        prefix = f'border-{i}-'
        dest = folder/(prefix+Path(case.rom).suffix)
        shutil.copyfile(case.rom,dest)
        case.rom = str(dest)
        tests[name]=case
        p = start(name)
        assert p
        try:
            time.sleep(2.5 if name.startswith('blargg') else .95)
            screen = util.getScreenshot(emu.title_check)
            store('window',name,'INFO',screen,size=screen.size)
            if screen.size==(256,224):
                frame=screen.crop((48,41,208,185))
                store('center',name,case.checkResult(frame) or case.getDefaultResult(),frame)
            hwnd = win32gui.GetForegroundWindow()
            if win32process.GetWindowThreadProcessId(hwnd)[1] != p.pid:
                raise RuntimeError('SDL window lost foreground')
            pyautogui.keyDown('f12')
            time.sleep(.15)
            pyautogui.keyUp('f12')
            time.sleep(.42)
            native=list(folder.glob(prefix+'*.png'))+list(folder.glob(prefix+'*.bmp'))
            if native:
                with Image.open(sorted(native)[-1]) as image:
                    store('native',name,'INFO',image.convert('RGB'),size=image.size)
        finally:
            emu.endProcess(p)

def stop_mode3():
    from copy import copy
    import time
    from coverage_probe import store
    name = 'daid/stop_instr_gbc_mode3.gb'
    case = copy(tests[name])
    # PASS is drawn before the CPU executes STOP. Record the first match and
    # the final image independently, using the existing runner's time budget.
    case.early_exit = False
    check = case.checkResult
    first = []
    def observe(frame):
        result = check(frame)
        if result and not first:
            first.append((result,frame.copy(),time.monotonic()))
        return result
    case.checkResult = observe
    for trial in (1,2,3):
        first.clear()
        begin = time.monotonic()
        result = emu.run(case)
        if first:
            verdict,frame,when=first[0]
            store('first',str(trial),verdict,frame,time=when-begin)
        store('final',str(trial),result.result,result.screenshot,time=time.monotonic()-begin)

def color_ppu():
    from copy import copy
    from testroms import mealybug
    # Retain both C and D reference sets for offline comparison. Record one
    # final frame per ROM. A match on the C image has no scoring effect.
    common = {t.rom for t in mealybug.cgbds}
    names = []
    for item in mealybug.cgbcs:
        if item.rom in common:
            name = Path(item.rom).name
            tests[name] = copy(item)
            tests[name].early_exit = False
            names.append(name)
    assert len(names) == len(common) == 20
    runs('hardware', (which[1],))
    runs('comparison', names)

def mgba_frames():
    from coverage_probe import start, store
    import time
    describe(Path(emu.path)/'mgba-sdl.exe')
    name='mealybug-tearoom-tests/ppu/m3_window_timing_wx_0.gb (DMG)'
    assert Path(tests[name].rom).read_bytes()[0x143] == 0
    launch = subprocess.Popen
    for trial in range(1,4):
        for profile,func in [('original',mgba_options_without_hybrid(launch)),('hybrid',launch)]:
            with patch('subprocess.Popen',func):
                p=start(name)
            assert p
            try:
                records={}
                started=time.monotonic()
                while time.monotonic()-started < 7.5:
                    frame=emu.getScreenshot()
                    assert frame and frame.size==(160,144)
                    signature=hashlib.sha256(frame.convert('RGB').tobytes()).hexdigest()
                    record=records.setdefault(signature,[frame,[]])
                    record[1].append(round(time.monotonic()-started,3))
                    time.sleep(.083)
                for signature,(frame,times) in records.items():
                    store(f'{profile}-{trial}',signature,tests[name].checkResult(frame) or 'FAIL',
                          frame,observed=times)
            finally:
                emu.endProcess(p)

if __name__ == '__main__':
    check = {
        'frequency': frequency_checks,
        'color': {'bgb': compare_bgb, 'SameBoy': sameboy_profiles}.get(emu.name),
        'graphics': {'bgb': bgb_timing_controls, 'SameBoy': sameboy_timing_controls}.get(emu.name),
        'monochrome': gameroy_modes,
        'vba-capture': vba_capture,
        'controls': color_controls,
        'vba-border': vba_border,
        'stop-mode3': stop_mode3,
        'color-ppu': color_ppu,
        'mgba-frames': mgba_frames,
        'adapter': {'mGBA': mgba_launch, 'ares': ares_saves, 'gameroy': gameroy_realtime}.get(emu.name),
        'registers': register_cases,
    }.get(os.environ['TEST_NAME'])
    if not check:
        raise ValueError(f'No hardware diagnostic registered for {emu.name}')
    emu.setup()
    try:
        check()
    finally:
        emu.undoSetup()
