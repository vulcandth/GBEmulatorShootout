"""Exploratory fork-only captures. This branch never deploys results."""
import json
import os
from pathlib import Path
import subprocess
import time
import traceback

import pyautogui
import win32gui

import main
import util
from test import CGB, DMG, SGB

tests = {str(t): t for t in main.tests}
emu, = main.load_emulators([os.environ['EMULATOR']])
output = {}
which = ("acid/which.gb (DMG)", "acid/which.gb (GBC)")
apu = ("samesuite/apu/channel_1/channel_1_align.gb",
       "samesuite/apu/channel_2/channel_2_duty.gb",
       "samesuite/apu/channel_3/channel_3_wave_ram_sync.gb",
       "samesuite/apu/channel_4/channel_4_delay.gb")
clock = tuple(n for n in tests if n.startswith('ax6/'))
sgb = tuple(n for n in tests if tests[n].model == SGB)
color = ("acid/cgb-acid2.gbc", "mooneye/misc/boot_regs-cgb.gb",
         "daid/ppu_scanline_bgp.gb (GBC)", "samesuite/dma/gbc_dma_cont.gb")
basic = ("blargg/cpu_instrs/01-special.gb", "mooneye/acceptance/div_timing.gb")
sound = ("blargg/dmg_sound/01-registers.gb", "blargg/cgb_sound/09-wave_read_while_on.gb")
original = emu.startProcess
def store(label, name, result, picture, **extra):
    record = dict(result=result, screenshot=util.imageToBase64(picture) if picture else '', **extra)
    output.setdefault(label, {})[name] = record
    with open('probe.json', 'w') as f:
        json.dump(output, f)
    print(label, name, result, str(extra)[:225], flush=True)
def runs(label, names):
    for name in names:
        try:
            result = emu.run(tests[name])
            if result is None:
                store(label, name, 'skipped', None)
            else:
                store(label, name, result.result, result.screenshot, time=result.runtime)
        except Exception:
            traceback.print_exc()
            store(label, name, 'error', None)
def start(name):
    test = tests[name]
    p = emu.startProcess(test.rom, model=test.model, required_features=test.required_features)
    if p is None:
        return
    started = time.monotonic()
    while not emu.isWindowOpen():
        if not emu.isProcessAlive(p) or time.monotonic()-started > 10:
            emu.endProcess(p)
            return
        time.sleep(.05)
    time.sleep(.8)
    return p
def bgb():
    def run_bgb(rom, *, model, required_features):
        system = {DMG: 0, CGB: 1, SGB: 2}[model]
        opts = dict(SystemMode=system, Speed=1, LoadRomWarnings=0, Width=160, Height=144,
                    DetectGBA=0, SoundOut="auto", BootromEnabled=0)
        opts.update(overrides)
        return subprocess.Popen(["emu/bgb/bgb.exe",
                                 *(arg for k,v in opts.items() for arg in ("-set", f"{k}={v}")),
                                 os.path.abspath(rom)], cwd="emu/bgb")
    emu.startProcess = run_bgb
    emu.speed = 1
    overrides = {}
    group = (which[1],) + apu + color[1:3] + sound[1:] + basic[1:]
    runs("normal-audio", group)
    for model in ('cgb', 'dmg'):
        util.download(f'https://gbdev.gg8.se/files/roms/bootroms/{model}_boot.bin',
                      f'emu/bgb/{model}_boot.bin')
    overrides = dict(BootromEnabled=1, CgbBootRom=os.path.abspath("emu/bgb/cgb_boot.bin"),
                     DmgBootRom=os.path.abspath("emu/bgb/dmg_boot.bin"), Speed=5, SoundOut="null")
    runs("hardware-boot", group + ("mooneye/acceptance/boot_div-dmgABCmgb.gb",
         "mooneye/acceptance/boot_hwio-dmgABCmgb.gb", "mooneye/acceptance/boot_regs-dmgABC.gb",
         "mooneye/misc/boot_div-cgbABCDE.gb"))
    overrides = dict(DetectGBA=1, Speed=10, SoundOut='null')
    runs("gba-control", group)
def nocash():
    runs("raw-pcm", apu)
    p = start(which[1])
    if p is None:
        return
    try:
        import ctypes as ct
        import win32con as con
        hwnd = util.findWindow(emu.title_check)
        win32gui.SetForegroundWindow(hwnd)
        pyautogui.press('f11')
        time.sleep(1)
        dialog = win32gui.GetForegroundWindow()
        title = win32gui.GetWindowText(dialog)
        def list_options(child, data):
            cls = win32gui.GetClassName(child)
            if 'combo' in cls.lower():
                choices = []
                for i in range(min(win32gui.SendMessage(child, con.CB_GETCOUNT, 0, 0), 50)):
                    size = win32gui.SendMessage(child, con.CB_GETLBTEXTLEN, i, 0)
                    if size >= 0:
                        s = ct.create_unicode_buffer(size+1)
                        win32gui.SendMessage(child, con.CB_GETLBTEXT, i, ct.addressof(s))
                        choices.append(s.value)
                data.append(choices)
        options = []
        win32gui.EnumChildWindows(dialog, list_options, options)
        store("settings", title, "UI", util.getScreenshot(lambda s: s == title) if title else None, options=options)
    finally:
        emu.endProcess(p)
def kigb():
    runs('raw-pcm',apu)
    ini = Path('emu/kigb/kigb.cfg')
    def launch(rom, *, model, required_features):
        new = ("SIZE_FACTOR = 1\nEMU_TYPE = %d\nPALETTE = 1\nGB_DEVICE = 1\n"
               "GBC_REAL_COLOR = 0\nSGB_BORDER = 0\nEMU_SPEED = 0\nMIX_FRAME = 0\n")
        ini.write_text(new % {DMG:1,CGB:2,SGB:4}[model])
        return subprocess.Popen(["emu/kigb/kigb.exe", os.path.abspath(rom)], cwd="emu/kigb")
    emu.startProcess = launch
    runs("unfiltered", which + color + sgb + basic + sound + clock)
def goomba():
    runs("model", which + color + sgb + basic + apu[:1])
    p = start(which[1])
    if p is None:
        return
    try:
        hwnd = util.findWindow(emu.title_check)
        win32gui.SetForegroundWindow(hwnd)
        pyautogui.keyDown('a')
        pyautogui.keyDown('s')
        time.sleep(.25)
        pyautogui.keyUp('s')
        pyautogui.keyUp('a')
        time.sleep(.5)
        store("menu", "configuration", "UI", util.getScreenshot(emu.title_check))
    finally:
        emu.endProcess(p)
def vba():
    if emu.name == 'VisualBoyAdvance-M':
        for f in Path("emulators").glob("vbam.*.ini"):
            f.write_bytes(f.read_bytes().replace(b"throttle=450", b"throttle=100"))
    else:
        emu.config = emu.config.replace("throttle=0", "throttle=64").replace("pauseWhenInactive=1", "pauseWhenInactive=0")
    runs('normal-speed', which + clock + sound + color[1:3] + basic + apu[:1])
def emmy():
    def batch(label, names):
        for name in names:
            try:
                p = start(name)
                if p is None:
                    store(label, name, 'skipped', None)
                    continue
                time.sleep(1.4)
                info = p.execute_script("""
                    return [document.hasFocus(), document.visibilityState,
                            window.gbc?.getMode(), window.gbc?.cpu?.stepCounter,
                            window.gbc?.getTitle(),
                            [...document.querySelectorAll('#emu-options button')].map(x=>x.className)];
                """)
                picture = emu.getScreenshot()
                log = [entry['message'][:260] for entry in p.get_log('browser') if entry['level']=='SEVERE']
                result = tests[name].checkResult(picture) or 'unmatched'
                store(label, name, result, picture, info=info, log=log[:4])
            except Exception:
                traceback.print_exc()
                store(label, name, 'error', None)
    sample = which + basic + ('blargg/cpu_instrs/04-op_r,imm.gb',) + apu[:1] + color[:2]
    batch("usual", sample*1)
    batch("repeat", sample)
    def prepare():
        emu.driver.get(emu.url)
        emu._wait(lambda driver: driver.execute_script("return document.readyState") == "complete")
        emu._ensure_settings_open()
        time.sleep(.4)
    emu._prepare_page = prepare
    batch("normal-speed", sample)
    runs("normal-clock", clock)
def simple():
    runs("sample", which + basic + sound + color + apu[:1] + clock)
def inspect_startup():
    for name in ("daid/stop_instr.gb (DMG)", "daid/stop_instr.gb (GBC)"):
        test = tests[name]
        p = emu.startProcess(test.rom, model=test.model, required_features=test.required_features)
        if p is None:
            continue
        try:
            start_time = time.monotonic()
            while not emu.isWindowOpen():
                if time.monotonic()-start_time > 25 or not emu.isProcessAlive(p):
                    raise RuntimeError("No test window")
                time.sleep(.02)
            emu.postWindowCreation()
            start_time = time.monotonic()
            previous = None
            best = None
            while time.monotonic()-start_time < emu.startup_time + 5 + test.runtime / emu.speed:
                time.sleep(.1)
                if not emu.isProcessAlive(p):
                    break
                picture = emu.getScreenshot()
                if picture is None:
                    continue
                current = test.checkResult(picture)
                if current and best is None:
                    best = time.monotonic()-start_time
                if previous is None or previous != (current or False):
                    store("first" if previous is None else "change", name, current or "unmatched", picture, time=time.monotonic()-start_time)
                previous = current or False
            if picture is not None:
                store("settled", name, current or "FAIL", picture, time=time.monotonic()-start_time, first_match=best)
        except Exception:
            traceback.print_exc()
        finally:
            emu.endProcess(p)
    if emu.name == "PyBoy":
        cpu = "blargg/cpu_instrs/11-op_a,(hl).gb"
        # Determine actual wall time including the boot ROM on a clean Windows CI runner.
        tests[cpu].runtime = 45
        runs("extended", (cpu, "blargg/cpu_instrs/10-bit_ops.gb"))
    if emu.name in ("Goomba", "No$gmb", "KiGB", "binjgb", "GambatteSpeedrun", "VisualBoyAdvance-M", "VisualBoyAdvance"):
        runs("raw-pcm", apu[:1] + apu[2:3])
def tap(key):
    if key=='down':
        # SDL distinguishes the extended arrow from the numeric keypad.
        import win32api, win32con
        win32api.keybd_event(win32con.VK_DOWN, 0x50, win32con.KEYEVENTF_EXTENDEDKEY, 0)
        time.sleep(.10)
        win32api.keybd_event(win32con.VK_DOWN, 0x50, win32con.KEYEVENTF_EXTENDEDKEY|win32con.KEYEVENTF_KEYUP, 0)
        time.sleep(.15)
        return
    pyautogui.keyDown(key)
    time.sleep(0.13)
    pyautogui.keyUp(key)
    time.sleep(0.15)

def goomba_ui():
    name = 'ashiepaws/bully.gb (DMG)'
    p = start(name)
    if p is None:
        return
    def screen(label):
        time.sleep(.3)
        store('goomba',label,'UI',util.getScreenshot(emu.title_check))
    try:
        hwnd=util.findWindow(emu.title_check)
        win32gui.SetForegroundWindow(hwnd)
        screen('initial')
        pyautogui.keyDown('a')
        pyautogui.keyDown('s')
        time.sleep(.24)
        pyautogui.keyUp('s')
        pyautogui.keyUp('a')
        time.sleep(.4)
        for _ in range(3):
            tap('down')
        screen('menu')
        tap('x')
        screen('settings')
        for _ in range(5):
            tap('down')
        for i in range(2):
            tap('x')
            screen('mode'+str(i))
        tap('z')
        screen('back')
        tap('down')
        tap('x')
        screen('speed')
        tap('z')
        screen('back2')
        for _ in range(5):
            tap('down')
        screen('restart')
        tap('x')
        time.sleep(3)
        screen('restarted')
    finally:
        emu.endProcess(p)

def nocash_ui():
    import win32process
    import win32con
    import ctypes
    ini = Path('emu/no$gmb/NO$GMB.INI')
    original_ini = ini.read_bytes()
    def take(label):
        time.sleep(.4)
        wins=[]
        def top(h, _):
            if not win32gui.IsWindowVisible(h) or win32process.GetWindowThreadProcessId(h)[1]!=pid:
                return
            wins.append(h)
        win32gui.EnumWindows(top,None)
        for i, h in enumerate(wins):
            cls=win32gui.GetClassName(h)
            x,y,x2,y2=win32gui.GetWindowRect(h)
            title=win32gui.GetWindowText(h)
            if x2<=x or y2<=y or x<0 or y<0:
                print('window',label,title,cls,(x,y,x2,y2))
                continue
            screen=pyautogui.screenshot(region=(x,y,min(x2-x,900),min(y2-y,700)))
            options=[]
            def child(w, _):
                if 'combo' in win32gui.GetClassName(w).lower():
                    values=[]
                    for j in range(min(win32gui.SendMessage(w,win32con.CB_GETCOUNT,0,0),40)):
                        size=win32gui.SendMessage(w,win32con.CB_GETLBTEXTLEN,j,0)
                        if size>=0:
                            t=ctypes.create_unicode_buffer(size+1)
                            win32gui.SendMessage(w,win32con.CB_GETLBTEXT,j,ctypes.addressof(t))
                            values.append(t.value)
                    options.append(values)
            win32gui.EnumChildWindows(h, child, None)
            store(label,str(i)+' '+title,'UI',screen,cls=cls,options=options)
    for mode in ('Color Gameboy','Standard Gameboy (fast)','Super Gameboy'):
        ini.write_bytes(original_ini.replace(b'Automatic, prefer CGB',mode.encode('ascii')))
        runs(mode, (which[1],color[0],'ashiepaws/bully.gb (DMG)'))
        if mode=='default':
            ini.write_bytes(b'')
        p=start(which[1])
        if p is None:
            continue
        try:
            hwnd=util.findWindow(emu.title_check)
            pid=win32process.GetWindowThreadProcessId(hwnd)[1]
            win32gui.SetForegroundWindow(hwnd)
            time.sleep(.4)
            take(mode)
            tap('f11')
            take(mode+'-options')
            tap('esc')
            if not emu.isProcessAlive(p):
                continue
            if win32gui.IsWindow(hwnd):
                x,y=win32gui.ClientToScreen(hwnd,(70,40))
                pyautogui.rightClick(x,y)
                take(mode+'-right')
                popup = win32gui.FindWindow('#32768', None)
                if popup and win32gui.IsWindowVisible(popup):
                    l,t,r,b=win32gui.GetWindowRect(popup)
                    pyautogui.click((l+r)//2,t+36)
                else:
                    tap('down')
                    tap('down')
                    tap('enter')
                time.sleep(.5)
                take('preferences')
                active = win32gui.GetForegroundWindow()
                if active and active!=hwnd and win32process.GetWindowThreadProcessId(active)[1]==pid:
                    x,y,_,_=win32gui.GetWindowRect(active)
                    pyautogui.click(x+36,y+44)
                    time.sleep(.3)
                    take(mode+'-emulation')
                    tap('f4')
                    take('hardware')
                tap('esc')
        finally:
            if emu.isProcessAlive(p):
                emu.endProcess(p)
                p.wait(5)
    ini.write_bytes(original_ini)

def bgb_timing():
    def run_bgb(rom, *, model, required_features):
        return subprocess.Popen(["emu/bgb/bgb.exe", "-set","SystemMode=0","-set","Speed=1",
            "-set","WaitloopDetect=0","-set","LoadRomWarnings=0","-set","Width=160",
            "-set","Height=144","-set","DetectGBA=0","-set","SoundOut=auto",os.path.abspath(rom)],
            cwd="emu/bgb")
    emu.startProcess = run_bgb
    emu.speed = 1
    runs('no-waitloop',tuple('mooneye/acceptance/'+t+'.gb' for t in (
        'add_sp_e_timing','call_cc_timing','call_timing','jp_timing','rst_timing','oam_dma_start','interrupts/ie_push')))
def cartridge_modes():
    import winreg
    key_path = r'Software\gambatte\gambatte_qt'
    names = tuple(n for n in tests if '/mbc1/' in n)
    for enabled in (0,1):
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_path + r'\misc') as key:
            winreg.SetValueEx(key, "multicartCompat", 0, winreg.REG_DWORD, enabled)
        group = names if enabled else tuple(n for n in names if '8Mb' in n)
        runs('multicart-'+str(enabled), group)
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_path) as key:
        winreg.SetValueEx(key, "rtc-mode", 0, winreg.REG_DWORD, 0)
    runs('wall-clock', clock)

def extra_dmg():
    # Additional DMG-only observations are distinct from the scored CGB runs.
    from copy import copy
    def launch(rom, *, model, required_features):
        assert model==DMG
        return subprocess.Popen(["emu/gameroy/gameroy.exe", "--screen-size","160x144",
            os.path.abspath(rom)],cwd="emu/gameroy")
    emu.startProcess = launch
    emu.speed = 1
    for n in ('samesuite/apu/div_write_trigger.gb', 'samesuite/apu/div_write_trigger_10.gb')+clock:
        t=copy(tests[n])
        t.model=DMG
        result=emu.run(t)
        store('additional-DMG',n+' (DMG)',result.result,result.screenshot,time=result.runtime)
def sgb_boot():
    import sys
    emu.sgb_border = True
    def launch(rom, *, model, required_features):
        return subprocess.Popen([sys.executable,'-m','pyboy','--dmg','--sgb-border',
                                 '-b',firmware,'-s','1',os.path.abspath(rom)],cwd="emu/pyboy")
    emu.startProcess = launch
    for system in ('sgb','sgb2'):
        firmware=system+'_boot.bin'
        util.download('https://gbdev.gg8.se/files/roms/bootroms/'+firmware,'emu/pyboy/'+firmware)
        runs(system,sgb)
def test_goomba_modes():
    # The two DMG targets whose cartridges also advertise CGB support.
    def classic():
        hwnd = util.findWindow(emu.title_check)
        win32gui.SetForegroundWindow(hwnd)
        time.sleep(1.2)
        pyautogui.keyDown('a')
        pyautogui.keyDown('s')
        time.sleep(.25)
        pyautogui.keyUp('s')
        pyautogui.keyUp('a')
        time.sleep(.4)
        # Other Settings > Game Boy. Cycle from Prefer GBC over SGB to GB.
        for count in (3,5):
            for _ in range(count):
                tap('down')
            tap('x')
        tap('x')
        tap('z')
        # Restart from the menu, as system selection applies on cartridge load.
        for _ in range(6):
            tap('down')
        tap('x')
        time.sleep(.5)
    emu.postWindowCreation=classic
    runs('classic', ('ashiepaws/bully.gb (DMG)','ashiepaws/strikethrough.gb',which[0]))

def sgb_delays():
    config=Path('emu/no$gmb/NO$GMB.INI')
    ini=config.read_bytes().replace(b'Automatic, prefer CGB',b'Super Gameboy')
    for setting in ('Ignore past transfers (fast)','Full Delays (as in reality)'):
        config.write_bytes(ini.replace(b'Ignore past transfers (fast)',setting.encode()))
        runs(setting,sgb)
def emmy_boot():
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support import expected_conditions as EC
    for tag in ('dmg','cgb'):
        util.download(f'https://gbdev.gg8.se/files/roms/bootroms/{tag}_boot.bin',
                      f'emu/emmy/{tag}_boot.bin')
    prepare_page = emu._prepare_page
    def prepare():
        prepare_page()
        button = (By.CSS_SELECTOR, f'button[title="{emu.hardware}"]')
        emu.driver.execute_cdp_cmd('Page.setInterceptFileChooserDialog',{'enabled':True})
        try:
            emu._wait(EC.element_to_be_clickable(button)).click()
            emu._wait_for_id('upload-boot-rom').send_keys(os.path.abspath('emu/emmy/'+emu.hardware.lower()+'_boot.bin'))
        finally:
            emu.driver.execute_cdp_cmd('Page.setInterceptFileChooserDialog',{'enabled':False})
        emu._wait(lambda d: 'toggled' in d.find_element(*button).get_attribute('class'))
        emu._set_option('Boot ROM',True)
    def launch(rom, *, model,required_features):
        emu.hardware=model
        return original(rom,model=model,required_features=required_features)
    emu._prepare_page=prepare
    emu.startProcess=launch
    group=tuple(n for n in tests if '/boot_' in n)+('ashiepaws/bully.gb (DMG)','ashiepaws/bully.gb (GBC)')
    runs('real-boot', which + group + basic + color[:1] + apu[:1])
def ares_colors():
    for name in which + ('daid/stop_instr.gb (DMG)', 'daid/stop_instr.gb (GBC)', 'acid/dmg-acid2.gb') + basic:
        t=tests[name]
        proc=original(t.rom,model=t.model,required_features=t.required_features)
        try:
            time.sleep(8)
            raw=util.getScreenshot(emu.title_check)
            store('native',name,'INFO',raw,colors=raw.convert("RGB").getcolors(16),size=raw.size)
        finally:
            proc.terminate()
            proc.wait(10)
def extended_blargg():
    # Blargg cases that were missing their final text in the regular run.
    # Check for genuine slow execution without putting probe scores on Pages.
    keys = {
        'Goomba': ('/cgb_sound/12-',),
        'KiGB': ('/mem_timing/', '/mem_timing-2/', '/instr_timing.', '/interrupt_time.'),
        'No$gmb': ('/instr_timing.', '/interrupt_time.', 'sound/04-', 'sound/05-'),
        'VisualBoyAdvance': ('/halt_bug.', '/interrupt_time.', 'sound/02-', 'sound/03-', 'sound/04-', 'sound/05-', 'sound/07-', 'sound/08-', 'sound/11-'),
        'VisualBoyAdvance-M': ('/interrupt_time.',),
    }
    names = [n for n in tests if n.startswith('blargg/') and any(s in n for s in keys[emu.name])]
    assert names
    for n in names:
        tests[n].runtime = 25 * emu.speed
    runs('extended', names)
def boot_checks():
    names = which + tuple(n for n in tests if '/boot_' in n) + basic + ('ashiepaws/bully.gb (DMG)', 'ashiepaws/bully.gb (GBC)', 'acid/cgb-acid2.gbc')
    if emu.name == 'mGBA':
        from unittest.mock import patch
        launch = subprocess.Popen
        def bios_args(args, **kw):
            return launch([args[0], '-C', 'useBios=1', '-C', 'skipBios=0', *options, *args[1:]], **kw)
        options=[]
        for prefix,tag in (('gb','dmg'),('gbc','cgb'),('sgb','sgb')):
            file=os.path.join(emu.path,tag+'_boot.bin')
            util.download(f'https://gbdev.gg8.se/files/roms/bootroms/{tag}_boot.bin',file)
            options.extend(['-C',prefix+'.bios='+os.path.abspath(file)])
        with patch('subprocess.Popen',bios_args):
            emu.startup_time=5.5
            runs('firmware', names + sgb + apu[:1])
    elif emu.name == 'ares':
        cfg=Path('emu/ares/settings.bml')
        cfg.write_bytes(cfg.read_bytes().replace(b'Fast: true',b'Fast: false'))
        emu.startup_time=5.5
        runs('firmware', names + apu[:1])
def kigb_boot():
    cfg=Path('emu/kigb/kigb.cfg')
    for tag in ('dmg','cgb'):
        util.download(f'https://gbdev.gg8.se/files/roms/bootroms/{tag}_boot.bin',f'emu/kigb/{tag}_rom.bin')
    p=start(which[0])
    try:
        time.sleep(1)
        store('settings',which[0],'INFO',emu.getScreenshot())
        hwnd=util.findWindow(emu.title_check)
        win32gui.SetForegroundWindow(hwnd)
        pyautogui.hotkey('alt','f4')
        time.sleep(1)
        if p.poll() is None:
            pyautogui.press('enter')
            time.sleep(1)
        print('Exit',p.poll())
    finally:
        if p.poll() is None:p.terminate()
    config=cfg.read_text(encoding='latin-1')
    keys=[s.split('=')[0].strip() for s in config.splitlines() if '=' in s and ('BOOT' in s.upper() or 'BIOS' in s.upper())]
    print('KiGB settings:',[s.split('=')[0] for s in config.splitlines() if '=' in s][:80])
    print('Boot settings:',[s for s in config.splitlines() if s.split('=')[0].strip() in keys])
    if not keys:
        keys=['BOOT_ROM']
    def with_bios(rom,*,model,required_features):
        data=("SIZE_FACTOR = 1\nEMU_TYPE = %d\nPALETTE = 1\nGB_DEVICE = 1\n"
              "GBC_REAL_COLOR = 1\nSGB_BORDER = 0\nEMU_SPEED = 2\n") % {DMG:1,CGB:2,SGB:4}[model]
        for key in keys:
            if ('CGB' in key or 'GBC' in key) and model==DMG: continue
            data+=f'{key} = {flag}\n'
        cfg.write_text(data)
        return subprocess.Popen(["emu/kigb/kigb.exe", os.path.abspath(rom)], cwd="emu/kigb")
    emu.startProcess=with_bios
    emu.startup_time=4
    for flag in (1,2):
        runs('Boot-'+str(flag),which+tuple(n for n in tests if '/boot_' in n)+basic)
def emmy_counter():
    # Only observe Emmy's own published step counter, display and error messages.
    names=('cpp/rtc-invalid-banks-test.gb', 'ashiepaws/bully.gb (GBC)', basic[1], 'daid/speed_switch_timing_div.gbc',
        'mealybug-tearoom-tests/ppu/m3_window_timing.gb (DMG)')
    inspect = """
    const steps = window.gbc?.cpu?.stepCounter;
    const stats = document.querySelector('#emu-stats > div:first-child');
    return {steps:steps ?? null, stats:stats?.textContent ?? '', active:!!window.gbc};
    """
    for i,name in enumerate((names[0],)*6 + names[1:] + (basic[1],)*5):
        t=tests[name]
        emu._reset_session()
        emu._wait_for_id({DMG:'dmg-mode',CGB:'cgb-mode'}[t.model],clickable=True).click()
        emu.driver.get_log('browser')
        emu._wait_for_id('rom-input').send_keys(os.path.abspath(t.rom))
        time.sleep(.32)
        early=emu.driver.execute_script(inspect)
        time.sleep(1.34)
        late=emu.driver.execute_script(inspect)
        pic=emu.getScreenshot()
        errors=[l['message'][:160] for l in emu.driver.get_log('browser') if l.get('level')=='SEVERE']
        print('Readout',i,name,early,late,errors[:1],flush=True)
        store('attempt-'+str(i),name,t.checkResult(pic) or 'unmatched',pic,early=early,late=late,errors=errors[:1])
if __name__ == '__main__':
    emu.setup()
    try:
        emmy_counter()
    finally:
        emu.undoSetup()
