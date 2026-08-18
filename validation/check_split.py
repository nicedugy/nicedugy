"""train/val/test split 누수(중복) 검증.

- 파일명(stem) 기준 split 간 중복
- 이미지 내용(md5) 기준 split 간 중복(데이터 누수) 및 동일 데이터셋 내 중복
"""
from __future__ import annotations

import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402
from common import Issue, Sample  # noqa: E402


def check_split(samples: list[Sample], hash_images: bool = True) -> list[Issue]:
    issues: list[Issue] = []

    splits = {s.split for s in samples}
    known = splits - {"unknown"}
    if len(known) < 2:
        # split 구조가 없으면 누수 검사 자체가 의미 없음
        return issues

    # 1) stem 기준 split 간 중복
    stem_to_splits: dict[str, set[str]] = defaultdict(set)
    for s in samples:
        stem_to_splits[s.image.stem].add(s.split)
    for stem, sp in stem_to_splits.items():
        real = sp - {"unknown"}
        if len(real) >= 2:
            issues.append(
                Issue(
                    "WARN",
                    "split_name_collision",
                    stem,
                    None,
                    f"동일 파일명이 여러 split에 존재합니다: {sorted(real)}",
                )
            )

    if not hash_images:
        return issues

    # 2) 내용(md5) 기준 중복
    hash_to_items: dict[str, list[Sample]] = defaultdict(list)
    for s in samples:
        try:
            digest = common.file_md5(s.image)
        except OSError as e:
            issues.append(
                Issue("ERROR", "image_read_error", str(s.image), None, f"이미지를 읽을 수 없습니다: {e}")
            )
            continue
        hash_to_items[digest].append(s)

    for digest, items in hash_to_items.items():
        if len(items) < 2:
            continue
        item_splits = {it.split for it in items} - {"unknown"}
        paths = ", ".join(str(it.image) for it in items)
        if len(item_splits) >= 2:
            issues.append(
                Issue(
                    "ERROR",
                    "split_leakage",
                    items[0].image.parent.as_posix(),
                    None,
                    f"동일 이미지가 여러 split에 중복 존재합니다(데이터 누수): {paths}",
                )
            )
        else:
            issues.append(
                Issue(
                    "WARN",
                    "duplicate_image",
                    items[0].image.parent.as_posix(),
                    None,
                    f"동일 이미지가 중복 존재합니다: {paths}",
                )
            )
    return issues


def _main() -> int:
    import argparse

    ap = argparse.ArgumentParser(description="split 누수 검증")
    ap.add_argument("--data", required=True, help="데이터셋 루트 폴더")
    ap.add_argument("--no-hash", action="store_true", help="이미지 내용 해시 검사 생략(빠름)")
    args = ap.parse_args()

    root = Path(args.data)
    samples = common.build_samples(root)
    issues = check_split(samples, hash_images=not args.no_hash)
    for i in issues:
        print(f"[{i.level}] {i.code}: {i.path} :: {i.message}")
    print(f"총 {len(issues)}건")
    return 1 if any(i.level == "ERROR" for i in issues) else 0


if __name__ == "__main__":
    raise SystemExit(_main())
