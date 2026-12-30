# Dữ liệu syn_hocthem

Trung tâm học thêm. Một file danh sách học viên và một file lịch buổi học (mỗi tháng một sheet).

## File
- `hoc_vien.csv` (csv)
- `buoi_hoc.xlsx` (xlsx)

## Cột trong `hoc_vien.csv`
- **Mã HV**: mã học viên
- **Họ tên**: tên học viên
- **Lớp**: tên lớp đăng ký
- **Ngày đăng ký**: ngày đăng ký khoá học
- **Số buổi mua**: số buổi đã mua trong khoá
- **Số buổi đã học**: số buổi học viên đã đi học
- **Học phí**: học phí của khoá (đồng)
- **Đã đóng**: số tiền học viên đã đóng (đồng)
- **Ghi chú**: huỷ nếu đăng ký đã huỷ

## Cột trong `buoi_hoc.xlsx`
- **Ngày**: ngày học
- **Lớp**: tên lớp
- **Giáo viên**: giáo viên dạy buổi đó
- **Ghi chú**: huỷ nếu buổi học bị nghỉ

## Quy ước
- Dữ liệu có đến hết 30/06/2026.
- Đăng ký có ghi chú `huỷ` không tính vào học viên, học phí hay số buổi.
- Ngày dạng dd/mm/yyyy.
