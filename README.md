# 전공·직무 추천: 과목에서 채용공고까지

고등학생이 관심사를 말하면 **어느 전공에 가서, 어떤 과목을 듣고, 어떤 직무로 갈 수 있는지**를 근거와 함께 추천합니다.

> **만드는 중입니다.** 추천 앱까지 있고, 추천이 정말 맞는지 사람이 채점하는 평가는 아직 하지 않았습니다. 전체 계획은 [설계 문서](docs/설계.md)에 있습니다.

| 단계 | 내용 | 상태 |
|---|---|---|
| 1 | 설계 | 완료 |
| 2 | 자료와 역량 사전 | 완료 |
| 3 | 과목과 공고에서 역량 뽑기, 그래프 | 완료 |
| 4 | 추천 앱 | 완료, 설명 문단 확인 중 |
| 5 | 평가 | 채점표 완료, 채점 전 |

## 지금 있는 것

- **`data/학과별_공통과목.csv`**: 10곳 이상의 대학에 있는 128개 학과가 공통으로 여는 과목
- **`src/skills/역량사전.yaml`**: 역량 102개. 공고의 `안전관리`와 대학의 `소방학개론`을 같은 역량 `Occupational Safety`로 바꿔 줍니다.
- **`data/예시공고.json`**: 직접 쓴 가상의 신입 공고 32개. 실제 회사나 공고가 아닙니다.
- **`src/collect/`**: 교육부 자료에서 공통 과목을 뽑고, 고용24 공고를 날짜별로 모으는 코드
- **`src/extract/`**: 과목과 공고에서 LLM으로 역량을 뽑고, 근거가 없는 것을 코드로 버립니다.
- **`src/graph/`**: 전공과 직무를 잇는 그래프를 만들고 점수를 계산합니다. 여기서는 LLM을 쓰지 않습니다.
- **`src/app/`**: 질문 3개를 받아 추천하는 앱. 명령줄과 웹 화면이 같은 코드를 씁니다.
- **`src/evaluate/human.py`**: 앱의 1위 직무와 무작위 직무를 섞은 채점표를 만들고, 여러 사람의 채점을 모읍니다.
- **`evaluation/과목역량_정답표.json`**: 16개 학과의 정답표. AI가 만들었고 사람의 검토는 아직 받지 않았습니다.

## 실행하기

Python 3.12 이상이 필요합니다.

```
pip install -r requirements.txt
python -m pytest                 # 자동 테스트
python -m src.skills.check       # 역량 사전 점검
```

앱을 쓰려면 `.env`에 `OPENAI_API_KEY`가 필요합니다. 예시 공고로 만든 그래프가 들어 있어 바로 실행할 수 있습니다.

```
python -m src.app.web example    # 웹 화면 http://127.0.0.1:5000
python -m src.app.cli example    # 명령줄
python -m src.app.check example  # 점검용 학생 13명
```

그래프를 직접 만들려면 `.env`에 `OPENAI_API_KEY`가 필요합니다. 받은 답은 저장되어, 다시 실행하면 새로 물어야 할 것만 묻습니다.

```
python -m src.extract.majors sample   # 5개 학과만 먼저 확인
python -m src.extract.majors score    # 정답표와 비교
python -m src.graph.build             # 전체를 뽑고 그래프 만들기
python -m src.graph.build why 통계학과  # 추천 이유를 과목과 공고 구절로 보기
```

고용24 공고를 받으려면 `.env`에 [오픈API](https://www.work24.go.kr) 인증키 `WORK24_API_KEY`를 적고 `python -m src.collect.work24`를 실행합니다.

## 자료 출처

- **과목:** 교육부, [학교별 교육편제단위의 교육과정_대학](https://www.data.go.kr/data/15152060/fileData.do) (2026-09-28). 원본에서 학과별 공통 과목만 뽑아 정리했습니다.
- **공고:** 고용24 공채속보. 이용 조건에 따라 공고 원문과 추출 결과는 올리지 않습니다.

AI 코딩 도구 Claude Code를 함께 써서 만들고 있습니다.
