"""UI 경로(analyze_sheet_bbox) ↔ 전체분석(analyze_dxf_json) 검출 일치 회귀 테스트.

목적: 사용자가 시트 구역을 다시 분석하는 UI 경로(analyze_sheet_bbox)가, 전체분석
(analyze_dxf_json)이 같은 시트에서 찾아낸 부재와 동일한 개수를 검출하는지 검증한다.
두 경로는 컬럼/보 검출 로직이 병렬로 구현돼 있어 한쪽만 고치면 조용히 어긋나는
"두더지 잡기"가 발생했다(예: 전체분석은 파일명 부분문자열로 title-block 경계 배제를
우회하는데 UI 경로엔 그 우회가 없어 가장자리 기둥을 떨궈내던 문제). 이 테스트는 그
드리프트를 자동으로 잡는 가드레일이다.

비교 방식:
  - analyze_dxf_json 으로 전체 검출 후, 시트별 columns/beams 개수를 센다.
  - 각 시트의 bbox·scale 을 그대로 analyze_sheet_bbox 에 넘겨 부분 재분석한다.
  - 두 경로의 시트별 컬럼/보 개수가 정확히 일치해야 한다.

도면 파일은 기밀이라 레포에 없다. tests/sample_paths.json(gitignore)에서 경로를 읽고,
경로가 없거나 파일이 없으면 해당 도면은 skip 한다.

실행:  python -m pytest tests/test_ui_parity.py -v
"""

import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from takeoff_analysis import analyze_dxf_json, analyze_sheet_bbox  # noqa: E402

TESTS_DIR = Path(__file__).resolve().parent
_paths_file = TESTS_DIR / "sample_paths.json"
SAMPLE_PATHS = (
    json.loads(_paths_file.read_text(encoding="utf-8")) if _paths_file.exists() else {}
)

_CASES = sorted(k for k in SAMPLE_PATHS if not k.startswith("_"))


def _counts_by_sheet(items):
    by: dict = {}
    for it in items:
        sid = it.get("sheet_id", "?")
        by[sid] = by.get(sid, 0) + 1
    return by


@pytest.mark.parametrize("name", _CASES)
def test_ui_path_matches_full_analysis(name):
    path = SAMPLE_PATHS.get(name)
    if not path or not Path(path).exists():
        pytest.skip(f"도면 파일 없음: {path}")

    full = analyze_dxf_json(str(path))
    assert "error" not in full, f"{name} 전체분석 오류: {full.get('error')}"

    full_cols = _counts_by_sheet(full.get("columns", []))
    full_beams = _counts_by_sheet(full.get("beams", []))

    mismatches = []
    for s in full.get("sheets", []):
        sid = s["id"]
        ui = analyze_sheet_bbox(str(path), s["bbox"], s.get("scale", 150), sid)
        assert "error" not in ui, f"{name}/{sid} UI 분석 오류: {ui.get('error')}"

        fc = full_cols.get(sid, 0)
        fb = full_beams.get(sid, 0)
        uc = len(ui.get("columns", []))
        ub = len(ui.get("beams", []))
        if uc != fc or ub != fb:
            mismatches.append(
                f"[{sid}] col full={fc} ui={uc} | beam full={fb} ui={ub}"
            )

    assert not mismatches, (
        f"{name}: UI 경로가 전체분석과 어긋남 (두 경로 드리프트):\n  "
        + "\n  ".join(mismatches)
    )
