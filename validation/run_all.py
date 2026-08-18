"""라벨 검증 전체 실행 엔트리포인트.

사용 예 (Windows):
    python validation\\run_all.py --data "E:\\proj_Imsil_label(20260818)"

동작:
  1) 데이터셋 탐색(이미지/라벨 매칭, 클래스 정의 로드)
  2) 매칭/포맷/split 누수 검증 실행
  3) 통계 산출
  4) reports/ 에 issues.csv, summary.md, stats.json 저장 + 박스 오버레이 샘플
종료 코드: ERROR가 하나라도 있으면 1, 아니면 0
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402
from check_format import check_format  # noqa: E402
from check_pairing import check_pairing  # noqa: E402
from check_split import check_split  # noqa: E402
from stats import compute_stats, print_stats  # noqa: E402
from visualize import visualize  # noqa: E402


def _write_issues_csv(issues, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=["level", "code", "path", "line", "message"])
        writer.writeheader()
        for i in issues:
            writer.writerow(i.as_row())


def _write_summary_md(issues, stats, class_src, out: Path) -> None:
    by_level = Counter(i.level for i in issues)
    by_code = Counter(i.code for i in issues)
    lines = ["# 라벨 검증 요약", ""]
    lines.append(f"- 이미지: {stats['total_images']}장 "
                 f"(라벨 있음 {stats['labeled_images']}, 없음 {stats['unlabeled_images']})")
    lines.append(f"- 박스: {stats['total_boxes']}개")
    lines.append(f"- split별 이미지 수: {stats['images_per_split']}")
    lines.append(f"- 클래스 정의 출처: {class_src if class_src else '없음(추정 불가)'}")
    lines.append("")
    lines.append(f"## 이슈 합계: ERROR {by_level.get('ERROR', 0)} / WARN {by_level.get('WARN', 0)}")
    lines.append("")
    if by_code:
        lines.append("### 코드별 건수")
        for code, n in by_code.most_common():
            lines.append(f"- `{code}`: {n}")
        lines.append("")
    lines.append("## 클래스별 인스턴스 수")
    for c, n in stats["class_counts"].items():
        lines.append(f"- {c}: {n}")
    lines.append("")
    lines.append("자세한 건별 목록은 `issues.csv`, 통계 전체는 `stats.json`을 참고하세요.")
    out.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description="YOLO 라벨 데이터 검증 실행")
    ap.add_argument("--data", required=True, help="데이터셋 루트 폴더 (예: E:\\proj_Imsil_label(20260818))")
    ap.add_argument("--reports", default="reports", help="리포트 출력 폴더 (기본: ./reports)")
    ap.add_argument("--classes", default=None, help="클래스 정의 파일 경로(직접 지정, 선택)")
    ap.add_argument("--no-hash", action="store_true", help="split 누수 검사 시 이미지 해시 생략(빠름)")
    ap.add_argument("--no-visualize", action="store_true", help="박스 오버레이 시각화 생략")
    ap.add_argument("--viz-n", type=int, default=20, help="시각화할 이미지 수 (기본 20)")
    args = ap.parse_args()

    root = Path(args.data)
    if not root.exists():
        print(f"[오류] 데이터 폴더가 존재하지 않습니다: {root}")
        return 2

    reports = Path(args.reports)
    reports.mkdir(parents=True, exist_ok=True)

    print(f"데이터셋 탐색: {root}")
    samples = common.build_samples(root)
    if not samples:
        print("[경고] 이미지를 찾지 못했습니다. 폴더 경로/구조를 확인하세요.")

    if args.classes:
        cpath = Path(args.classes)
        names = [
            ln.strip()
            for ln in cpath.read_text(encoding="utf-8", errors="replace").splitlines()
            if ln.strip()
        ]
        class_names, class_src = names, str(cpath)
    else:
        class_names, src_path = common.load_class_names(root)
        class_src = str(src_path) if src_path else None
    if class_names:
        print(f"클래스 {len(class_names)}개 로드: {class_names} (출처: {class_src})")
    else:
        print("클래스 정의를 찾지 못했습니다. 클래스 범위 검사는 생략됩니다.")

    issues = []
    print("\n[1/3] 이미지-라벨 매칭 검증...")
    issues += check_pairing(root, samples)
    print("[2/3] 라벨 포맷/박스 검증...")
    issues += check_format(samples, class_names)
    print("[3/3] split 누수 검증...")
    issues += check_split(samples, hash_images=not args.no_hash)

    stats = compute_stats(samples, class_names)

    _write_issues_csv(issues, reports / "issues.csv")
    (reports / "stats.json").write_text(
        json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    _write_summary_md(issues, stats, class_src, reports / "summary.md")

    if not args.no_visualize:
        visualize(samples, reports / "overlays", args.viz_n, class_names)

    print()
    print_stats(stats)

    n_err = sum(1 for i in issues if i.level == "ERROR")
    n_warn = sum(1 for i in issues if i.level == "WARN")
    print("\n=== 검증 결과 ===")
    print(f"ERROR {n_err}건 / WARN {n_warn}건")
    print(f"리포트 저장 위치: {reports.resolve()}")
    print(" - issues.csv  : 문제 건별 목록")
    print(" - summary.md  : 요약")
    print(" - stats.json  : 통계 전체")
    if not args.no_visualize:
        print(" - overlays/   : 박스 오버레이 시각 검수 이미지")

    return 1 if n_err else 0


if __name__ == "__main__":
    raise SystemExit(main())
