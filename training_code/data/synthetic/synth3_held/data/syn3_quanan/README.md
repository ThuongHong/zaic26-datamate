# Dữ liệu syn3_quanan

Quán ăn có bàn. Mỗi dòng là một hoá đơn của một bàn (một lượt khách ngồi); mỗi tháng một sheet. Quán nghỉ thứ Hai hàng tuần và nghỉ tuần Tết.

## File
- `hoa_don.xlsx` (xlsx) — mỗi tháng một sheet `Thang M-2026`, cùng tiêu đề cột
- `ban.csv` (csv)
- `nhan_vien.csv` (csv)

## Cột trong `hoa_don.xlsx`
- **Mã HĐ**: mã hoá đơn
- **Ngày**: ngày ăn
- **Giờ vào**: giờ khách vào bàn
- **Giờ ra**: giờ khách rời bàn
- **Bàn**: mã bàn, nối với `ban.csv`
- **Số khách**: số người ăn trên bàn
- **Tiền món**: tiền các món gọi (đồng)
- **Giảm giá**: tiền giảm giá (đồng), để trống nếu không giảm
- **Thu ngân**: tên gọi của nhân viên thu ngân (xem `nhan_vien.csv`)
- **Ghi chú**: ghi chú; có chữ "huỷ" là hoá đơn đã huỷ

## Cột trong `ban.csv`
- **Bàn**: mã bàn
- **Khu**: khu vực của bàn
- **Số ghế**: số ghế

## Cột trong `nhan_vien.csv`
- **Mã NV**: mã nhân viên
- **Họ tên**: họ tên đầy đủ
- **Chức vụ**: chức vụ

## Quy ước
- Dữ liệu có đến hết 30/06/2026.
- Ngày có thể ghi dạng dd/mm/yyyy, "d thg m yyyy" hoặc số thứ tự ngày của Excel (số ngày tính từ 30/12/1899).
- Giờ ghi dạng 17:30, 17h30 hoặc 17h (17h là 17:00). Mỗi bàn tối đa một lượt khách ở bữa trưa và một lượt ở bữa tối mỗi ngày.
- Tiền ghi "250.000đ", "250k" hoặc số thường.
- Cột Thu ngân ghi tên gọi (tên cuối của nhân viên, có thể kèm a./c./anh/chị); `nhan_vien.csv` có họ tên đầy đủ.
- Hoá đơn có chữ huỷ (hoặc hủy) trong ghi chú là hoá đơn đã huỷ.
