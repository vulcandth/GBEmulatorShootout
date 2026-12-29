"""Offline launch checks for the fork's captured evidence.

Run from a Shootout root. The checkout in the current directory provides
the adapters under test, so the same checks can be used on the proposed branch.
No emulator, ROM, browser or network service is launched.
"""
import argparse
import base64
from io import BytesIO
import json
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image

sys.path.insert(0, str(Path.cwd()))

from emulator import Emulator
from emulators import bgb, mgba, vba
from main import tests
from test import CGB, DMG, SGB

CASES = {test.name: test for test in tests}
STOP = 'daid/stop_instr_gbc_mode3.gb'


def load(path):
    return json.loads(path.read_bytes())


def picture(record):
    with Image.open(BytesIO(base64.b64decode(record['screenshot'], validate=True))) as image:
        return image.convert('RGB')


def check_launches():
    m = mgba.MGBA()
    m.path = 'dummy'
    b = bgb.BGB()
    systems = {DMG: 0, CGB: 1, SGB: 2}
    with patch('subprocess.Popen') as create:
        for test in CASES.values():
            options = dict(model=test.model, required_features=test.required_features)
            m.startProcess(test.rom, **options)
            command = create.call_args.args[0]
            assert command[-1] == str(Path(test.rom).resolve())
            args = [v for i, v in enumerate(command) if i and command[i-1] == '-C']
            for key in ('gb.model', 'cgb.model', 'sgb.model', 'cgb.hybridModel', 'cgb.sgbModel'):
                assert [v for v in args if v.startswith(key + '=')] == [key + '=' + test.model]
            b.startProcess(test.rom, **options)
            command = create.call_args.args[0]
            settings = [v.lower() for i, v in enumerate(command) if i and command[i-1] == '-set']
            assert [v for v in settings if v.startswith('detectgba=')] == ['detectgba=0']
            assert f'systemmode={systems[test.model]}' in settings
        assert create.call_count == 2 * len(CASES)
    print(f'BGB and mGBA model requests checked on {len(CASES)} tests each')


def check_viewport(runs):
    data = load(runs / '52423061200' / 'VisualBoyAdvance-results' / 'probe.json')
    settings = Path('emulators/VisualBoyAdvance.cfg').read_text(encoding='ascii').splitlines()
    assert {'video=0', 'borderOn=1', 'filter=0', 'disableStatus=1'} <= set(settings)
    runner = vba.VBA()
    assert len(data['window']) == 35 and len(data['native']) == 34
    with patch.object(vba, 'getScreenshot') as frame:
        for invalid in (None, Image.new('RGB', (0, 0)), Image.new('RGB', (256, 223))):
            frame.return_value = invalid
            assert runner.getScreenshot() is None
        for name, record in data['window'].items():
            frame.return_value = picture(record)
            got = runner.getScreenshot()
            assert got.size == (160, 144)
            assert got.tobytes() == picture(data['center'][name]).tobytes()
            if name in data['native']:
                # The native image starts one line above the SDL display.
                native = picture(data['native'][name]).crop((48, 40, 208, 184))
                assert got.tobytes() == native.tobytes(), name
    print('35 VBA viewport checks, 34 exact native RGB comparisons')


class Replay(Emulator):
    def __init__(self, first, last):
        super().__init__('replay', '')
        self.first = first
        self.last = last
        self.now = 0

    def startProcess(self, *args, **kwargs):
        return object()

    def isWindowOpen(self):
        return True

    def isProcessAlive(self, handle):
        return True

    def endProcess(self, handle):
        pass

    def getScreenshot(self):
        return self.first if self.now < 1.8 else self.last

    def advance(self, seconds):
        self.now += seconds


def check_stop(runs):
    case = CASES[STOP]
    assert not case.early_exit
    trials = 0
    lost = []
    for path in (runs / '52423615136').glob('*-results/probe.json'):
        data = load(path)
        assert len(data['final']) == 3
        for number, last in data['final'].items():
            first = data.get('first', {}).get(number)
            if first and first['result'] == 'PASS' and last['result'] == 'FAIL':
                lost.append(path.parent.name)
            frame = picture(last)
            replay = Replay(picture(first) if first else None, frame)
            clock = SimpleNamespace(monotonic=lambda: replay.now, sleep=replay.advance)
            with patch('emulator.time', clock), patch('builtins.print'):
                result = replay.run(case)
            assert result.runtime >= 5
            assert result.screenshot is frame and result.result == last['result']
            trials += 1
    assert trials == 33 and lost == ['ares-results', 'ares-results']
    print('33 Mode 3 STOP trials agree with the final screenshots')


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('Run without -O so assertions are active')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runs', type=Path, required=True)
    args = parser.parse_args()
    check_launches()
    check_viewport(args.runs)
    check_stop(args.runs)
