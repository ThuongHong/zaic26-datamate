import pytest

from datamate.parse.vn_text import fold, restore


@pytest.mark.parametrize("typed, folded", [
    ("soos", "so"), ("ddown", "don"), ("nawm", "nam"), ("quys", "quy"), ("nhieeuf", "nhieu"), ("hangf", "hang"),
    ("duowcj", "duoc"),                                    # Telex, keys inside the word
    ("donw", "don"), ("donwd", "don"), ("duocwj", "duoc"), ("nhieuef", "nhieu"), ("hangz", "hang"),  # Telex typed after
    ("don79", "don"), ("d9o7n", "don"), ("so61", "so"), ("tha1ng", "thang"), ("nhie6u2", "nhieu"),  # VNI
])
def test_typing_keys_are_undone(typed, folded):
    assert fold(typed) == folded


@pytest.mark.parametrize("word", ["order", "voucher", "laser", "zalo", "shopee", "coffee", "th3", "t5", "m3", "t11", "500mg",
                                  "4m3", "40tr", "nv001", "pcb40", "rv", "hnay", "hqua", "bnhiu", "dthu", "trc", "sp", "tr", "hh",
                                  "nguyen", "truong", "khuya", "xoong", "quyen", "gioi", "nghieng"])
def test_words_codes_and_syllables_stay(word):
    assert fold(word) == word


def test_fold_keeps_question_text():
    assert fold("Tháng 8/2025 tiệm có mấy bữa bán được từ 10 củ trở lên?") == "thang 8/2025 tiem co may bua ban duoc tu 10 cu tro len?"


@pytest.mark.parametrize("typed, folded", [("tooi", "toi"), ("hoom", "hom"), ("leen", "len"), ("khoong", "khong"), ("treen", "tren")])
def test_doubled_vowel_is_the_circumflex_key(typed, folded):
    assert fold(typed) == folded


@pytest.mark.parametrize("typed, accented", [
    ("thangs", "tháng"), ("dduwowcj", "được"), ("cuwar", "cửa"), ("ddown", "đơn"), ("nawm", "năm"), ("toongr", "tổng"),
    ("vaayj", "vậy"), ("ddieenj", "điện"), ("nguwowif", "người"), ("Thangs", "Tháng"),           # Telex
    ("thang1", "tháng"), ("cua73", "cửa"), ("don97", "đơn"), ("duoc9775", "được"), ("nhat61", "nhất"),  # VNI
    ("thang", "thang"), ("order", "order"), ("hnay", "hnay"), ("th3", "th3"), ("60cm", "60cm"),     # not typing keys
])
def test_restore_writes_typed_keys_as_accents(typed, accented):
    assert restore(typed) == accented


def test_restore_keeps_words_of_the_data_and_accented_text():
    assert restore("bình Gas Max", keep=frozenset({"gas", "max"})) == "bình Gas Max"
    assert restore("Tháng này bán bao nhiêu") == "Tháng này bán bao nhiêu"
    assert restore("soos kg neeps cais hoa vangf thangs 11/2025") == "số kg nếp cái hoa vàng tháng 11/2025"
