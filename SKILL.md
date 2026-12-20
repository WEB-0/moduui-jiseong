---
name: suneung-figure-docs
description: 수능형·모의고사 문항을 만들거나 주어진 문항을 편집할 때 사용한다. 수학·과학·사회·영어 등의 그래프, 도형, 표, 지도, 연표를 그리고 실제 크기에 맞춰 한글 HWPX와 Word DOCX에 자동 삽입한다. 수능 스타일 삽화만 필요할 때는 SVG·PNG만 생성할 수 있다.
---

# 수능형 문항과 삽화 제작

## 문항을 요청받으면

사용자가 지정한 과목, 난도, 문항 수, 출력 형식을 우선한다. 별도 지정이 없으면 **그림이 들어간 편집용 한글·Word 두 파일**과 정답·해설을 한 번에 만든다. 입력 파일 작성과 그림 크기 계산, 삽입은 직접 처리한다. 코드와 방법만 안내하고 멈추지 않는다. 그림만 요청받으면 아래 그림 전용 절로 이동한다.

1. [문항 형식과 배치 규칙](references/documents.md)과 [짧은 예제](examples/documents/sample.json)를 읽는다. 먼저 문항을 쓰고 독립적으로 풀어 정답, 선택지, 단위와 그림의 값이 맞는지 확인한다. [24문항 예제](examples/documents/subjects24.json)는 구조와 검증용이다. 새 문항을 요청받았을 때 예제를 그대로 쓰지 않는다.
2. 각 문항의 `figure`에 [그림 명세](references/spec.md)를 넣고 한 묶음으로 저장한다. 그림을 여럿 비교할 때는 `panels`를 쓴다. 그림이 필요 없는 문항에서는 이 필드를 생략한다. 사용자 지정 폭을 `figure.width_mm`에 반영한다. 별도 지정이 없으면 해당 그림 유형의 기본값 또는 가독성에 맞는 폭을 쓴다.
3. 스킬 밖의 새 경로를 골라 아래처럼 실행한다. 다른 작업 폴더에서는 스크립트 절대 경로를 쓴다. 외부에서 받은 JSON의 경우 macOS·Linux에서는 `--guarded`를 붙인다.

   ```bash
   python scripts/build_exam.py questions.json output/set-01
   ```

4. 종료 코드가 0인지 확인한다. 생성기는 **엄격 검사 → SVG·600ppi PNG → mm 단위 배치 → HWPX·DOCX 삽입 → 두 문서 재검사**까지 처리한다. `NOTE`가 있으면 축소율과 글자 가독성을 확인한다. 지정한 실제 크기가 중요하면 A4나 간결한 구성을 선택해 축소 없이 다시 만든다. 오류가 나면 해당 번호를 고치고 재실행한다.
5. 그림과 가능한 문서 미리보기를 확인한다. 사용자가 앱 출력 검증을 요청했다면 [PDF 비교 절차](references/documents.md#출력-검증)까지 수행한다. 내부 검사만 통과했다면 실제 앱에서 출력했다고 말하지 않는다.
6. `exam.hwpx`, `exam.docx`를 우선 전달한다. 사용자가 한 형식만 원하면 해당 파일만 전달한다. `exam.json`, `figures/`, `report.json`은 수정과 검사에 쓴다. 학생용에는 정답이 포함된 원본 JSON이나 검사용 자료를 함께 배포하지 않는다.

## 그림만 요청받으면

기존 그림 생성기를 독립적으로 사용할 수 있다. 그림을 직접 그리는 대신 아래 명세로 SVG와 PNG를 만든다.

- `scripts/sfig.py` — 렌더러 (Python 3.14 검증, requirements.txt 참고). 라벨 자동 배치와 겹침 검사 포함
- `references/spec.md` — **명세 형식 전체**. 공통 규칙과 해당 유형 절을 확인한다
- `references/style-guide.md` — 기출 분석 결과: 선 굵기, 글꼴, 과목별 그림 관례, 검수 체크리스트
- `examples/*.json` — 기본 예제 41종(수학 10, 과학 16, 사회·영어 15), `examples/out/` 렌더링 결과, `examples/gallery_math.png`·`gallery_science.png`·`gallery_social.png` 한눈에 보기
- `tests/run_tests.py` — 렌더러를 고친 뒤 돌리는 점검(기본 61건). 잘못된 입력에 맞는 오류가 나오는지도 본다
- `assets/` — 지도 경계 데이터(Natural Earth, 퍼블릭 도메인). `assets/README.md` 참고

### 그림 작업 순서

1. **문항부터 확정한다.** 그림에 들어갈 함수식, 점, 조건을 문항 본문과 일치시킨다. 그림이 정답을 노출하지 않게 어떤 값을 라벨로 보일지 정한다.
2. **유형을 고른다** (spec.md의 type 표). 비슷한 예제를 `examples/`에서 골라 복사해 시작한다.
   - 함수·교점·접선·넓이·삼각함수 → `graph` (`math_*.json`)
   - 평면도형 → `graph` + `"axes": null` (`geom_triangle.json`)
   - 입체 → `solid` (`solid_*.json`)
   - 물리 장면 + 그래프 → `panels` (`phys_collision_panels.json`)
   - 물리: 회로 `phys_circuit`, 빗면·도르래·용수철 `phys_incline_pulley`, 굴절 `phys_refraction`, 자기장 `phys_magnetic_field`
   - 화학: 반응 용기 `chem_reaction_boxes`, 입자 모형 `chem_particle_model`, 전자 껍질 `chem_atom_models`, 병합 셀 표 `chem_table_merged`
   - 생명과학: 막전위 그래프 `bio_membrane_potential`, 가계도 `bio_pedigree`(type `pedigree`), 근절 `bio_sarcomere`
   - 지구과학: 지층 단면 `earth_strata`, 수온-염분도 `earth_ts_diagram`(상자형 축), 전선 `earth_front`
   - 사회탐구: 기후 그래프 `soc_climate_graphs`, 인구 피라미드 `soc_population_pyramid`, 삼각 그래프 `soc_ternary_industry`(type `ternary`), 누적 막대 `soc_stacked_mobility`, 원그래프 `soc_pie_energy`, 꺾은선 `soc_line_chart`, 벤 다이어그램 `soc_venn`, 수요·공급 `econ_supply_demand`, 산점도 `wgeo_scatter_urban`, 점 도표 `wgeo_dot_population`
   - 지도(type `map`): 세계 `map_world_points`, 동아시아 + 설명 상자 `map_east_asia_callouts`, 한국 시·도 `map_korea_provinces`
   - 연표(type `timeline`): `hist_timeline`
   - 도표 → `chart` / 표 → `table`
3. **계산은 렌더러에 맡긴다.** 곡선 위 점은 `"on"`, 교점은 `"intersect"`+`"bracket"`, 접선은 `tangent`. 같은 함수와 점을 다시 쓸 때는 `math_area.json`의 `@f`, `@P`, `@P.x`를 참고한다. 한 구간에는 교점이 하나만 있도록 좁힌다. 좌표에는 `"sqrt(3)/2"` 같은 식을 그대로 쓴다.
4. **렌더링하고 경고를 없앤다.**
   ```bash
   python scripts/sfig.py spec.json out/q12.svg --strict     # q12.svg + q12.png
   ```
   `ERROR ...`가 나오면 메시지의 제안(혹시 …?)대로 명세를 고친다. `WARN ... 겹침`이 나오면 그 라벨의 `pos`를 바꾸거나 `"auto"`로, 또는 `off`를 키운다. 엄격 모드에서 경고가 나면 종료 코드 3으로 끝나며 파일을 갱신하지 않는다. 미리보기는 별도 경로에 `--strict` 없이 만든다. 이전 파일을 최신 결과로 착각하지 않도록 종료 코드를 확인한다.
5. **PNG를 직접 열어 본다.** style-guide.md 4절 체크리스트로 확인: 수치 정확성, 정답 비노출, ●/○, 숨은 모서리 점선, 기출 복제 아님.
6. SVG(인쇄·확대용)와 PNG(기본 300 dpi), 원본 명세 JSON을 함께 남긴다. `width_mm`은 축과 주석을 포함한 최종 폭이다. 여러 패널은 전체 폭도 지정한다.

## 수능 스타일 핵심 규칙 (자세한 건 style-guide.md)

- 흑백만. 강조는 회색 음영과 빗금. 색 쓰지 않기.
- 축은 화살표, 원점 `O`, 축 이름 `x`·`y` 이탤릭. 눈금선 없이 필요한 값만 점선 보조선으로.
- 점 이름·꼭짓점은 로만체 대문자(`"P"`), 변수·함수·그리스 문자는 `$...$` 수식.
- 그림 폭은 50~70mm(단 폭 약 85mm). 표·도표는 75~85mm.
- (가)(나) 묶음은 `panels`, 캡션은 아래 가운데.
- 과탐 그래프: y축 이름은 세로 쌓기(`"y_stack": true`), 정성적 곡선은 `smooth`, 구간 표시는 `band`, 범례는 `legend`.
- 사탐 도표: 단위는 축 위(`yunit`), 기준 연도·`* 가상 자료임`은 아래 오른쪽(`source`). 계열은 흰색/진회색/점무늬/빗금.
- 지도는 문항이 묻는 지역만 강조하고 지점은 ㉠·A 같은 기호로. 실제 지명을 그림에 적어 정답을 노출하지 않는다.
- 과탐 그림은 문항의 물리량·조건과 모순이 없어야 한다(회로 연결, 굴절각 대소, 유전 관계, 지층 순서). 그림을 그리기 전에 조건부터 검산한다.

## 저작권

[평가원 안내](https://cdn.kice.re.kr/dev-27dae-suneung/index.html)와 개별 자료의 이용 조건을 확인한다.
기출 그림을 따라 그리거나 수치·구도를 옮기지 말고, 스타일만 참고해 **새 그림**을 만든다.

## 범위 밖

인물·사물 일러스트(카드, 주머니, 대화 장면), 시사 만화, 사진, 사료·문서 이미지, 등고선 지형도, 정교한 실험 장치 그림은 이 렌더러로 만들지 않는다.
필요하면 사용자에게 다른 도구(이미지 생성, 벡터 일러스트)가 필요하다고 알린다.

## 설치와 자체 검사

스킬 폴더 전체를 유지한다. 문항 제작은 아래 첫 번째 예제처럼 한 번에 두 파일을 생성한다. 설치된 스킬을 읽기 전용으로 써도 된다. 아래 명령은 스킬 루트 기준이다. 프로젝트 가상환경에 의존성을 설치하고 한글 명조 글꼴을 확인한다. 검증에 쓴 버전은 requirements.txt에 고정했다. 글꼴은 포함하지 않는다. 나눔명조 또는 AppleMyungjo, 영문은 Times 계열을 우선 사용한다.

```bash
python -m pip install -r requirements.txt
python scripts/build_exam.py examples/documents/sample.json out/first
python scripts/sfig.py examples/math_area.json out/sample.svg --strict
python tests/test_documents.py
python tests/run_tests.py
python tests/run_regression.py
python tests/check_numeric.py
python tests/check_examples.py
```

`tests/regression/features/`에는 가로 막대, 구간 음영 연표, 이중 축 3패널과 공통 범례 예시가 있다. 구성비·단위·회로 연결과 문항의 논리, 실제 인쇄 가독성은 별도로 검토한다. 외부 JSON을 처리할 때는 macOS·Linux용 `scripts/render_checked.py`를 사용한다. 시간과 메모리 감시 방식은 명세 마지막 절에 있다. 갤러리를 갱신하려면 예제 출력을 먼저 생성하고 `python scripts/contact_sheet.py`를 실행한다.
