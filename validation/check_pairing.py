"""이미지 <-> 라벨 매칭 및 무결성 검증."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402
from common import Issue, Sample  # noqa: E402


def check_pairing(root: Path, samples: list[Sample]) -> list[Issue]:
    issues: list[Issue] = []

    matched_labels: set[Path] = set()
    for s in samples:
        if s.label is None:
            issues.append(
                Issue(
                    "WARN",
                    "missing_label",
                    str(s.image),
                    None,
                    "매칭되는 라벨(.txt)이 없습니다. 배경(객체 없음) 이미지라면 빈 .txt 파일을 두는 것이 안전합니다",
                )
            )
            continue
        matched_labels.add(s.label.resolve())
        try:
            if s.label.stat().st_size == 0:
                issues.append(
                    Issue("WARN", "empty_label", str(s.label), None, "라벨 파일이 비어 있습니다(객체 없음)")
                )
        except OSError:
            pass

    all_labels = common.find_label_files(root)
    for lbl in all_labels:
        if lbl.resolve() not in matched_labels:
            issues.append(
                Issue(
                    "ERROR",
                    "orphan_label",
                    str(lbl),
                    None,
                    "대응하는 이미지가 없는 라벨 파일입니다(고아 라벨)",
                )
            )
    return issues


def _main() -> int:
    import argparse

    ap = argparse.ArgumentParser(description="이미지-라벨 매칭 검증")
    ap.add_argument("--data", required=True, help="데이터셋 루트 폴더")
    args = ap.parse_args()

    root = Path(args.data)
    samples = common.build_samples(root)
    issues = check_pairing(root, samples)
    for i in issues:
        print(f"[{i.level}] {i.code}: {i.path} :: {i.message}")
    print(f"총 {len(issues)}건")
    return 1 if any(i.level == "ERROR" for i in issues) else 0


if __name__ == "__main__":
    raise SystemExit(_main())
