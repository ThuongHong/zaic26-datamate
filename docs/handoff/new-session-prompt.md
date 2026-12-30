Bối cảnh: Zalo AI Challenge 2026 "DataMate", team FITHCMUS-39. Repo `/home/khoaoe/HCMUS/ZAIC/zaic26-datamate`, nhánh `khoa`. Mục tiêu: top 1 ở lượt chấm lại private của ban tổ chức.

Đọc trước khi làm gì khác:
1. `CLAUDE.md` (project) và `docs/STATE.md`, nhất là §Decisions ngày 2026-10-29 (kế hoạch hiện hành).
2. `HANDOFF.md`: trạng thái việc đang làm.
3. `docs/handoff/2026-10-29-restart-research-process.md` §2–§6: ràng buộc, kết quả pilot, bản đồ code.

Kế hoạch (STATE §Decisions 2026-10-29):
- Tới Gate 1 (11-01), chạy song song trên CPU: phase 1 `docs/research/task_understanding.md`; phase 2 (oracle ceiling của C, độ phủ chuẩn hoá schema, từ vựng giá trị, giải phẫu câu unanswerable, khái niệm chỉ có ở public qua rulebook/README); phase 3 (4 chủ đề, mỗi chủ đề ≤ 5 paper đọc thật); protocol đánh giá + power calc; Docker skeleton với StubLLM; ADR ràng buộc. GPU duy nhất được chạy trước Gate 1: X1.
- 11-01 → 11-05: probe C (oracle trên CPU, rồi parser LLM) và B (GPU); Sub #1 chậm nhất 11-03.
- Gate 2 (11-05): ADR kiến trúc theo luật C đã chốt; go/no-go fine-tune.
- 11-05 → 11-12: cải tiến theo đợt pre-register. Freeze 11-12. 11-12 → 11-16: đóng gói, đo độ lệch T4, Drive.

Luật làm việc:
- Mỗi GPU run cần pre-reg trích bằng chứng phase 2/3 + power calc. Kaggle: `scripts/kaggle_run.sh` tự xoay tài khoản (1, 2 đã có quyền đọc `datamate-data`; tài khoản mới phải được share trước).
- Public: tối đa ~15 lượt, chỉ ở mức hệ thống, không tune prompt/threshold trên public. Điểm public lệch xa DEV/HOLDOUT → điều tra và mở rộng phạm vi nghiên cứu.
- Xếp hạng việc theo mức tăng PA private. Không làm thuật ngữ/CONTEXT.md.
- Giữ mọi invariant trong CLAUDE.md: mỗi con số trích file nguồn, ghi pilot hay final, commit local trên `khoa`, không push khi chưa hỏi.
