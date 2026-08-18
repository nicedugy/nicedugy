"""데이터셋 통계 산출: split/클래스 분포, 박스 크기 등."""
from __future__ import annotations

import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402
from common import Sample, parse_label_file  # noqa: E402


def compute_stats(
    samples: list[Sample], class_names: Optional[list[str]] = None
) -> dict:
    total_images = len(samples)
    labeled_images = sum(1 for s in samples if s.label is not None)

    images_per_split: Counter = Counter(s.split for s in samples)
    class_counts: Counter = Counter()
    class_counts_per_split: dict[str, Counter] = defaultdict(Counter)
    boxes_per_image: list[int] = []
    areas: list[float] = []
    aspects: list[float] = []

    for s in samples:
        if s.label is None:
            boxes_per_image.append(0)
            continue
        objects, _ = parse_label_file(s.label)
        boxes_per_image.append(len(objects))
        for obj in objects:
            class_counts[obj.class_id] += 1
            class_counts_per_split[s.split][obj.class_id] += 1
            areas.append(obj.w * obj.h)
            if obj.h > 0:
                aspects.append(obj.w / obj.h)

    def _summary(values: list[float]) -> dict:
        if not values:
            return {"count": 0}
        s = sorted(values)
        n = len(s)
        return {
            "count": n,
            "min": round(s[0], 6),
            "median": round(s[n // 2], 6),
            "max": round(s[-1], 6),
            "mean": round(sum(s) / n, 6),
        }

    def _cname(cid: int) -> str:
        if class_names and 0 <= cid < len(class_names):
            return f"{cid}:{class_names[cid]}"
        return str(cid)

    return {
        "total_images": total_images,
        "labeled_images": labeled_images,
        "unlabeled_images": total_images - labeled_images,
        "total_boxes": sum(boxes_per_image),
        "images_per_split": dict(sorted(images_per_split.items())),
        "class_counts": {_cname(c): n for c, n in sorted(class_counts.items())},
        "class_counts_per_split": {
            split: {_cname(c): n for c, n in sorted(cc.items())}
            for split, cc in sorted(class_counts_per_split.items())
        },
        "boxes_per_image": _summary([float(b) for b in boxes_per_image]),
        "box_area_norm": _summary(areas),
        "box_aspect_wh": _summary(aspects),
    }


def print_stats(stats: dict) -> None:
    print("=== 데이터셋 통계 ===")
    print(f"이미지 총 {stats['total_images']}장 "
          f"(라벨 있음 {stats['labeled_images']}, 없음 {stats['unlabeled_images']})")
    print(f"박스 총 {stats['total_boxes']}개")
    print(f"split별 이미지 수: {stats['images_per_split']}")
    print(f"클래스별 인스턴스 수: {stats['class_counts']}")
    if stats["class_counts_per_split"]:
        print("split별 클래스 분포:")
        for split, cc in stats["class_counts_per_split"].items():
            print(f"  - {split}: {cc}")
    print(f"이미지당 박스 수: {stats['boxes_per_image']}")
    print(f"박스 정규화 면적: {stats['box_area_norm']}")
    print(f"박스 종횡비(w/h): {stats['box_aspect_wh']}")


def _main() -> int:
    import argparse
    import json

    ap = argparse.ArgumentParser(description="데이터셋 통계")
    ap.add_argument("--data", required=True, help="데이터셋 루트 폴더")
    ap.add_argument("--json", action="store_true", help="JSON으로 출력")
    args = ap.parse_args()

    root = Path(args.data)
    samples = common.build_samples(root)
    class_names, _ = common.load_class_names(root)
    stats = compute_stats(samples, class_names)
    if args.json:
        print(json.dumps(stats, ensure_ascii=False, indent=2))
    else:
        print_stats(stats)
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
