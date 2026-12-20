"""Build and re-check every document example in its own temporary directory."""

from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def main():
    folder = ROOT / 'examples' / 'documents'
    examples = sorted(folder.glob('*.json'))
    missing = {'sample.json', 'subjects24.json', 'axon-pair.json'} - {p.name for p in examples}
    if missing:
        raise SystemExit(f'기본 문항 예제가 빠졌습니다. {sorted(missing)}')
    for source in examples:
        print(f'검사 중  {source.name}', flush=True)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / 'exam'
            for script, *args in [('build_exam.py', source, out), ('check_exam.py', out)]:
                subprocess.run(
                    [sys.executable, ROOT / 'scripts' / script, *args],
                    check=True, stdout=subprocess.DEVNULL, timeout=180,
                )
    print(f'문항 예제 {len(examples)}개 HWPX·DOCX 생성 및 재검사 통과')


if __name__ == '__main__':
    main()
