

def test_impossible_share():
    from datamate.parse.semantic_guard import impossible_share
    share = "trong số khách đã mua hàng tháng 8/2025, bao nhiêu % mua từ 4 đơn trở lên"
    assert impossible_share({"type": "percent", "answer": 159}, share)
    assert not impossible_share({"type": "percent", "answer": 53.9}, share)
    assert not impossible_share({"type": "percent", "answer": 391.3}, "7 ngày kể từ ngày tăng giá so với 7 ngày trước thì số gói bán ra tăng bao nhiêu %")
