"""Compare fork-only hardware runs without affecting the shootout scores.

Run from the checkout root on Windows with requirements-core.txt installed.
Download the GitHub Actions artifacts into RUNS/<run number>/<emulator>-results.
Use --manifest to substitute the run IDs from a fresh set of experiments.
"""
import argparse
import base64
import csv
import io
import json
from collections import Counter
from pathlib import Path

from PIL import Image

from main import tests
from test import CGB, PCM
from testroms import mealybug
from util import compareImage

RUNS = {
    'bgb': 52419356144,
    'sameboy': 52419523940,
    'controls': 52422794394,
    'frequency': 52421190339,
    'bgb_graphics': 52420210317,
    'sameboy_graphics': 52420221131,
    'color_ppu': 52425194879,
    'pcm': {
        'binjgb': 52419888257,
        'GambatteSpeedrun': 52419895214,
        'Goomba': 52419903530,
        'KiGB': 52419909534,
        'No$gmb': 52419918878,
        'VisualBoyAdvance': 52419931194,
        'VisualBoyAdvance-M': 52419942733,
    },
}
CASES = {t.name: t for t in tests}
COLOR = [n for n, t in CASES.items() if t.model == CGB]
GATED = [n for n in COLOR if PCM in CASES[n].required_features]
HEADER = {0: 'Monochrome on Color', 0x80: 'Dual mode', 0xC0: 'Color only'}
WHICH = 'acid/which.gb (GBC)'
TIMING = 'samesuite/apu/channel_1/channel_1_freq_change_timing-'
# The three unmodified ROMs each include 16 expected bytes under CorrectResults.
# See the matching .asm files in the SameSuite channel_1 directory.
FREQUENCY = {
    'cgb0BC': '0000000f0ffffff000000f0f0f0f0f0f',
    'cgbDE':  '0000000ffffffff00000000f0f0f0fff',
    'A':      '0000000ffffffff000000f0f0f0f0fff',
}


def read(path):
    return json.loads(Path(path).read_bytes())


def require(condition, message):
    if not condition:
        raise ValueError(message)


def capture(record):
    with Image.open(io.BytesIO(base64.b64decode(record['screenshot'], validate=True))) as picture:
        require(picture.size == (160, 144), f'Unexpected size {picture.size}')
        return picture.convert('RGB')


def verify(name, record):
    test = CASES[name]
    result = test.checkResult(capture(record)) or test.getDefaultResult()
    require(result == record['result'], f'Verdict mismatch for {name}')
    return result


def cartridge(name):
    with open(CASES[name].rom, 'rb') as fp:
        fp.seek(0x143)
        return fp.read(1)[0]


def save_csv(folder, name, headers, rows):
    with (folder / name).open('w', encoding='utf-8', newline='') as fp:
        writer = csv.writer(fp)
        writer.writerow(headers)
        writer.writerows(rows)


def probes(folder, run, emulator):
    return read(folder / str(run) / (emulator + '-results') / 'probe.json')


def profiles(folder, runs):
    bgb = probes(folder, runs['bgb'], 'bgb')
    same = probes(folder, runs['sameboy'], 'SameBoy')
    for em, keys in [('bgb', ('bgb', 'bgb_graphics')), ('SameBoy', ('sameboy', 'sameboy_graphics'))]:
        fingerprints = {
            read(folder / str(runs[k]) / (em + '-results') / 'binary.json')['sha256']
            for k in (*keys, 'controls', 'frequency')
        }
        require(len(fingerprints) == 1, f'Inconsistent builds for {em}')
    baseline, advance = bgb['DetectGBA=0'], bgb['DetectGBA=1']
    extra = set(baseline).difference(COLOR)
    require(len(extra) == 5 and set(baseline) == set(advance), 'Missing control cases')
    for name in extra:
        require(verify(name, baseline[name]) == verify(name, advance[name]), f'Check control {name}')
    return {
        'BGB CGB': bgb['DetectGBA=0'],
        'BGB DetectGBA': bgb['DetectGBA=1'],
        'SameBoy CGB-C': same['cgb-c'],
        'SameBoy CGB-D': same['cgb-d'],
        'SameBoy CGB-E': same['cgb-e'],
        'SameBoy AGB-A': probes(folder, runs['controls'], 'SameBoy')['agb-a'],
        'BGB 1x': probes(folder, runs['controls'], 'bgb')['realtime'],
    }


def color_rows(data):
    for name in COLOR:
        flag = cartridge(name)
        images = [capture(group[name]) for group in data.values()]
        results = [verify(name, group[name]) for group in data.values()]
        yield [name, f'0x{flag:02X}', HEADER[flag], 'yes' if name in GATED else 'no',
               *results, compareImage(images[0], images[2]), compareImage(images[1], images[5]),
               compareImage(images[0], images[6])]


# SameSuite displays each byte as two five-pixel-wide digits. We only need
# these five shapes to recognize the frequency tables and constant inputs.
# Unknown shapes stay unknown. This decoder never affects Test.checkResult.
DIGITS = {
    '.###. #...# #...# #...# #...# #...# .###.': '0',
    '##### #.... #.... ####. #.... #.... #....': 'f',
    '##### #...# ...#. ...#. ..... ..#.. ..#..': '7',
    '##### #.... #.... ####. #.... #.... #####': 'e',
    '.###. #...# #.... #.... #.... #...# .###.': 'c',
}


def rows_displayed(image):
    gray = image.convert('L')
    rows = []
    for y in range(0, 144, 8):
        lo, hi = gray.crop((0, y, 32, y + 8)).getextrema()
        if hi - lo > 90:
            rows.append(y)
    require(rows and rows == list(range(0, len(rows) * 8, 8)), 'Bad row addresses')
    return len(rows)


def decode(image, rows):
    require(rows_displayed(image) == rows, 'Missing result rows')
    gray = image.convert('L')
    threshold = sum(gray.getextrema()) / 2
    pixel = gray.load()
    values = []
    differences = 0
    for y in range(0, rows * 8, 8):
        for x in range(32, 160, 16):
            inverse = pixel[x, y] < threshold
            differences += int(inverse)
            digits = []
            for start in (x + 3, x + 9):
                shape = ' '.join(
                    ''.join('#' if (pixel[i, j] < threshold) != inverse else '.'
                            for i in range(start, start + 5))
                    for j in range(y, y + 7))
                digits.append(DIGITS.get(shape, '?'))
            values.append(''.join(digits))
    return values, differences


def pcm_values(name, values):
    """Select the PCM-derived fields only. Some tables mix in DIV, NR52 or wave RAM."""
    file = name.rsplit('/', 1)[-1]
    if file in ('channel_1_stop_div.gb', 'channel_2_stop_div.gb'):
        return values[8:32]
    if file == 'channel_3_stop_div.gb':
        return values[16:32]
    if file == 'channel_1_sweep_restart.gb':
        return values[:80]
    if file.endswith('volume_div.gb') or file in (
            'channel_3_restart_during_delay.gb', 'channel_3_wave_ram_sync.gb'):
        return values[:len(values) // 2]
    return values


def constant_pattern(name, count, value):
    # Four noise ROMs display a shift register reconstructed from bit 7.
    # They begin displaying at C006 after six shifts from zero.
    if value == 'ff':
        if name.endswith(('channel_4_lfsr.gb', 'channel_4_lfsr_restart.gb',
                          'channel_4_lfsr_restart_fast.gb')):
            return ['7e'] + ['7f'] * (count - 1)
        if name.endswith('channel_4_lfsr15.gb'):
            return ['fc', 'fe'] + ['ff'] * (count - 2)
    return [value] * count


def pcm_rows(folder, runs):
    for emulator, run in runs['pcm'].items():
        groups = probes(folder, run, emulator)
        require(len(groups['controls']) == 3, f'Missing control cases for {emulator}')
        for name, result in groups['controls'].items():
            verify(name, result)
        group = groups['all-pcm']
        require(set(group) == set(GATED), f'Incomplete PCM run for {emulator}')
        for name in GATED:
            record = group[name]
            verdict = verify(name, record)
            rows = rows_displayed(CASES[name].pass_result[0])
            values, _ = decode(capture(record), rows)
            samples = pcm_values(name, values)
            constant = next((value.upper() for value in ('00', 'ff')
                             if samples == constant_pattern(name, len(samples), value)), 'inspect')
            yield [emulator, name, run, verdict, constant, len(samples), ' '.join(samples).upper()]


def frequency_rows(folder, runs):
    for suffix, expected in FREQUENCY.items():
        data = Path('testroms', TIMING + suffix + '.gb').read_bytes()
        require(data.count(bytes.fromhex(expected)) == 1, f'Check {suffix} reference table')
    for path in sorted((folder / str(runs['frequency'])).glob('*-results/probe.json')):
        emulator = path.parent.name.removesuffix('-results')
        for profile, records in read(path).items():
            verify(WHICH, records[WHICH])
            for suffix in FREQUENCY:
                name = TIMING + suffix + '.gb'
                values, differences = decode(capture(records[name]), 2)
                output = ''.join(values)
                require('?' not in output, f'Unexpected digits from {emulator} in {name}')
                expected = FREQUENCY[suffix]
                mismatch = sum(a != b for a, b in zip(bytes.fromhex(output), bytes.fromhex(expected)))
                require(mismatch == differences, f'Check inverted cells in {emulator}, {name}')
                yield [emulator, profile, suffix, output.upper(), expected.upper(), differences]


def graphics_rows(folder, runs):
    refs = {key: {Path(t.rom).name: t for t in cases} for key, cases in (
        ('C', mealybug.cgbcs), ('D', mealybug.cgbds))}
    for key, em in (('bgb_graphics', 'bgb'), ('sameboy_graphics', 'SameBoy')):
        for profile, records in probes(folder, runs[key], em).items():
            if profile == 'windows':
                continue
            verify(WHICH, records[WHICH])
            for name, t in records.items():
                if name == WHICH:
                    continue
                image = capture(t)
                matches = [k for k, by_name in refs.items() if by_name[name].checkResult(image) == 'PASS']
                yield [em, profile, name, '/'.join(matches) or 'Neither']


def color_graphics_rows(folder, runs):
    c = {Path(t.rom).name: t for t in mealybug.cgbcs}
    d = {Path(t.rom).name: t for t in mealybug.cgbds}
    require(len(d) == 20 and d.keys() <= c.keys(), 'Unexpected Mealybug case list')
    for path in sorted((folder / str(runs['color_ppu'])).glob('*-results/probe.json')):
        emulator = path.parent.name.removesuffix('-results')
        results = read(path)
        verify(WHICH, results['hardware'][WHICH])
        cases = results['comparison']
        require(set(cases) == set(d), f'Incomplete graphics controls for {emulator}')
        for name, record in cases.items():
            require(record['time'] >= 5, f'Unexpected early capture from {emulator}')
            a, b = (ref[name].pass_result[0].convert('L') for ref in (c, d))
            shared = a.tobytes() == b.tobytes()
            image = capture(record)
            match_c, match_d = compareImage(image, a), compareImage(image, b)
            require(match_c == (record['result'] == 'PASS'), f'Check C reference for {name}')
            yield [emulator, name, 'Shared' if shared else 'Different', match_c, match_d]


def audit(folder, out, runs):
    out.mkdir(parents=True, exist_ok=True)
    data = profiles(folder, runs)
    colors = list(color_rows(data))
    pcm = list(pcm_rows(folder, runs))
    freq = list(frequency_rows(folder, runs))
    graphics = list(graphics_rows(folder, runs))
    ppu = list(color_graphics_rows(folder, runs))
    sizes = (len(colors), len(pcm), len(freq), len(graphics), len(ppu))
    require(sizes == (94, 399, 42, 42, 340), f'Unexpected experiment sizes {sizes}')
    save_csv(out, 'color-modes.csv', ['Test', 'Header', 'Cartridge', 'Requires PCM', *data,
             'BGB CGB vs SameBoy C screen match', 'BGB DetectGBA vs SameBoy AGB screen match',
             'BGB CGB vs 1x screen match'], colors)
    save_csv(out, 'pcm-audit.csv', ['Emulator', 'Test', 'Run', 'Unscored result', 'Constant input (hex)',
             'Displayed PCM-derived bytes', 'Values (hex)'], pcm)
    save_csv(out, 'frequency.csv', ['Emulator', 'Profile', 'ROM variant', 'Observed (hex)',
             'Expected (hex)', 'Differing bytes'], freq)
    save_csv(out, 'graphics.csv', ['Emulator', 'Profile', 'ROM', 'Mealybug reference match'], graphics)
    save_csv(out, 'color-ppu.csv', ['Emulator', 'ROM', 'References', 'Matches C', 'Matches D'], ppu)
    for label, group in data.items():
        print(label, Counter(group[n]['result'] for n in COLOR))
    print('PCM checks', Counter((row[3], row[4]) for row in pcm))
    return data, pcm, freq, graphics


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runs', required=True, type=Path)
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--manifest', type=Path, help='Optional replacement for RUNS as JSON')
    args = parser.parse_args()
    audit(args.runs, args.out, read(args.manifest) if args.manifest else RUNS)
