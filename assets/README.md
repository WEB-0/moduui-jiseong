# assets — 지도 경계 데이터

| 파일 | 내용 | 원자료 |
|---|---|---|
| `world_110m.json` | 세계 국가 경계(1:110m, 단순화) | Natural Earth Admin 0 – Countries 1:110m |
| `world_50m.json` | 세계 국가 경계(1:50m, 단순화) — 동아시아·유럽 등 지역 지도 | Natural Earth Admin 0 – Countries 1:50m |
| `korea_admin1.json` | 우리나라 17개 시·도 경계(약칭 서울…제주) | Natural Earth Admin 1 – States, Provinces 1:10m |
| `korea_outline.json` | 남북한 외곽선(시·도 경계 합침) | 위 자료에서 생성 |

- 출처: Natural Earth (https://www.naturalearthdata.com). [Natural Earth의 이용 조건](https://www.naturalearthdata.com/about/terms-of-use/)을 확인한다. 원자료는 퍼블릭 도메인으로 제공된다.
- 가공: 좌표를 RDP 알고리즘으로 단순화하고 소수 3자리로 줄였다. 형식: world·admin1은 `[{"name", "ko"(한글명), "iso"(ISO3, 세계만), "rings": [[[lon, lat], ...], ...]}, ...]`, outline은 `{"KOR": rings, "PRK": rings}`.
- 국경은 Natural Earth의 사실상(de facto) 경계를 따른다. 분쟁 지역은 범위와 기준 연도를 별도로 확인한다. 이 자료만으로 최신 경계나 소속을 단정하지 않는다.

## 동봉 자료 식별

기존 JSON 원본을 사용했다. 최초 취득일, 원자료 배포 버전 및 원 가공 스크립트는 제공본에서 확인되지 않는다. 아래 값은 동봉본의 SHA-256이다. 검증 스크립트가 레코드 수, 좌표 범위와 링 폐합을 확인한다.

- korea_admin1.json  04d81f479ffda2d503f16426f6890a7f1c4daba549656514dc8c4f6c23187371
- korea_outline.json  5b47f01fbffcf70f40018d0443ba01763aefc272b21c264f83df28220001d53e
- world_110m.json  dc4477d83ef62d32423de99277744efa8dc910701b61885ac7f8d8a3c91efee7
- world_50m.json  5ed4156efb13ad0d7924ac35f4b0a6e21a0c3c2d2e395bc86e9d9d8445bf89d3
