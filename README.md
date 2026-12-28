# 모두의지성

**수능형 문제와 해설에 그래프·도형·표를 넣어 한글(HWPX)과 Word(DOCX) 파일을 만듭니다.**

문제, 선택지, 정답, 풀이, 그림 조건을 JSON 파일 하나에 적습니다. AI 에이전트에 [문항 제작 스킬](SKILL.md)을 연결해 이 파일을 작성하거나, 예제를 직접 고쳐 쓸 수 있습니다. Python 프로그램이 그림을 그려 두 문서에 넣고, 삽입한 그림과 본문을 다시 확인합니다.

**설치 없이 결과 보기**　[PDF 미리보기](docs/sample/axon.pdf) · [한글 다운로드](https://github.com/WEB-0/moduui-jiseong/raw/refs/heads/main/docs/sample/axon.hwpx) · [Word 다운로드](https://github.com/WEB-0/moduui-jiseong/raw/refs/heads/main/docs/sample/axon.docx) · [그림 41종](examples/gallery.png)

## 거리 하나를 바꾸면 그림과 답은 어떻게 달라질까요?

생명과학 예제입니다. 흥분이 P, Q, R을 차례로 지납니다. P는 재분극 중이고 Q는 탈분극 중입니다. 두 지점의 막전위가 모두 0 mV인 지금부터 R의 막전위가 최대가 되기까지 얼마나 걸릴까요?

| 기본 문항 · Q에서 R까지 3 cm | 변형 문항 · Q에서 R까지 6 cm |
| --- | --- |
| ![P와 Q는 6 cm, Q와 R은 3 cm인 축삭과 막전위 그래프](docs/axon-a.png) | ![두 구간이 모두 6 cm인 축삭과 같은 막전위 그래프](docs/axon-b.png) |

<details>
<summary>두 문항의 정답과 풀이</summary>

P와 Q에 흥분이 도달한 지 각각 3 ms, 1 ms가 지났습니다. 2 ms 동안 6 cm를 이동하므로 전도 속도는 3 cm/ms입니다.

- **기본 문항은 2 ms**입니다. 흥분이 지금 R에 도달했고, 막전위가 최대가 되기까지 2 ms가 걸립니다.
- **변형 문항은 3 ms**입니다. R에 도달할 때까지 1 ms가 더 걸리고 이후 막전위가 최대가 되기까지 2 ms가 걸립니다.

</details>

[예제 JSON](examples/documents/axon-pair.json)에서 두 문항의 그림 조건과 정답, 풀이를 비교해 보세요. 문서에서 그림 폭은 둘 다 114 mm입니다. 1~2쪽은 문제, 3쪽은 정답과 풀이입니다.

## 실행해 보기

Python 3.14와 나눔명조·나눔고딕을 권장합니다. 아래 명령은 macOS·Linux용이며 예제 실행에는 AI 계정, 한글 또는 Word 설치가 필요 없습니다.

```bash
git clone https://github.com/WEB-0/moduui-jiseong.git
cd moduui-jiseong
python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python scripts/build_exam.py examples/documents/axon-pair.json output/first
python scripts/check_exam.py output/first
```

| 출력 파일 | 무엇을 확인할 수 있나요? |
| --- | --- |
| `output/first/exam.hwpx` · `exam.docx` | 문제, 그림, 선택지, 정답과 풀이 |
| `output/first/figures/` | 각 그림의 조건과 SVG·PNG 파일 |
| `output/first/source_numbers.json` | 재검사용 원본 문항 번호 목록 |
| `output/first/report.json` | 출력 순서별 원본 문항 번호(`source_numbers`, 1부터 시작), 그림의 실제 삽입 크기, 축소 여부, 문서 내부 검사 결과 |

교사용 문서에 **빠른 채점용 정답표**를 추가하려면 `--answer-key`를 붙입니다. `answer-key.txt`에는 최종 인쇄 순서대로 `01번 (원본 3번)  ④`처럼 기록합니다. 섞거나 일부만 뽑아도 원본과 대조할 수 있습니다. 학생용 문서나 목록 조회에서는 사용할 수 없습니다.

```bash
python scripts/build_exam.py examples/documents/subjects24.json output/teacher --shuffle-seed 42 --limit 5 --answer-key
```

원본을 그대로 두고 학생용 문제지만 만들려면 `--student`를 붙여 새 폴더에 저장하세요.

```bash
python scripts/build_exam.py examples/documents/axon-pair.json output/student --student
```

입력 JSON의 최상위에 `"solutions": false`를 지정해 두면 항상 학생용으로 만듭니다. [간단한 표 예제](examples/documents/sample.json) · [과목별 24문항](examples/documents/subjects24.json) · [입력 형식](references/documents.md)

과목 이름을 모를 때는 `python scripts/build_exam.py examples/documents/subjects24.json --list-subjects`로 과목별 문항 수와 원본 번호를 확인하세요. 과목은 처음 나온 순서로 표시되며 쉼표로 구분된 번호를 그대로 `--items`에 쓸 수 있습니다.

문항을 고르기 전에 원본 번호와 과목, 질문을 한 줄씩 확인하려면 출력 폴더를 생략하고 `--list-items`를 붙이세요. 정답과 해설은 표시하지 않으며 파일도 만들지 않습니다. `--subject`로 과목을 좁히거나 `--items`로 순서를 미리 확인해도 원본 번호가 유지됩니다.

```bash
python scripts/build_exam.py examples/documents/subjects24.json --list-items
python scripts/build_exam.py examples/documents/subjects24.json --list-items --items 5,2-4
```

일부 문항만 빼고 싶다면 `--exclude-items 3,7-9`로 원본 3·7·8·9번을 제외하세요. 남은 문항은 원본 순서대로 새 번호를 받습니다. `--list-items`로 남을 원본 번호를 확인하거나 `--student`로 학생용 시험지를 만들 수 있습니다. 선택 방식은 `--items`, `--subject`, `--exclude-items` 중 하나만 사용하세요.

**객관식과 단답형 골라 내기** — 문항 번호나 과목을 고른 뒤 `--kind choice`를 함께 주면 선택지가 있는 객관식만, `--kind short`를 주면 단답형만 남습니다. 그 뒤에 순서 섞기와 회차별 건너뛰기, 문항 수 제한을 적용합니다. 일치하는 문항이 없으면 출력 폴더를 만들지 않습니다.

```sh
python scripts/build_exam.py examples/documents/sample.json --list-items --kind choice
```

**인쇄 용지 바꾸기** — 같은 문항집에서 교실 배부용 A4와 작은 A5 시험지를 따로 만들 수 있습니다. `--paper A4` 또는 `--paper A5`를 지정하면 해당 크기로 다시 배치합니다. 원본은 그대로 두며 옵션을 빼면 문항집 설정을 따릅니다. 작은 용지에 내용이 들어가지 않으면 제작을 중단합니다.

```sh
python scripts/build_exam.py examples/documents/sample.json output/class-a4 --student --paper A4
```

**과목별로 같은 수 출제하기** — 선택한 과목마다 정확히 한 문제씩 뽑으려면 아래처럼 목록을 확인하고 같은 옵션으로 제작하세요. `--per-subject 2`는 과목당 두 문제를 뽑습니다. 문항 유형을 거르고 순서를 섞은 뒤 각 과목의 앞쪽 문제부터 고릅니다. 문항이 부족하면 해당 과목과 부족한 수를 알리고 제작을 중단합니다. `--skip`, `--limit`과는 함께 쓸 수 없습니다.

```sh
python scripts/build_exam.py examples/documents/subjects24.json --list-items --shuffle-seed 42 --per-subject 1
python scripts/build_exam.py examples/documents/subjects24.json output/balanced --student --shuffle-seed 42 --per-subject 1
```

**짧은 시험 만들기** — `--shuffle-seed 42 --limit 5`로 선택한 문항을 섞고 앞의 5문항만 사용합니다. 섞지 않으면 선택 순서를 따릅니다. 목록과 실제 제작에 같은 옵션을 사용하세요. 1보다 작거나 선택한 문항 수를 넘으면 중단합니다.

**겹치지 않는 두 회차 만들기** — 같은 문항집과 같은 섞기 값으로 첫 5문항을 사용한 뒤, 다음 회차에는 `--skip 5`로 앞의 5문항을 건너뜁니다. 문항 선택, 순서 섞기, 건너뛰기, 문항 수 제한 순으로 적용합니다. 남은 문항을 모두 쓰려면 `--limit`을 생략하세요.

```sh
python scripts/build_exam.py examples/documents/subjects24.json output/day1 --student --shuffle-seed 42 --limit 5
python scripts/build_exam.py examples/documents/subjects24.json output/day2 --student --shuffle-seed 42 --skip 5 --limit 5
python scripts/build_exam.py examples/documents/subjects24.json --list-items --shuffle-seed 42 --skip 5 --limit 5
```

회차별 원본 번호는 `source_numbers.json`에서 확인합니다. 음수만큼 건너뛰거나 남는 문항이 없거나 남은 수보다 많이 요청하면 문서를 만들지 않습니다.

**문항 순서 섞기** — 같은 원본, 선택 옵션, Python 환경에서 `--shuffle-seed 42`처럼 같은 정수를 사용하면 학생용과 해설용 문항 순서가 일치합니다. 선택지 순서는 유지됩니다. 공통 지문이나 순서가 중요한 문항은 먼저 목록으로 확인하세요.

```bash
python scripts/build_exam.py examples/documents/subjects24.json --list-items --shuffle-seed 42
python scripts/build_exam.py examples/documents/subjects24.json output/form-a --student --shuffle-seed 42
python scripts/build_exam.py examples/documents/subjects24.json output/key-a --shuffle-seed 42
```

24문항 중 5번을 먼저 풀고 2~4번을 이어서 풀게 하려면 `--items 5,2-4`를 붙이세요. 그림과 해설도 새 순서에 맞춰 1~4번으로 바뀝니다. `--student`와 함께 쓸 수 있습니다.

```bash
python scripts/build_exam.py examples/documents/subjects24.json output/practice --items 5,2-4
```

과목 이름으로도 문항을 고를 수 있습니다. 다음 명령은 24문항에서 확률과 통계, 미적분 문항만 골라 원래 순서대로 학생용 연습지를 만듭니다.

```bash
python scripts/build_exam.py examples/documents/subjects24.json output/math --subject "확률과 통계" --subject 미적분 --student
```

그림만 필요하면 아래 명령으로 두 곡선 사이의 넓이를 나타낸 SVG와 PNG를 만듭니다.

```bash
python scripts/sfig.py examples/math_area.json output/area.svg --strict
```

[수학 그림](examples/gallery_math.png) · [과학 그림](examples/gallery_science.png) · [사회·영어 그림](examples/gallery_social.png) · [그림 명세](references/spec.md) · [지도 자료 출처](assets/README.md)

## 함께 만들기

교사의 수업 준비를 돕고 학생이 스스로 연습할 수 있는 자료를 늘리는 것이 목표입니다.

- **학생과 교사**는 [풀이 검토](https://github.com/WEB-0/moduui-jiseong/issues/new?template=02-review.yml), [그림 제안](https://github.com/WEB-0/moduui-jiseong/issues/new?template=01-figure.yml), [출력 오류](https://github.com/WEB-0/moduui-jiseong/issues/new?template=03-output.yml)를 남겨 주세요. 학생 정보나 미공개 시험지는 올리지 마세요.
- **처음 PR을 보내는 분**은 [첫 기여 이슈](https://github.com/WEB-0/moduui-jiseong/issues?q=is%3Aissue%20is%3Aopen%20label%3A%22good%20first%20issue%22)에서 작업을 고르고 [기여 안내](CONTRIBUTING.md)를 따라 주세요. 직접 만든 문항 JSON 하나부터 시작할 수 있습니다.

## 사용 전에 확인할 점

- 정답과 해설은 입력 파일에 적힌 내용을 사용합니다. 숫자를 바꿀 때는 정답과 해설도 다시 계산해 주세요. 문서 검사는 문항의 정확성이나 난도를 판정하지 않습니다.
- 본문 수식은 일반 문자이고 삽화는 이미지입니다. 새 HWPX와 DOCX를 생성하며 기존 시험지 편집과 구형 HWP 저장은 지원하지 않습니다.
- 앱과 글꼴에 따라 줄바꿈이 달라질 수 있습니다. [한글·Word에서 내보낸 PDF 대조 방법](references/documents.md#출력-검증)을 참고하세요.
- macOS·Linux에서 외부 JSON을 다룰 때는 `build_exam.py`에 `--guarded`를 붙여 렌더링 시간과 메모리를 제한하세요.

현재 공개 저장소에서 이슈와 PR을 받습니다. 별도 배포 라이선스는 아직 정하지 않았습니다.
