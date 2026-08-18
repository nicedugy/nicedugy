"""YOLO 라벨 검증용 공용 유틸리티.

대상: YOLO 스타일 검출 데이터셋
- 이미지 1장당 같은 이름의 `.txt` 라벨 1개
- 각 줄은 `class_id cx cy w h` (좌표는 0~1로 정규화)
- 폴리곤/세그먼트 형식(`class x1 y1 x2 y2 ...`)도 감지하여 경고 처리

이 모듈은 Windows/Linux/macOS 모두에서 동작하도록 `pathlib`만 사용한다.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff"}
# 라벨 폴더에 흔히 섞여 있는, 라벨이 아닌 .txt 파일들
LABEL_DENYLIST = {"classes.txt", "readme.txt", "notes.txt", "predefined_classes.txt"}
SPLIT_ALIASES = {
    "train": "train",
    "val": "val",
    "valid": "val",
    "validation": "val",
    "test": "test",
}
EPS = 1e-6


@dataclass
class Issue:
    """검증 과정에서 발견한 개별 문제."""

    level: str  # "ERROR" 또는 "WARN"
    code: str
    path: str
    line: Optional[int]
    message: str

    def as_row(self) -> dict:
        return {
            "level": self.level,
            "code": self.code,
            "path": self.path,
            "line": self.line if self.line is not None else "",
            "message": self.message,
        }


@dataclass
class BoxObject:
    """라벨 한 줄에서 파싱한 박스(또는 폴리곤에서 유도한 박스)."""

    class_id: int
    cx: float
    cy: float
    w: float
    h: float
    line_no: int
    n_tokens: int


@dataclass
class Sample:
    """이미지 1장과 매칭된 라벨(없을 수 있음)."""

    image: Path
    label: Optional[Path]
    split: str


def find_images(root: Path) -> list[Path]:
    return sorted(
        p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in IMAGE_EXTS
    )


def find_label_files(root: Path) -> list[Path]:
    out: list[Path] = []
    for p in root.rglob("*.txt"):
        if not p.is_file():
            continue
        if p.name.lower() in LABEL_DENYLIST:
            continue
        out.append(p)
    return sorted(out)


def candidate_label_paths(img: Path) -> list[Path]:
    """이미지 경로로부터 가능한 라벨 경로 후보를 생성한다.

    1) 경로 중 'images' 세그먼트를 'labels'로 치환 (YOLO 표준 배치)
    2) 같은 폴더에 동일 stem의 .txt
    """
    cands: list[Path] = []
    parts = list(img.parts)
    for i, part in enumerate(parts):
        if part.lower() == "images":
            swapped = parts.copy()
            swapped[i] = "labels"
            cands.append(Path(*swapped).with_suffix(".txt"))
    cands.append(img.with_suffix(".txt"))

    seen: set[Path] = set()
    uniq: list[Path] = []
    for c in cands:
        if c not in seen:
            seen.add(c)
            uniq.append(c)
    return uniq


def find_label_for_image(img: Path) -> Optional[Path]:
    for cand in candidate_label_paths(img):
        if cand.is_file():
            return cand
    return None


def detect_split(path: Path) -> str:
    for part in path.parts:
        key = part.lower()
        if key in SPLIT_ALIASES:
            return SPLIT_ALIASES[key]
    return "unknown"


def build_samples(root: Path) -> list[Sample]:
    samples: list[Sample] = []
    for img in find_images(root):
        label = find_label_for_image(img)
        samples.append(Sample(image=img, label=label, split=detect_split(img)))
    return samples


def load_class_names(root: Path) -> tuple[Optional[list[str]], Optional[Path]]:
    """dataset.yaml/data.yaml 또는 classes.txt에서 클래스 이름 목록을 읽는다."""
    for name in ("dataset.yaml", "data.yaml", "data.yml", "dataset.yml"):
        for f in sorted(root.rglob(name)):
            names = _names_from_yaml(f)
            if names:
                return names, f
    for name in ("classes.txt", "predefined_classes.txt"):
        for f in sorted(root.rglob(name)):
            lines = [
                ln.strip()
                for ln in f.read_text(encoding="utf-8", errors="replace").splitlines()
                if ln.strip()
            ]
            if lines:
                return lines, f
    return None, None


def _names_from_yaml(path: Path) -> Optional[list[str]]:
    try:
        import yaml  # PyYAML
    except Exception:
        return None
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8", errors="replace"))
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    names = data.get("names")
    if isinstance(names, list):
        return [str(n) for n in names]
    if isinstance(names, dict):
        try:
            items = sorted((int(k), str(v)) for k, v in names.items())
            return [v for _, v in items]
        except Exception:
            return [str(v) for v in names.values()]
    return None


def parse_label_file(label_path: Path) -> tuple[list[BoxObject], list[Issue]]:
    """라벨 파일을 파싱하며 포맷 오류를 수집한다."""
    objects: list[BoxObject] = []
    issues: list[Issue] = []
    try:
        text = label_path.read_text(encoding="utf-8", errors="replace")
    except Exception as e:  # noqa: BLE001
        issues.append(
            Issue("ERROR", "label_read_error", str(label_path), None, f"라벨 파일을 읽을 수 없습니다: {e}")
        )
        return objects, issues

    for idx, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line:
            continue
        tokens = line.split()
        n = len(tokens)

        try:
            class_id = int(tokens[0])
        except ValueError:
            issues.append(
                Issue("ERROR", "class_not_int", str(label_path), idx, f"클래스 ID가 정수가 아닙니다: '{tokens[0]}'")
            )
            continue
        if class_id < 0:
            issues.append(
                Issue("ERROR", "class_negative", str(label_path), idx, f"클래스 ID가 음수입니다: {class_id}")
            )

        if n == 5:
            try:
                cx, cy, w, h = (float(t) for t in tokens[1:5])
            except ValueError:
                issues.append(
                    Issue("ERROR", "coord_not_float", str(label_path), idx, f"좌표를 실수로 변환할 수 없습니다: '{line}'")
                )
                continue
            for cname, v in (("cx", cx), ("cy", cy), ("w", w), ("h", h)):
                if not (0.0 - EPS <= v <= 1.0 + EPS):
                    issues.append(
                        Issue(
                            "ERROR",
                            "coord_out_of_range",
                            str(label_path),
                            idx,
                            f"{cname}={v} 가 정규화 범위(0~1)를 벗어났습니다",
                        )
                    )
            if w <= 0 or h <= 0:
                issues.append(
                    Issue("ERROR", "nonpositive_box", str(label_path), idx, f"박스 w/h가 0 이하입니다 (w={w}, h={h})")
                )
            if (
                cx - w / 2 < -1e-3
                or cx + w / 2 > 1 + 1e-3
                or cy - h / 2 < -1e-3
                or cy + h / 2 > 1 + 1e-3
            ):
                issues.append(
                    Issue("WARN", "box_exceeds_image", str(label_path), idx, "박스가 이미지 경계를 벗어납니다")
                )
            objects.append(BoxObject(class_id, cx, cy, w, h, idx, n))

        elif n > 5 and (n - 1) % 2 == 0:
            coords: list[float] = []
            ok = True
            for t in tokens[1:]:
                try:
                    coords.append(float(t))
                except ValueError:
                    ok = False
                    break
            if not ok:
                issues.append(
                    Issue("ERROR", "coord_not_float", str(label_path), idx, f"세그먼트 좌표 변환 실패: '{line}'")
                )
                continue
            if any(not (0 - EPS <= c <= 1 + EPS) for c in coords):
                issues.append(
                    Issue("ERROR", "coord_out_of_range", str(label_path), idx, "세그먼트 좌표가 정규화 범위(0~1)를 벗어났습니다")
                )
            issues.append(
                Issue(
                    "WARN",
                    "polygon_format",
                    str(label_path),
                    idx,
                    f"바운딩박스(5개 필드)가 아닌 폴리곤/세그먼트 형식으로 보입니다 (필드 {n}개)",
                )
            )
            xs = coords[0::2]
            ys = coords[1::2]
            cx = (min(xs) + max(xs)) / 2
            cy = (min(ys) + max(ys)) / 2
            w = max(xs) - min(xs)
            h = max(ys) - min(ys)
            objects.append(BoxObject(class_id, cx, cy, w, h, idx, n))

        else:
            issues.append(
                Issue(
                    "ERROR",
                    "bad_field_count",
                    str(label_path),
                    idx,
                    f"필드 개수가 올바르지 않습니다({n}개). YOLO bbox는 5개(class cx cy w h)여야 합니다",
                )
            )
    return objects, issues


def iou_xywh(a: BoxObject, b: BoxObject) -> float:
    """정규화 center-xywh 두 박스의 IoU."""
    ax1, ay1 = a.cx - a.w / 2, a.cy - a.h / 2
    ax2, ay2 = a.cx + a.w / 2, a.cy + a.h / 2
    bx1, by1 = b.cx - b.w / 2, b.cy - b.h / 2
    bx2, by2 = b.cx + b.w / 2, b.cy + b.h / 2
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    iw, ih = max(0.0, ix2 - ix1), max(0.0, iy2 - iy1)
    inter = iw * ih
    area_a = max(0.0, a.w) * max(0.0, a.h)
    area_b = max(0.0, b.w) * max(0.0, b.h)
    union = area_a + area_b - inter
    return inter / union if union > 0 else 0.0


def file_md5(path: Path, chunk: int = 1 << 20) -> str:
    h = hashlib.md5()
    with path.open("rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()
