"""외부 JSON용 실행기. 렌더러 한 프로세스의 경과 시간과 상주 메모리를 감시한다."""

import argparse
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def rss_kb(pid):
    if sys.platform.startswith("linux"):
        fields = Path(f"/proc/{pid}/statm").read_text().split()
        return int(fields[1]) * os.sysconf("SC_PAGE_SIZE") // 1024
    if sys.platform == "darwin":
        data = subprocess.check_output(["/bin/ps", "-o", "rss=", "-p", str(pid)], text=True, timeout=1)
        return int(data.strip())
    raise ValueError("메모리 감시는 macOS와 Linux에서 지원합니다.")


def run(args):
    src = args.spec.resolve(strict=True)
    dest = args.out
    if dest.suffix.lower() not in (".png", ".svg"):
        raise ValueError("출력 확장자는 .png 또는 .svg입니다.")
    if not (0 < args.timeout <= 600 and 16 <= args.memory_mb <= 8192):
        raise ValueError("시간 또는 메모리 한도 오류")
    if not src.is_file() or src.stat().st_size > 1024**2:
        raise ValueError("1 MiB 이하의 JSON 파일을 사용하세요.")
    dest.parent.mkdir(parents=True, exist_ok=True)
    outputs = [dest] if dest.suffix.lower() == ".png" else [dest.with_suffix(".png"), dest]
    if any(p.is_dir() or p.resolve() == src for p in outputs):
        raise ValueError("입력과 다른 출력 파일을 지정하세요.")
    with tempfile.TemporaryDirectory(dir=dest.parent) as folder:
        tmp = Path(folder)
        cmd = [
            sys.executable,
            str(Path(__file__).with_name("sfig.py").resolve()),
            str(src),
            str(tmp / dest.name),
            "--strict",
            "--dpi",
            str(args.dpi),
        ]
        started = time.monotonic()
        env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1"}
        with (tmp / "run.log").open("w+") as log:
            child = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=log, env=env)
            try:
                while child.poll() is None:
                    if time.monotonic() - started > args.timeout:
                        raise ValueError("렌더링 시간 한도 초과")
                    try:
                        memory = rss_kb(child.pid)
                    except (OSError, subprocess.SubprocessError, IndexError, ValueError):
                        if child.poll() is not None:
                            break
                        raise ValueError("렌더러 메모리 사용량을 확인할 수 없습니다.") from None
                    if memory > args.memory_mb * 1024:
                        raise ValueError("렌더링 메모리 한도 초과")
                    time.sleep(min(0.05, args.timeout))
            finally:
                if child.poll() is None:
                    child.kill()
                child.wait()
            if child.returncode:
                log.seek(0)
                print(log.read(4096).strip() or "ERROR 렌더링 실패", file=sys.stderr)
                return 3 if child.returncode == 3 else 1
        if any(not (tmp / p.name).is_file() for p in outputs):
            raise ValueError("출력 파일을 확인할 수 없습니다.")
        for p in outputs:
            (tmp / p.name).replace(p)
    print(dest)
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("spec", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--dpi", type=int, default=300)
    parser.add_argument("--timeout", type=float, default=30)
    parser.add_argument("--memory-mb", type=int, default=768)
    try:
        return run(parser.parse_args())
    except (ValueError, OSError) as e:
        print("ERROR", e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
