import pytest

from datamate.exec.run import ExecError, execute
from datamate.norm.canon import canonical
from datamate.parse.extract import run_spec

README = """# D

Tiệm giặt.

## File
- `ban.csv` (csv)
- `nhando.csv` (csv)

## Cột trong `ban.csv`
- **Ma**: mã đơn
- **Ngay**: ngày bán
- **Hang**: tên hàng
- **SL**: số lượng
- **Tien**: thành tiền

## Cột trong `nhando.csv`
- **Ngày nhận**: ngày nhận đồ của khách
- **Người nhận**: nhân viên nhận đồ
- **Loại đồ**: loại đồ khách gửi giặt
- **Số kg**: cân nặng của mẻ đồ
- **Phí**: tiền công của phiếu

## Quy ước
- Dữ liệu có đến hết 31/05/2025.
"""
SALES = """Ma,Ngay,Hang,SL,Tien
D1,02/05/2025,Nước giặt,1,50000
D2,03/05/2025,Nước xả,2,80000
"""
LOG = """Ngày nhận,Người nhận,Loại đồ,Số kg,Phí
01/04/2025,Lan,Quần áo,3,45000
02/05/2025,Lan,Chăn bông,5,90000
10/05/2025,Hoa,Chăn mỏng,2,40000
11/05/2025,Lan,Quần áo,4,60000
20/06/2025,Lan,Chăn bông,6,99000
"""
AS_OF = "2025-05-31"


@pytest.fixture
def biz(tmp_path):
    (tmp_path / "README.md").write_text(README, encoding="utf-8")
    (tmp_path / "ban.csv").write_text(SALES, encoding="utf-8")
    (tmp_path / "nhando.csv").write_text(LOG, encoding="utf-8")
    return tmp_path


def raw(args, period=None, by=None, type="number", **kw):
    return {"type": type, "measure": "raw", "args": args, "period": period, **({"by": by} if by else {}), **kw}


def test_unclassified_table_is_open_and_in_the_profile(biz):
    c = canonical(biz)
    assert "nhando.csv" in c["open"] and "Loại đồ" in c["open"]["nhando.csv"]["open"]
    cols = c["profile"]["open_tables"]["nhando.csv"]["cols"]
    assert cols["Loại đồ"]["desc"] == "loại đồ khách gửi giặt" and "Chăn bông" in cols["Loại đồ"]["top"]
    assert cols["Số kg"]["d"] == "num"


def test_raw_count_sum_group_and_period(biz):
    c = canonical(biz)
    may = {"kind": "month", "month": "2025-05"}
    n = execute(raw({"table": "nhando.csv", "agg": "count", "date_column": "Ngày nhận",
                     "filters": [{"column": "Người nhận", "op": "eq", "value": "lan"}, {"column": "Loại đồ", "op": "contains", "value": "chăn"}]},
                    may), c, AS_OF)
    assert n == {"type": "number", "answer": 1}
    kg = execute(raw({"table": "nhando.csv", "agg": "sum", "column": "Số kg"}), c, AS_OF)  # no period: every row up to as_of
    assert kg["answer"] == 14
    top = execute(raw({"table": "nhando.csv", "agg": "sum", "column": "Phí", "group_by": "Người nhận"}, by="raw", type="string",
                      pick={"k": 1}), c, AS_OF)
    assert top == {"type": "string", "answer": "Lan"}
    keys = execute(raw({"table": "nhando.csv", "agg": "nunique", "column": ["Người nhận", "Loại đồ"]}), c, AS_OF)  # distinct pairs
    assert keys["answer"] == 3  # (Lan, Quần áo) twice, (Lan, Chăn bông), (Hoa, Chăn mỏng); the June row is after as_of


def test_raw_errors_name_what_exists(biz):
    c = canonical(biz)
    with pytest.raises(ExecError, match="no column"):
        execute(raw({"table": "nhando.csv", "agg": "sum", "column": "Giá"}), c, AS_OF)
    with pytest.raises(ExecError, match="needs args.date_column"):
        execute(raw({"table": "nhando.csv", "agg": "count"}, {"kind": "month", "month": "2025-05"}), c, AS_OF)


def test_unanswerable_does_not_stand_when_an_open_column_records_it(biz):
    c = canonical(biz)
    spec = {"type": "unanswerable", "reason": "không ghi"}
    st, ans, err = run_spec(spec, c, AS_OF, question="Tháng 5 tiệm nhận bao nhiêu phiếu giặt chăn bông?")
    assert st == "unsupported" and "Loại đồ" in err
    st, ans, _ = run_spec(dict(spec), c, AS_OF, question="Khách nào đánh giá tiệm tốt nhất?")
    assert st == "ok" and ans["type"] == "unanswerable"


def test_closed_baseline_and_hidden_roles(biz, monkeypatch):
    monkeypatch.setenv("DATAMATE_OPEN_SCHEMA", "0")
    assert canonical(biz)["open"] == {} and "open_tables" not in canonical(biz)["profile"]
    monkeypatch.setenv("DATAMATE_OPEN_SCHEMA", "1")
    c = canonical(biz, hide_roles=["item_name", "qty"])  # the sales table loses its kind: it becomes open too
    assert "ban.csv" in c["open"]


def test_raw_answer_stands_only_when_the_raw_samples_agree(biz):
    from datamate.parse.question_contract import extract_contract
    from datamate.parse.semantic_guard import validated_vote
    c = canonical(biz)
    q = "Tháng 5 tiệm nhận bao nhiêu lượt đồ?"
    may = {"kind": "month", "month": "2025-05"}
    rows_ = raw({"table": "nhando.csv", "agg": "count", "date_column": "Ngày nhận"}, may)

    def vote(*specs):
        cands = [{"sample": i + 1, "spec": s, "status": "ok", "answer": None} for i, s in enumerate(specs)]
        return validated_vote(cands, extract_contract(q, AS_OF, c), c, q, AS_OF)

    split, smeta = vote(rows_, rows_, raw({"table": "nhando.csv", "agg": "nunique", "column": "Người nhận",
                                          "date_column": "Ngày nhận"}, may))  # 3 rows vs 2 receivers
    assert split is None and smeta["decision"] == "raw_split"
    agree, ameta = vote(rows_, rows_)
    assert agree == {"type": "number", "answer": 3} and ameta["decision"] == "valid_majority"


PAY = """Phiếu,Mã đơn,Ngày thu,Số tiền
P1,D1,02/05/2025,50000
P2,D2,20/05/2025,80000
P3,D9,21/05/2025,10000
"""
TERMS = """Mã đơn,Hình thức
D1,Tiền mặt
D2,Ghi nợ
"""


@pytest.fixture
def linked(biz):
    (biz / "thu.csv").write_text(PAY, encoding="utf-8")
    (biz / "hinhthuc.csv").write_text(TERMS, encoding="utf-8")
    return biz


def test_raw_join_keeps_rows_defined_through_another_book(linked):
    c = canonical(linked)
    may = {"kind": "month", "month": "2025-05"}
    credit = {"table": "hinhthuc.csv", "on": ["Mã đơn", "Mã đơn"], "filters": [{"column": "Hình thức", "op": "eq", "value": "ghi nợ"}]}
    paid = raw({"table": "thu.csv", "agg": "sum", "column": "Số tiền", "date_column": "Ngày thu", "join": credit}, may)
    assert execute(paid, c, AS_OF)["answer"] == 80000  # only the payment of the credit sale
    unknown = raw({"table": "thu.csv", "agg": "count", "join": {"table": "hinhthuc.csv", "on": [["Mã đơn", "Mã đơn"]], "how": "anti"}})
    assert execute(unknown, c, AS_OF)["answer"] == 1  # P3: an order the terms book does not have


def test_raw_join_needs_its_key_pairs(linked):
    from datamate.exec.spec import SpecError, validate
    with pytest.raises(SpecError):
        validate(raw({"table": "thu.csv", "agg": "count", "join": {"table": "hinhthuc.csv", "on": "Mã đơn"}}))
    with pytest.raises(ExecError):
        execute(raw({"table": "thu.csv", "agg": "count", "join": {"table": "hinhthuc.csv", "on": ["Mã đơn", "Mã đơn"],
                                                                  "filters": [{"column": "Hình thức", "op": "eq", "value": "trả góp"}]}}),
                canonical(linked), AS_OF)


MEMBERS = """Mã thẻ,Khách,Gói,Ngày bắt đầu,Ngày hết hạn
T1,An,Tháng,01/05/2025,31/05/2025
T2,Bình,Năm,15/01/2025,14/01/2026
T3,Chi,Tháng,01/04/2025,30/04/2025
T4,An,Tháng,01/06/2025,30/06/2025
T5,Dung,Buổi,20/05/2025,
"""


@pytest.fixture
def members(biz):
    (biz / "the.csv").write_text(MEMBERS, encoding="utf-8")
    return biz


def test_raw_active_on_a_day_and_deadlines_ahead(members):
    c = canonical(members)
    on = raw({"table": "the.csv", "agg": "active", "start_column": "Ngày bắt đầu", "end_column": "Ngày hết hạn"})
    assert execute(on, c, AS_OF)["answer"] == 3  # 31/05: T1 (ends that day), T2, T5 (no end); T3 ended, T4 not started
    apr = raw({"table": "the.csv", "agg": "active", "start_column": "Ngày bắt đầu", "end_column": "Ngày hết hạn"},
              {"kind": "month", "month": "2025-04"})
    assert execute(apr, c, AS_OF)["answer"] == 2  # 30/04: T2, T3
    who = raw({"table": "the.csv", "agg": "active", "column": "Khách", "start_column": "Ngày bắt đầu", "end_column": "Ngày hết hạn"})
    assert execute(who, c, AS_OF)["answer"] == 3
    soon = raw({"table": "the.csv", "agg": "count", "date_column": "Ngày hết hạn", "deadline": True},
               {"kind": "range", "from": "2025-06-01", "to": "2025-06-30"})
    assert execute(soon, c, AS_OF)["answer"] == 1  # T4 expires in June, after as_of; without deadline it would not count
    assert execute({**soon, "args": {**soon["args"], "deadline": False}}, c, AS_OF)["answer"] == 0
