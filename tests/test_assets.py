"""Every logo and icon size the app asks for is shipped, with the size its name says."""
import struct

import pytest

from squid import theme


@pytest.mark.parametrize("name, width", [(f"logo_{w}.png", w) for w in theme.LOGO_WIDTHS]
                         + [(f"icon_{n}.png", n) for n in theme.ICON_SIZES])
def test_image_is_shipped(name, width):
    head = (theme.ASSETS / name).read_bytes()[:24]
    assert head.startswith(b"\x89PNG")
    assert struct.unpack(">I", head[16:20])[0] == width
