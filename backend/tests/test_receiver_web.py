from defusedxml.ElementTree import fromstring
from calibration import SPEAKER_INDEX_MAP
from denon.info import decode


def test_separate_indexes():
    assert [SPEAKER_INDEX_MAP[i] for i in ("1","2","30")] == ["C","FR","SW"]
    assert decode("distances",fromstring('<Data><List><Speaker index="1">261</Speaker><Speaker index="2">243</Speaker><Speaker index="3">507</Speaker></List></Data>')) == {"FR":"2.61 m","C":"2.43 m","SW":"5.07 m"}


def test_signal_not_inferred_from_monitor():
    data=decode("signal",fromstring('<Data><Video><HDMISignalInfo><HDR>---</HDR></HDMISignalInfo><HDMIMonitor1><HDR>HDR10</HDR></HDMIMonitor1></Video></Data>'))
    assert data["Monitor 1 capabilities"] == {"HDR":"HDR10"}
    assert data["HDMI input → output"] == {}
