import json

import pytest

from script2video import config
from script2video.engine import _frames_total, _segments_for
from script2video.script_schema import parse_script


def test_parse_script_from_fenced_chat_text():
    text = 'Here is the script:\n```json\n{"title": "T", "shots": [{"id": 2, "duration_sec": 3, "prompt": "a long enough prompt"}, {"id": 1, "duration_sec": 4, "prompt": "another long prompt"}]}\n```\nShall I render?'
    s = parse_script(text)
    assert [sh.id for sh in s.shots] == [1, 2]
    assert s.total_seconds == 7
    assert s.slug == "t"


def test_parse_script_dict_and_defaults():
    s = parse_script({"title": "Kyoto Morning!", "shots": [{"id": 1, "prompt": "mist over a street"}]})
    assert s.shots[0].duration_sec == 5.0
    assert s.slug == "kyoto-morning"
    assert "photorealistic" in s.full_prompt(s.shots[0])


def test_parse_script_rejects_bad_input():
    with pytest.raises(ValueError):
        parse_script("no json here")
    with pytest.raises(Exception):
        parse_script(json.dumps({"title": "x", "shots": []}))
    with pytest.raises(Exception):
        parse_script({"title": "x", "shots": [{"id": 1, "duration_sec": config.MAX_SHOT_SECONDS + 1, "prompt": "long enough prompt"}]})


@pytest.mark.parametrize("preset", list(config.PRESETS))
def test_segments_are_4k_plus_1_and_cover_duration(preset):
    p = config.PRESETS[preset]
    for seconds in (0.5, 1.0, 3.0, 5.0, 7.3, 12.0):
        segs = _segments_for(seconds, p)
        assert all(n % 4 == 1 and 5 <= n <= p.max_frames for n in segs)
        wanted = max(5, (int(round(seconds * config.FPS)) // 4) * 4 + 1)
        assert _frames_total(segs) == wanted


def test_short_shot_is_single_segment():
    p = config.PRESETS["standard"]
    assert _segments_for(3.0, p) == [73]
    assert _segments_for(0.1, p) == [5]


def test_resume_skips_existing_shots(tmp_path, monkeypatch):
    from script2video.engine import VideoEngine

    script = parse_script({"title": "r", "shots": [{"id": 1, "duration_sec": 1, "prompt": "first shot prompt"}, {"id": 2, "duration_sec": 1, "prompt": "second shot prompt"}]})
    (tmp_path / "shot_01.mp4").write_bytes(b"x")
    rendered = []
    eng = VideoEngine()
    monkeypatch.setattr(eng, "load", lambda progress=None: None)
    monkeypatch.setattr(eng, "_render_segment", lambda script, shot, preset, n, cond, cb: rendered.append(shot.id) or __import__("numpy").zeros((n, 32, 32, 3), dtype="uint8"))
    monkeypatch.setattr("script2video.engine.write_video", lambda frames, path, fps=24: path.write_bytes(b"y"))
    monkeypatch.setattr("script2video.engine.concat_videos", lambda parts, out: out.write_bytes(b"z"))
    result = eng.render_script(script, config.PRESETS["preview"], tmp_path, resume=True)
    assert rendered == [2]
    assert (tmp_path / "shot_01.mp4").read_bytes() == b"x"
    assert len(result["shots"]) == 2
