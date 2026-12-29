"""Phase 277 review IN-01: the cached host-name check does not accept a trailing newline.

``$`` matches before a final newline, so ``"h\\n"`` passed as a plausible host name and a
hand-edited cache file could break the broker notice across lines.
"""
import pytest

from quirk.engine.cache import hosts_to_serial, serial_to_hosts

BAD = ["h\n", "h\r\n", "a.test\n", "a\nb", "h\r", "\n", "", "h " , "x" * 256]


@pytest.mark.parametrize("name", BAD)
def test_a_name_with_a_line_break_or_other_junk_is_never_read_back(name):
    assert serial_to_hosts([name]) == []
    assert hosts_to_serial([name]) == []


@pytest.mark.parametrize("name", ["a.test", "10.0.0.1", "[::1]", "fe80::1%eth0", "x" * 255])
def test_plausible_names_still_round_trip(name):
    assert serial_to_hosts(hosts_to_serial([name])) == [name]
