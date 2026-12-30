# Dữ liệu syn_spa

Một bộ dữ liệu spa gồm phiếu dịch vụ và danh sách thợ. Mỗi dòng trong `phieu_dich_vu.csv` là một phiếu (một khách, một dịch vụ, một thợ). Ngày dạng dd/mm/yyyy.

## File
- `phieu_dich_vu.csv` (csv)
- `nhan_vien.csv` (csv)

## Cột trong `phieu_dich_vu.csv`
- **Mã phiếu**: mã phiếu
- **Ngày**: ngày làm dịch vụ
- **Khách**: tên khách
- **Dịch vụ**: tên dịch vụ
- **Thợ**: thợ làm dịch vụ
- **Tiền**: tiền phiếu sau giảm giá
- **Ghi chú**: ghi chú; phiếu có chữ "huỷ" là phiếu đã huỷ

## Cột trong `nhan_vien.csv`
- **Thợ**: tên thợ
- **Hoa hồng (%)**: tỉ lệ hoa hồng của thợ

## Quy ước
- Dữ liệu có đến hết 30/06/2026.
- Tiền ghi bằng đồng, không có dấu phân cách.
