# 라벨(Annotation) 검증 도구

소 모니터링(BCS-YOLO) 프로젝트의 **YOLO 형식 라벨 데이터**를 로컬에서 검증하는 스크립트 모음입니다.
데이터가 로컬 PC에만 있으므로, 아래 절차대로 **본인 PC에서 직접 실행**합니다.

## 검증 항목

| 구분 | 항목 | 코드(issues.csv) |
| --- | --- | --- |
| 매칭/무결성 | 이미지↔라벨 1:1, 고아 라벨, 빈 라벨 | `missing_label`, `orphan_label`, `empty_label` |
| 포맷 | 필드 개수, 클래스 정수/범위, 좌표 0~1, w·h>0, 경계 초과 | `bad_field_count`, `class_not_int`, `class_out_of_range`, `coord_out_of_range`, `nonpositive_box`, `box_exceeds_image` |
| 박스 이상치 | 지나치게 작은 박스, 중복 박스, 폴리곤 형식 감지 | `tiny_box`, `duplicate_box`, `polygon_format` |
| split 누수 | train/val/test 간 파일명·이미지 내용 중복 | `split_name_collision`, `duplicate_image`, `split_leakage` |
| 통계 | 클래스/‍split 분포, 박스 크기·종횡비 | (stats.json) |

`ERROR`는 반드시 수정, `WARN`은 확인 후 판단이 필요한 항목입니다.

## 기대하는 데이터 구조 (YOLO)

다음 두 배치를 자동 인식합니다.

```
# (A) images/labels 분리 + split
proj_Imsil_label(20260818)/
├── images/{train,val,test}/*.jpg
├── labels/{train,val,test}/*.txt
└── dataset.yaml            # names: [...] (선택)

# (B) 이미지와 라벨이 같은 폴더
proj_Imsil_label(20260818)/
├── xxx.jpg
├── xxx.txt
└── classes.txt             # (선택)
```

- 라벨 각 줄: `class_id cx cy w h` (좌표는 0~1로 정규화)
- 클래스 이름은 `dataset.yaml`/`data.yaml`의 `names` 또는 `classes.txt`에서 자동 로드 (없으면 클래스 범위 검사만 생략)

> 실제 폴더 구조/포맷이 위와 다르면 알려주세요. 그에 맞춰 스크립트를 조정하겠습니다.

## 설치 (로컬 PC, 최초 1회)

Python 3.9+ 가 필요합니다. 외부 의존성은 `Pillow`(시각화), `PyYAML`(선택)뿐입니다.

```powershell
# 저장소를 로컬로 받은 폴더에서
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

## 실행

```powershell
python validation\run_all.py --data "E:\proj_Imsil_label(20260818)"
```

주요 옵션:

- `--reports <폴더>` : 리포트 출력 위치(기본 `./reports`)
- `--classes <파일>` : 클래스 정의 파일을 직접 지정
- `--no-visualize` : 박스 오버레이 이미지 생성 생략
- `--viz-n <N>` : 시각화 이미지 수(기본 20)
- `--no-hash` : split 누수 검사에서 이미지 해시 생략(대용량일 때 빠름)

개별 검사만 실행할 수도 있습니다.

```powershell
python validation\check_pairing.py --data "E:\proj_Imsil_label(20260818)"
python validation\check_format.py  --data "E:\proj_Imsil_label(20260818)"
python validation\check_split.py   --data "E:\proj_Imsil_label(20260818)"
python validation\stats.py         --data "E:\proj_Imsil_label(20260818)" --json
```

## 결과물 (`reports/`)

- `issues.csv` : 문제 건별 목록(level, code, path, line, message) — Excel에서 바로 열림(UTF-8-SIG)
- `summary.md` : 요약(이슈 합계, 코드별 건수, 클래스 분포)
- `stats.json` : 통계 전체
- `overlays/` : 박스를 그린 시각 검수용 이미지

## 검증 워크플로우

1. `run_all.py` 실행 → `reports/` 생성
2. `issues.csv`의 `ERROR` 수정(어노테이션 툴로 복귀) → 재실행 (ERROR 0 될 때까지)
3. `overlays/`로 박스 품질·클래스 오분류 눈으로 확인 (규모가 크면 [FiftyOne](https://docs.voxel51.com/) 권장)
4. `stats.json`으로 split/클래스 분포 최종 확인 후 학습 데이터로 확정
