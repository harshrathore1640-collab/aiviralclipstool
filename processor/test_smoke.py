"""CPU-only no-network smoke checks for highlight ranking and subtitle timing."""
from pathlib import Path
from tempfile import TemporaryDirectory
from main import pick_clips, seconds_to_srt, write_srt

def test_srt():
    assert seconds_to_srt(61.25) == "00:01:01,250"
    with TemporaryDirectory() as d:
        p=Path(d)/"clip.srt"
        write_srt([
            {"start":20,"end":23,"text":"Hello!"},
            {"start":25,"end":30,"text":"What happened?"}
        ],p,20,30)
        value=p.read_text()
        assert "00:00:00,000 --> 00:00:03,000" in value
        assert "Hello!" in value

def test_ranking():
    segments=[
       {"start":i,"end":i+10,"text":"Wow! Crazy reveal! Look at this amazing secret!" if i==50 else "We are walking around the city."}
       for i in range(0,120,10)
    ]
    result=pick_clips(segments,120,30,3)
    assert result and len(result)<=3
    assert all(0<=x["start"]<=90 for x in result)
    assert all(x["duration"]==30 for x in result)
    assert all(0<=x["score"]<=99 for x in result)

if __name__=="__main__":
    test_srt()
    test_ranking()
    print("Smoke tests passed")
