import pytest
from PIL import Image

import screen_tracker as st


def card(role=None):
    """A blank 1080p Loadout card, optionally with a role icon where the game draws it."""
    img = Image.new("RGB", (1920, 1080), (170, 135, 45))
    if role:
        icon = Image.open(f"{st.BASE}/assets/roles/{role}.png")
        img.paste(icon.resize((round(icon.width * .65), round(icon.height * .65))), (148, 182))
    return img


@pytest.mark.parametrize("role", st.ROLES)
def test_each_role_icon_is_recognised(role):
    assert st.find_role(card(role), st.DEFAULT_REGIONS["ld_icon"])[0] == role


def test_no_icon_means_no_role():
    assert st.find_role(card(), st.DEFAULT_REGIONS["ld_icon"]) == (None, None)
