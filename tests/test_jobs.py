import pandas as pd

from datamate.exec.jobs import Jobs

CELLS = pd.Series(["vá xe", "vá", "vá ruột", "thay ruột", "ruột", "ruột xe", "nhớt", "nhớt láp", "láp", "thay nhớt Castrol", "nhớt Castrol"])


def test_plain_tube_is_a_new_tube_not_a_patch():
    jb = Jobs(CELLS)
    assert [c for c in CELLS if jb.has(c, jb.key("ruột"))] == ["thay ruột", "ruột", "ruột xe"]

