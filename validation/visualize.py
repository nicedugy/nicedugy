"""박스 오버레이 시각 검수용 이미지 생성.

샘플 이미지 위에 라벨 박스를 그려 reports/overlays/에 저장한다.
사람이 눈으로 "박스가 소를 제대로 감쌌는지 / 클래스가 맞는지"를 확인하는 용도.
"""
from __future__ import annotations

import random
import sys
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402
from common import Sample, parse_label_file  # noqa: E402

_PALETTE = [
    (230, 25, 75), (60, 180, 75), (0, 130, 200), (245, 130, 48),
    (145, 30, 180), (70, 240, 240), (240, 50, 230), (210, 245, 60),
    (250, 190, 190), (0, 128, 128), (170, 110, 40), (128, 0, 0),
]


def _color(cid: int) -> tuple[int, int, int]:
    return _PALETTE[cid % len(_PALETTE)]


def visualize(
    samples: list[Sample],
    out_dir: Path,
    n: int = 20,
    class_names: Optional[list[str]] = None,
    seed: int = 0,
) -> list[Path]:
    try:
        from PIL import Image, ImageDraw
    except Exception as e:  # noqa: BLE001
        print(f"[visualize] Pillow가 필요합니다: {e}")
        return []

    out_dir.mkdir(parents=True, exist_ok=True)
    labeled = [s for s in samples if s.label is not None]
    if not labeled:
        print("[visualize] 라벨이 있는 이미지가 없어 시각화를 건너뜁니다.")
        return []

    rng = random.Random(seed)
    picks = labeled if len(labeled) <= n else rng.sample(labeled, n)

    written: list[Path] = []
    for s in picks:
        try:
            img = Image.open(s.image).convert("RGB")
        except Exception as e:  # noqa: BLE001
            print(f"[visualize] 이미지 열기 실패 {s.image}: {e}")
            continue
        w, h = img.size
        draw = ImageDraw.Draw(img)
        objects, _ = parse_label_file(s.label)
        for obj in objects:
            x1 = (obj.cx - obj.w / 2) * w
            y1 = (obj.cy - obj.h / 2) * h
            x2 = (obj.cx + obj.w / 2) * w
            y2 = (obj.cy + obj.h / 2) * h
            color = _color(obj.class_id)
            draw.rectangle([x1, y1, x2, y2], outline=color, width=3)
            if class_names and 0 <= obj.class_id < len(class_names):
                label = f"{obj.class_id}:{class_names[obj.class_id]}"
            else:
                label = str(obj.class_id)
            draw.text((x1 + 2, max(0, y1 - 12)), label, fill=color)

        out_path = out_dir / f"{s.split}__{s.image.stem}.jpg"
        img.save(out_path, quality=85)
        written.append(out_path)

    print(f"[visualize] {len(written)}장 저장 -> {out_dir}")
    return written


def _main() -> int:
    import argparse

    ap = argparse.ArgumentParser(description="박스 오버레이 시각화")
    ap.add_argument("--data", required=True, help="데이터셋 루트 폴더")
    ap.add_argument("--reports", default="reports", help="리포트 출력 폴더")
    ap.add_argument("-n", type=int, default=20, help="시각화할 이미지 수")
    args = ap.parse_args()

    root = Path(args.data)
    samples = common.build_samples(root)
    class_names, _ = common.load_class_names(root)
    visualize(samples, Path(args.reports) / "overlays", args.n, class_names)
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
