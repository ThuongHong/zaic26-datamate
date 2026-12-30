# Dữ liệu syn_gym

Một file phẳng, mỗi dòng là một phiếu đăng ký gói tập. Phòng tập mở từ 01/01/2026, nên mọi hội viên đều có phiếu trong file. Ngày dạng dd/mm/yyyy.

## File
- `hoi_vien.csv` (csv)

## Cột trong `hoi_vien.csv`
- **Mã HV**: mã hội viên, mỗi phiếu một mã
- **Hội viên**: tên hội viên
- **Gói**: tên gói tập
- **Ngày bắt đầu**: ngày bắt đầu hiệu lực của gói
- **Ngày hết hạn**: ngày hết hiệu lực của gói (còn hiệu lực đến hết ngày này)
- **Phí**: phí gói
- **Ghi chú**: ghi chú; phiếu có chữ "huỷ" là phiếu đã huỷ

## Quy ước
- Dữ liệu có đến hết 30/06/2026.
- Phí ghi bằng đồng, không có dấu phân cách.
