"""라벨 포맷/좌표/클래스 범위 및 박스 이상치 검증."""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402
from common import Issue, Sample, iou_xywh, parse_label_file  # noqa: E402

# 정규화 면적이 이 값보다 작으면 "지나치게 작은 박스"로 경고
TINY_AREA = 0.0005
# 같은 파일 내 두 박스의 IoU가 이 값 이상이면 중복 의심
DUP_IOU = 0.95


def check_format(
    samples: list[Sample], class_names: Optional[list[str]] = None
) -> list[Issue]:
    issues: list[Issue] = []
    nc = len(class_names) if class_names else None

    for s in samples:
        if s.label is None:
            continue
        objects, parse_issues = parse_label_file(s.label)
        issues.extend(parse_issues)

        for obj in objects:
            if nc is not None and obj.class_id >= nc:
                issues.append(
                    Issue(
                        "ERROR",
                        "class_out_of_range",
                        str(s.label),
                        obj.line_no,
                        f"클래스 ID {obj.class_id} 가 정의된 클래스 수({nc})를 벗어났습니다",
                    )
                )
            if obj.w * obj.h < TINY_AREA:
                issues.append(
                    Issue(
                        "WARN",
                        "tiny_box",
                        str(s.label),
                        obj.line_no,
                        f"박스가 지나치게 작습니다(정규화 면적={obj.w * obj.h:.6f})",
                    )
                )

        for i in range(len(objects)):
            for j in range(i + 1, len(objects)):
                if (
                    objects[i].class_id == objects[j].class_id
                    and iou_xywh(objects[i], objects[j]) >= DUP_IOU
                ):
                    issues.append(
                        Issue(
                            "WARN",
                            "duplicate_box",
                            str(s.label),
                            objects[j].line_no,
                            f"거의 동일한 중복 박스로 보입니다(line {objects[i].line_no}와 IoU>={DUP_IOU})",
                        )
                    )
    return issues


def _main() -> int:
    import argparse

    ap = argparse.ArgumentParser(description="라벨 포맷 검증")
    ap.add_argument("--data", required=True, help="데이터셋 루트 폴더")
    args = ap.parse_args()

    root = Path(args.data)
    samples = common.build_samples(root)
    class_names, _ = common.load_class_names(root)
    issues = check_format(samples, class_names)
    for i in issues:
        print(f"[{i.level}] {i.code}: {i.path}:{i.line} :: {i.message}")
    print(f"총 {len(issues)}건")
    return 1 if any(i.level == "ERROR" for i in issues) else 0


if __name__ == "__main__":
    raise SystemExit(_main())
