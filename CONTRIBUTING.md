# 처음 기여하는 분께

교과 내용을 읽고 틀린 곳을 찾는 일도 기여입니다. 학생 정보나 시험지 원본은 올리지 마세요. 공개할 수 있는 간단한 가상 수치로 설명하면 충분합니다.

## 코드 없이 참여하기

1. Issues에서 비슷한 요청을 검색한 다음 **New issue**를 엽니다.
2. **교과 그림 제안**에는 과목, 표시할 조건과 감춰야 할 단서를 적습니다. 예를 들어 “축삭의 두 구간은 6 cm, 9 cm로 그리되 속도는 학생이 구해야 합니다.”
3. **문항 검토**에는 예제 이름과 번호, 직접 구한 답, 판단 근거를 적습니다. 독립적인 풀이를 환영합니다.
4. **출력 오류**에는 운영체제, 사용한 앱, 예제 경로와 달라진 부분을 적습니다. 화면을 올릴 때는 이름과 파일 경로를 가려 주세요.

## 첫 PR 보내기

[첫 기여 이슈](https://github.com/WEB-0/moduui-jiseong/issues?q=is%3Aissue%20is%3Aopen%20label%3A%22good%20first%20issue%22)를 고르거나 새로운 작업을 제안해 주세요. 관심 있는 이슈에 댓글을 남기면 중복 작업을 줄일 수 있습니다.

**브라우저만 사용하는 경우**에는 [문항 예제 폴더](https://github.com/WEB-0/moduui-jiseong/tree/main/examples/documents)에서 `Add file → Create new file`로 새 파일을 만들어도 됩니다. [표 예제](examples/documents/sample.json)를 참고해 직접 만든 문제를 입력하고 변경 제안과 PR을 보냅니다. 실행하지 못했다면 PR에 검사를 부탁해 주세요.

**로컬에서 실행하는 경우**에는 [저장소를 포크](https://github.com/WEB-0/moduui-jiseong/fork)하고 자신의 포크를 복제합니다. [설치 안내](README.md#실행해-보기)의 복제 명령에서 `WEB-0`만 본인 계정명으로 바꾸고 환경을 준비하세요.

```bash
git switch -c example/first-question
cp examples/documents/sample.json examples/documents/my-question.json
```

새 파일만 열어 직접 만든 문제로 바꿔 주세요. [문항 형식](references/documents.md)의 객관식 정답 번호는 1부터 시작합니다. [그림 명세](references/spec.md)에 맞춰 필요한 요소만 고칩니다.

```bash
python scripts/build_exam.py examples/documents/my-question.json output/my-question
python scripts/check_exam.py output/my-question
git add examples/documents/my-question.json
git diff --cached
git commit -m "창작 문항 예제 추가"
git push -u origin example/first-question
```

GitHub에서 원본 저장소의 `main`으로 Pull Request를 열고 관련 이슈가 있으면 연결해 주세요. 확인하지 못한 환경도 솔직하게 적어 주세요. 테스트 통과 후 유지관리자가 검토하고 병합합니다.

## 어디를 고치면 될까요?

| 기여 | 경로 | 확인할 사항 |
| --- | --- | --- |
| 문항 세트 | `examples/documents/*.json` | 한글·Word 생성, 독립 풀이, 선택지와 단위 |
| 그림 한 장 | `examples/*.json` | `python scripts/sfig.py examples/math_area.json output/area.svg --strict`에서 입력을 새 파일로 교체 |
| 새 그림 요소 | `scripts/sfig*.py`, `references/spec.md` | 정상 예제와 실패해야 하는 입력, 위치 또는 수치 검사 |
| 문서 배치 | `scripts/exam_*.py`, `tests/test_documents.py` | 폭과 높이, 쪽 분리, 원본 이미지 유지 |

그림과 문항 예제는 경로에 맞춰 자동으로 검사합니다. 새 그림을 넣을 때 기본 예제 목록은 수정하지 않아도 됩니다. 개인 문서나 생성한 시험지 전체를 커밋하지 마세요. 미리보기와 갤러리는 필요할 때 유지관리자가 갱신합니다.

## 검토 기준

- 맞춤법·설명 수정은 바뀐 부분을 읽고 링크를 확인합니다.
- 문항은 그림의 수치, 발문, 선택지, 정답과 해설이 일치하는지 다른 사람이 풀어 봅니다.
- 렌더러 변경은 수정 전후 결과와 재현 가능한 테스트를 함께 검토합니다.
- 앱 출력 검토가 필요하면 [PDF 검사 안내](references/documents.md#출력-검증)를 참고하세요. 문서 내부 검사와 실제 앱 출력 결과를 구분해 적어 주세요.

전체 검사는 루트에서 실행합니다.

```bash
python tests/test_documents.py
python tests/check_examples.py
python tests/check_numeric.py
python tests/run_tests.py
python tests/run_regression.py
```

[GitHub에서 포크로 PR 보내기](https://docs.github.com/en/pull-requests/collaborating-with-pull-requests/proposing-changes-to-your-work-with-pull-requests/creating-a-pull-request-from-a-fork)
