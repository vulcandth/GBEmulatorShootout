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
if __name__ == '__main__':
    emu.setup()
    try:
        inspect_startup()
    finally:
        emu.undoSetup()
