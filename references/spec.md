# sfig JSON 명세

모든 그림은 JSON 객체 하나로 기술한다. 좌표·길이는 수학 좌표(데이터 단위), 크기는 mm, 오프셋은 pt.
그래프의 수치 좌표와 수식 입력에는 `"2*pi/3"`, `"sqrt(7)"`, `"log2(3)"` 같은 **수식 문자열**도 쓸 수 있다. 그 외에는 JSON 숫자를 쓴다. `version`은 1이며 생략해도 된다.

수식에서 쓸 수 있는 것: `+ - * / ** ^ % //`, 비교 `< <= == != > >=`, 논리 `and or`, `sin cos tan exp log(=ln) ln log2 log10 sqrt abs arcsin arccos arctan floor sign cbrt minimum maximum where`, 상수 `pi e`.
변수는 함수식은 `x`, 매개변수식은 `t`, 음함수식은 `x, y`. 그 밖의 이름은 거부된다(보안용 화이트리스트).

라벨 문자열: 수식은 `$...$`(Computer Modern으로 조판), 그 밖은 명조체. 예) `"$y=f(x)$"`, `"P"`, `"마찰 구간"`.
수능 관례: **점 이름·도형 꼭짓점은 로만체 대문자(A, P, O)**, 변수·함수는 이탤릭(`$x$`, `$f(x)$`), 그리스 문자는 `$\\theta$`.

라벨 위치 `pos`: `n s e w ne nw se sw c` 또는 **`auto`**(그린 뒤 선·라벨과 안 겹치는 자리를 8방향에서 찾음). `off`는 기준점에서 떨어진 거리(pt).

---

## type: "graph" — 좌표평면, 도형, 물리 장면

| 키 | 설명 | 기본값 |
|---|---|---|
| `width_mm` | 그림 폭. 수능 단 폭은 약 85mm, 보통 50~70 | 60 |
| `height_mm` | 지정 시 여백 포함 최종 높이 | 자동 |
| `xlim`, `ylim` | 보이는 범위 | [-5,5] |
| `aspect` | `"equal"`(기하적으로 정확) / `"auto"`(시간 그래프 등) | equal |
| `axes` | `{"x":"x","y":"y","origin":"O"}` · `null`이면 축 없음(도형·물리 장면) · `"hide_y":true`면 수직선 · `"at":[x0,y0]` 축 교점 · `"origin_pos"`(기본 자동) · 한글 축 이름(`"시간"`, `"A의 속도"`)은 그대로 쓰면 명조로 · `"y_stack":true`면 과탐식 세로 쌓기 축 이름(`"막전위(mV)"` → 막/전/위/(mV)) · `{"style":"box", "xticks", "yticks", "xlabel", "ylabel", "invert_y"}`이면 테두리 상자형 그래프(눈금 안쪽, 숫자 눈금) | 축 있음 |
| `elements` | 아래 요소 배열. 도형 종류별 그리기 순서가 우선이며 같은 순서 안에서는 나중 요소가 위에 그려진다 | |

### 수식과 점을 함께 쓰기

```json
{
  "type": "graph", "width_mm": 65, "xlim": [-1,4], "ylim": [-1,5],
  "functions": {"f": "x**2", "g": "2*x"},
  "points": {"P": {"intersect": ["@f","@g"], "bracket": [1,3]}},
  "elements": [
    {"kind":"region","upper":"@g","lower":"@f","domain":[0,"@P.x"]},
    {"kind":"function","expr":"@f"},
    {"kind":"function","expr":"@g"},
    {"kind":"point","at":"@P","label":"P","pos":"auto"},
    {"kind":"guides","at":"@P","xlabel":"@P.x","to_y":false}
  ]
}
```

함수와 점 이름은 영문자로 시작하고 중복하지 않는다. 점은 선언 순으로 해석한다. 참조는 값 전체를 대체한다. 수식 내부에는 삽입하지 않는다. `@P.y`도 쓸 수 있다. 좌표 참조를 라벨로 쓰면 소수 유효숫자 6자리로 표시된다. 정답이 노출되거나 무리수의 정확한 표현이 필요하면 기호 라벨을 직접 지정한다.

`bracket`은 유한하고 연속인 구간에 근 하나가 오도록 좁힌다. 부호 변화와 극솟값을 조사하고 잔차를 검사한다. 좌우 기울기 차이가 큰 접선, 비유한 함수값, 같은 좌표에 섞인 열린 점과 닫힌 점은 오류로 처리한다. 표본과 부동소수점 계산으로는 매우 가까운 근의 개수나 연속성, 미분 가능성을 증명할 수 없다. 복잡한 함수는 별도로 검산한다. `function`에서 `label_at`을 생략하면 화면 안의 위치를 고른다. `line`, `param`, `implicit`, `tangent`에는 라벨 위치를 [x,y]로 쓴다.

### elements

| kind | 필수 키 | 선택 키 | 용도 |
|---|---|---|---|
| `function` | `expr` | `domain`, `style`("dashed"), `label`, `label_at`(x값 또는 [x,y]), `label_pos`, `label_off`, `open_ends`[x…], `closed_ends`[x…] | y=f(x). 구간별 함수는 조각마다 하나씩. 화면 밖으로 나가면 자동으로 잘리고, 라벨은 화면 안 끝점에 붙는다 |
| `param` | `x`, `y`(t의 식) | `t`[범위] | 매개변수 곡선 |
| `implicit` | `expr` (F(x,y)=0의 F) | `style`, `label`, `label_at`[x,y] | 원·타원·쌍곡선·포물선 |
| `line` | `through`[[p],[q]] 또는 `point`+`slope` | `xrange`, `style`, `label`, `label_at`[x,y] | 직선 (세로선은 through로) |
| `tangent` | `expr`, `x` | `xrange`, `label`, `label_at` | 곡선 위 x에서의 접선 (기울기 자동 계산) |
| `asymptote` | `x` 또는 `y` | `xrange`, `label` | 점근선·기준선(점선) |
| `segment` | `from`, `to` | `style`, `label`, `label_pos` | 선분 |
| `polyline` | `points` | `style` | 꺾은선 (v-t 그래프 등) |
| `point` | `at`[x,y] **또는** `on`(식)+`x` **또는** `intersect`[식1,식2]+`bracket`[lo,hi] | `fill`("filled"/"open"/"none"), `label`, `pos`, `off` | 점. 교점·곡선 위 점은 **직접 계산하지 말고 on/intersect로** |
| `guides` | 점 지정(point와 같음) | `xlabel`, `ylabel`, `to_x`, `to_y`, `xlabel_pos`, `ylabel_pos` | 점에서 축으로 내리는 점선 + 축 위 값 |
| `tick` | `axis`("x"/"y"), `at`, `label` | `mark`(눈금선), `pos`, `off` | 축 위 값 라벨만 |
| `region` | `upper`, `domain` | `lower`(기본 "0"), `hatch` | 두 곡선 사이 넓이 음영 |
| `polygon` | `points` | `labels`[…], `label_pos`[…] ("auto" 가능), `fill`("gray"/"light"), `hatch`, `closed` | 다각형 (꼭짓점 라벨 자동 바깥 배치) |
| `circle` | `center`, `r` | `fill`, `style` | 원 |
| `arc` | `center`, `r`, `from_deg`, `to_deg` | `style` | 호, 부채꼴 테두리 |
| `angle` | `vertex`, `from`, `to` | `label`, `r`, `right`(true면 직각 표시) | 각 표시 |
| `text` | `at`, `text` | `pos`, `off`, `size` | 자유 글자 (영역 이름 S 등) |
| `arrow` | `from`, `to` | `label`, `both`, `lw` | 화살표 (속도·힘·벡터) |
| `dim` | `from`, `to`, `label` | `ticks`[[p,q]…], `head` | 치수선 ↔ (구간 길이, 시간 2t₀) |
| `rect` | `at`(왼쪽 아래), `w`, `h` | `label`, `fill`, `hatch`, `lw` | 물체·상자·구역 |
| `ground` | `from`, `to` | `hatch`(빗금), `label`, `label_at` | 수평면·벽 |
| `wave` | `amplitude`, `wavelength` | `phase`, `y0`, `domain`, `style` | 파동 |

### 과학탐구 elements (graph 안에서 사용)

| kind | 필수 키 | 선택 키 | 용도 |
|---|---|---|---|
| `smooth` | `points` | `corners`, `style`, `label`, `label_at` | 점들을 지나는 매끄러운 곡선 (막전위, 체온, 수온 분포 등 정성적 그래프) |
| `band` | `x`[a,b] 또는 `y`[a,b] | `fill`, `hatch`, `label` | 그래프 위 음영 구간 (자극 구간, 특정 시기) |
| `legend` | `at`, `items`[{style\|marker\|fill, text}] | `dir`("h"/"v"), `gap`, `sample`, `dy` | 그래프 안 범례 (—A ---B) |
| `layers` | `bounds`[위→아래 경계 y] | `x`, `fills`, `hatches`, `labels`, `label_x`, `sides`, `outer` | 매질 층(굴절), 지층 단면(무늬 `..` 사암 `--` 셰일 `oo` 역암 `++` 석회암), 해수층 |
| `ray` | `points` | `arrows`, `style` | 빛·입자 경로 (구간마다 진행 방향 촉) |
| `spring` | `from`, `to` | `coils`, `width`, `label` | 용수철 |
| `block` | `center`, `w`, `h` | `angle`, `label`, `fill` | 기울어진 물체 (빗면 위) |
| `incline` | `origin`, `length`, `angle` | `dir`, `angle_label`, `fill` | 빗면 (직각삼각형 + 각 표시) |
| `pulley` | `center`, `r` | `mount` | 도르래 |
| `element` | `type`, `from`, `to` | `size`, `label`, `label_pos`, `label_off`, `closed`, `text`, `signs` | 회로 소자: `resistor` `battery` `capacitor` `switch` `lamp` `meter`(A·V·G) `diode` `led`. 양끝 도선 자동 |
| `wire` | `points` | `dots`[접점] | 도선과 연결점 ● |
| `field` | `at`, `w`, `h` | `symbol`("x" 들어감 / "dot" 나옴 / "none"), `spacing`, `border`, `fill`, `label` | 균일한 자기장·전기장 영역 |
| `charge` | `at` | `r`, `sign`, `fill`, `label` | 점전하·입자 |
| `particles` | `items`[{at, r, fill, hatch, text}] | `defaults`, `bonds`[[i,j]] | 화학 입자 모형, 분자 모형 |
| `atom` | `at`, `shells`[2,8,1] | `nucleus`, `r0`, `dr`, `label` | 전자 껍질(보어) 모형 |
| `box` | `at`, `w`, `h` | `lines`[문자열 또는 [왼쪽, 오른쪽]], `caption`, `fill` | 반응 전·후 용기, 장치 이름 상자 |
| `beaker` | `at`, `w`, `h` | `level`, `fill`, `label`, `caption` | 비커와 용액 |
| `sarcomere` | `at`, `L`, `A`, `actin` | `h`, `bracket`[[from,to,라벨]] | 근육 원섬유 마디(근절) |
| `star` | `at` | `type`("star"/"sun"/"earth"), `r`, `label` | 천체 기호 |
| `front` | `points` | `type`("cold"/"warm"), `side`, `n`, `size` | 일기도 한랭·온난 전선 |

라벨이 도형 안에 들어가야 할 때(물체 이름, 층 이름 등)는 `text`에 `"inner":true`(선과의 겹침 검사 제외), 무늬 위 글자는 `"bg":true`(흰 바탕).

### 사회탐구 elements (graph 안에서 사용)

| kind | 키 |
|---|---|
| `grid` | `x`[…], `y`[…] 위치에 점선 격자 (`xrange`, `yrange`로 길이 제한) — 수요·공급 그래프 (`econ_supply_demand`) |
| `callout` | `at`(가리킬 점), `box`(상자 가운데), `text`(`\n` 줄바꿈), `size` — 설명 상자 + 지시선 |

벤 다이어그램은 `polygon`(테두리) + `circle` 2~3개 + `text`로 만든다(`soc_venn`).

### 겹침 검사 예외 (`gid`)

- `text`에 `"inner": true`(내부적으로 gid `inner`)면 선과의 겹침만 무시한다. 다른 글자와의 겹침은 검사한다. 막대 안 값, 상자 안 글자 등.
- 격자·지도 육지·경위선·삼각 격자처럼 배경인 선은 내부적으로 gid `bg`로 그려져 검사하지 않는다.

## type: "pedigree" — 가계도 (생명과학)

```json
{"type":"pedigree","width_mm":74,
 "individuals":{"1":{"sex":"M","gen":1,"x":1}, "2":{"sex":"F","gen":1,"x":3,"affected":true},
                "5":{"sex":"M","gen":2,"x":2,"fill":"gray"}},
 "couples":[["1","2"]],
 "families":[{"parents":["1","2"],"kids":["5"]}],
 "legend":[{"sex":"M","fill":"white","text":"정상 남자"},{"sex":"M","fill":"black","text":"(가) 발현 남자"}]}
```
- `sex` M=□, F=○. `affected:true`는 검정, 두 형질은 `fill`("black"/"gray"/"light")이나 `hatch`로 구분.
- `gen`은 세대(위→아래), `x`는 가로 위치. 번호는 기호 아래에 붙는다(`label`로 바꿀 수 있음, ""이면 생략).
- 가계도 문항은 **유전 조건과 그림이 모순 없는지** 먼저 따져 본 뒤 그린다(그림만으로 답이 정해지지 않게).

## type: "solid" — 입체도형

```json
{"type":"solid","width_mm":58,"view":{"angle":35,"depth":0.55},
 "vertices":{"A":[0,0,0],"B":[4,0,0],"C":[2,3,0],"P":[2,1,4]},
 "edges":[["A","B","P","A"], ["C","P"], {"path":["A","C","B"],"hidden":true}],
 "faces":[{"points":["A","B","P"],"fill":"light"}],
 "labels":{"A":"A","B":"B","C":{"text":"C","pos":"auto"},"P":"P"}}
```
- 좌표: x 오른쪽, y 깊이(화면 안쪽), z 위. `view`는 사투상(angle, depth) 또는 `{"azim":-60,"elev":20}` 정사영.
- **숨은 모서리는 `hidden:true`로 직접 지정**한다(자동 판정 안 함). 기출은 뒤쪽 모서리를 반드시 점선으로 그린다.
- 단면·밑면 음영은 `faces`. 원기둥·원뿔 밑면은 `ellipses`(xy평면 원, 뒤쪽 반 점선).

## type: "chart" — 도표 (영어 25번, 사탐 통계)

일반 직교 도표(`bar`, `line`, `stacked`, `dot`, `scatter`)의 기본 옵션은 다음과 같다. 범례는 이름이 있는 계열을 사용하며 산점도는 점별 라벨을 쓴다.

`width_mm`, `height_mm`, `title`, `ylabel`, `xlabel`, `ylim`, `yticks`, `xlim`, `xticks`, `grid`(`true`/`"y"`/`"x"`/`"both"`, 점선 격자),
`yunit`(축 위 왼쪽 단위, 예 `"(%)"`), `xunit`(축 끝 오른쪽 단위), `y_stack`, `legend`(false면 숨김), `legend_loc`, `legend_ncol`, `legend_anchor`([x,y] 축 비율),
`source`(축 아래 오른쪽 작은 글씨, 예 `"* 가상 자료임"`, `"(2023)"`), `source_off`(pt, 기본 16), `lang`(`"en"`이면 Times 계열).
계열 구분은 색 대신 `fill`(`"white"`/`"dark"`/`"light"`/`"gray"`)과 `hatch`(`"...."` 점, `"////"` 빗금).

| kind | 용도 | 키 |
|---|---|---|
| `bar`(기본) / `line` | 묶은 막대·꺾은선 | `categories`, `series`[{name, values, fill, hatch, marker}], `value_labels`, `bar_width`(묶음 전체 폭 0 초과 1 이하), 막대는 `horizontal` 가능 |
| `stacked` | 누적 막대(100% 구성비) | `categories`, `series`, `percent`, `horizontal`, `value_labels`, `bar_width`(묶음 전체 폭 0 초과 1 이하), 막대는 `horizontal` 가능 |
| `pie` | 원·도넛 그래프 | `values`, `labels`, `fills`, `hatches`, `donut`(내부 반지름 비율 0 이상 1 미만, true면 0.55), `center_text`, `start`, `legend_items` |
| `climate` | 기후 그래프(기온 꺾은선+강수량 막대, 왼쪽 ℃·오른쪽 mm) | `temp`, `precip` 각 12개. `categories`를 주면 범주 수와 같은 길이, `temp_range`, `precip_range`, `temp_ticks`, `precip_ticks`, `zero_line`, `sparse_months`, `bar_fill` |
| `pyramid` | 인구 피라미드 | `groups`(아래→위), `male`, `female`(%), `xmax`, `xticks`, `left_label`/`right_label`(기본 남/여), `fill`, `xunit`, `yunit` · `compare_male`, `compare_female`은 점선 계열. 시점마다 전체 합 100%, 반올림 허용 한도는 연령층당 0.1%p, 최대 1%p. 절대량은 `percent:false` |
| `scatter` | 산점도(도시화율 등) | `points`[{x, y, label, pos, marker, fill}], `diag`(y=x 점선), `quadrant`([x0,y0] 사분면 기준선), `xlim`, `ylim` |
| `dot` | 범주별 점 도표(출생률·사망률 비교 등) | `categories`, `series`[{name, values, marker, fill}] · 범주 사이 세로 구분선 자동 |

예제: `soc_climate_graphs`, `soc_population_pyramid`, `soc_stacked_mobility`, `soc_pie_energy`, `wgeo_scatter_urban`, `wgeo_dot_population`, `soc_line_chart`, `eng_bar_chart`.

단일 계열의 막대·선은 `legend:true`로 범례를 켠다. 범주 눈금 일부를 표시할 때는 0부터 시작하는 인덱스를 준다. `percent:true`인 누적 막대는 각 범주의 음수가 아닌 값을 100으로 정규화하므로 합이 양수여야 한다. 원·기후·인구 도표는 전용 축을 사용한다. 공통으로 제목과 출처를 넣을 수 있다. 예제는 `tests/regression/features/`에도 있다.

## type: "ternary" — 삼각 그래프 (산업 구조, 연령층 구성)

`axes`[a, b, c] 세 축 이름(왼쪽 변, 아래 변, 오른쪽 변 순), `step`(눈금 간격, 기본 20), `points`[{a, b, c, label, pos, off, fill:"white"|"black"}] — 세 값의 합은 100,
`arrows`[[i, j]…] (points 번호, 변화 방향). 축 이름은 삼각형 밖, 눈금 숫자는 각 변을 따라 자동. 예제 `soc_ternary_industry`.

## type: "timeline" — 연표 (한국사·동아시아사)

`start`, `end`(연도), `ticks`[{at, label, event}] (event는 선 위 사건명, `\n` 줄바꿈), `periods`[{from, to, label, level, fill}] (위쪽 괄호와 (가)(나) 구간 표시. `fill:"light"`로 기간을 음영 처리한다. 괄호는 사건 글자 위에 자동 배치되고, 겹치는 구간은 `level`을 생략하면 자동으로 위층에 올라간다), `arrow`(끝 화살표, 기본 true), `height_mm`. 예제 `hist_timeline`.

## type: "map" — 실제 지도 (한국지리·세계지리·동아시아사)

Natural Earth(퍼블릭 도메인) 경계를 단순화해 `assets/`에 넣어 두었다. 좌표는 경도 `lon`·위도 `lat`.

| 키 | 설명 |
|---|---|
| `preset` | `world`, `east_asia`, `korea`, `korean_peninsula`, `europe`, `africa`, `americas`, `southeast_asia`, `middle_east` · 또는 `extent`[서, 동, 남, 북] + `detail`(`"110m"`/`"50m"`/`"korea"`) |
| `width_mm` | 폭(높이는 범위 비율로 자동) |
| `land` | `"light"`(연회색, 기본)/`"gray"`/`"white"` · `borders`(국경선, 기본 true) · `frame`(테두리, 기본 true) · `korea_fill` |
| `highlight` | [{`country`:"KOR"(ISO3) 또는 한글 국가명, 또는 `province`:"경기", `fill`, `hatch`}] — 나라·시도 강조 |
| `provinces` | 한국 17개 시도 경계(약칭 서울…제주). korea 계열 preset에서 기본 true |
| `graticule` | `{"lat":[0, 23.5], "lon":[…], "labels":true}` 경위선 점선 · 생략하면 적도가 범위 안일 때 `0°`만 |
| `points` | [{lon, lat, label, pos(`auto` 권장), marker, fill}] — ㉠㉡, A B C |
| `routes` | [{points:[[lon,lat]…], style:"dashed"\|"solid", arrow(기본 true)}] — 이동 경로 |
| `callouts` | [{lon, lat, box:[lon,lat], text}] — 지시선 + 설명 상자 |
| `texts` | [{lon, lat, text, size}] — 바다·지역 이름, 주석 |
| `areas` | [{points:[[lon,lat]…], fill, hatch}] — 임의 영역 빗금 |
| `scale_km` | 축척 막대(km) |

기본 110m에서 빠진 국가가 있으면 50m로 전환한다. 해상도를 직접 지정하면 그 자료에 없는 국가는 오류다. FRA·NOR를 보완했고 `-99`는 국가 코드로 쓰지 않는다. korea 모드에서는 KOR 전체와 개별 시·도를 함께 강조할 수 있다. 작은 국가는 지역 지도로 확대한 뒤 확인한다. 지도에서 `hatch` 값으로 점무늬 `...` 또는 빗금 `////`을 지정한다.

예제: `map_world_points`, `map_east_asia_callouts`, `map_korea_provinces`.
지도 그림은 실제 지형이므로 **문항이 요구하는 지역만** 강조하고, 국경 분쟁 지역은 "현재 기준"처럼 주석을 단다.

## type: "table" — 표

`header`[…], `rows`[[…]…], `col_widths`(생략 시 글자 수로 자동), `header_fill`(기본 true), `first_col_fill`, `header_rows`, `bold_border`, `note`. 빈칸 표기는 `"( ㉠ )"`.
**병합 셀**: 셀 자리에 `{"text":"…","colspan":2}` 또는 `{"text":"…","rowspan":2}`. rowspan으로 덮이는 아랫줄 칸은 그 줄 배열에서 **빼고** 쓴다. 셀별 `"fill"`도 가능. 칸 안 줄바꿈은 `\n`.

## type: "panels" — (가)(나) 묶음

`{"type":"panels","captions":["(가)","(나)"],"gap_mm":8,"panels":[spec1, spec2]}` — 각 패널은 위 type 중 하나. 1~8개를 아래쪽에 맞춘다. 중첩할 수 없고 캡션 수는 패널 수와 같아야 한다. 바깥쪽의 `source`는 공통 주석이고 `shared_legend`는 각 패널의 범례를 대신한다. 예시는 `tests/regression/features/shared.json`에 있다.

## 실행

```bash
python scripts/sfig.py spec.json out/fig.svg          # fig.svg + fig.png(300dpi)
python scripts/sfig.py spec.json out/fig.png --dpi 600
python scripts/sfig.py spec.json out/fig.svg --strict # 겹침 경고가 있으면 종료코드 3
```
종료 코드 0은 저장 완료다. 일반 모드에서 경고가 있어도 파일을 저장한다. `--strict`에서 경고가 있으면 3으로 끝나고 기존 파일도 갱신하지 않는다. 명세·계산 오류는 1이고 인수가 부족하면 2다. 상세 오류는 `--debug`로 본다. SVG 요청 시 같은 이름의 PNG도 만든다. Python에서는 스킬 루트 기준으로 `from scripts.sfig import render` 후 `out, warns = render(spec, "fig.svg", strict=True)`를 호출한다. 결과를 쓰기 전에 경고를 확인한다.

**크기**  `width_mm`은 여백·제목·눈금·출처 포함 최종 폭이다. 기본 60 mm이며 표는 열 너비, 패널은 내부 폭과 간격으로 추정한다. `height_mm`도 주면 종횡비를 유지하며 여백을 둔다. 글꼴과 선의 pt 값은 조판 전 기준이다. 조판은 300 dpi에서 고정하고 PNG만 지정한 dpi에 맞춰 다시 그린다. 픽셀은 가까운 정수로 반올림한다. SVG의 물리 단위는 pt이며 72 pt는 25.4 mm다.

**검사 범위**  최종 화면상의 점·축·선·도형과 라벨, 패널 간 글자, 눈금, 범례, 지도 글자 경계를 검사한다. `inner`는 내부 글자와 도형 선의 충돌 검사를 생략한다. 배경 격자와 지도 바탕은 충돌 대상에서 제외한다. 자동 배치가 어려우면 `pos`와 `off`를 바꾸거나 그림을 넓힌다. `point`의 `bg:true`는 라벨에 흰 테두리를 넣는다. 가계도 관계와 삼각 그래프 구성비 합(100에서 0.5 초과 차이)도 경고한다. 글자 상자 기반 검사이므로 실제 그림 검토가 필요하다.

**입력 한도**  CLI JSON은 최대 1 MiB, 중첩 24단계, 명세 노드 16,000개, 그래프당 요소 512개, 수식 512자·AST 노드 128개다. 명시한 폭·높이는 5~420 mm이고 PNG는 72~1200 dpi, 2,400만 화소 이내다. 수식은 지정한 숫자 연산만 해석한다. 외부 명세 처리 시 별도 프로세스의 자원 제한을 적용한다.

### 외부 명세 실행

`python scripts/render_checked.py spec.json out/figure.svg --timeout 30 --memory-mb 768` 명령으로 macOS와 Linux에서 별도 프로세스를 실행한다. 엄격 모드로 동작하며 기본 제한은 30초, 상주 메모리 768 MiB다. 약 50 ms 간격의 감시라 짧은 사용량 급증을 놓칠 수 있다. 운영 서비스에서는 작업별 권한과 파일 경로, OS 자원 제한도 설정한다.
