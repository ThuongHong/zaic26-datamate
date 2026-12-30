# Dữ liệu syn_homestay

Một file Excel, mỗi tháng một sheet. Sheet tháng M ghi các đặt phòng có ngày nhận phòng trong tháng M. Ngày dạng dd/mm/yyyy.

## File
- `DatPhong.xlsx` (xlsx)

## Cột trong `DatPhong.xlsx`
- **Mã đặt**: mã đặt phòng
- **Khách**: tên khách
- **Phòng**: mã phòng
- **Ngày nhận**: ngày nhận phòng (check-in)
- **Ngày trả**: ngày trả phòng (check-out, ngày này không tính là một đêm ở)
- **Giá/đêm**: giá một đêm của phòng
- **Cọc**: tiền cọc đã nhận
- **Ghi chú**: ghi chú; đặt có chữ "huỷ" là đặt đã huỷ

## Quy ước
- Dữ liệu có đến hết 30/06/2026.
- Tên sheet dạng TM-YYYY, ví dụ T05-2026.
