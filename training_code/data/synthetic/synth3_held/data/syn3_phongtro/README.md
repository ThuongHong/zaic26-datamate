# Dữ liệu syn3_phongtro

Nhà trọ 14 phòng. Mỗi tháng ghi chỉ số điện nước một lần (mỗi tháng một sheet); hợp đồng thuê và bảng giá điện nước ở file riêng.

## File
- `chi_so_dien_nuoc.xlsx` (xlsx) — mỗi tháng một sheet `Thang M-2026`, cùng tiêu đề cột
- `hop_dong.csv` (csv)
- `phong.csv` (csv)
- `don_gia.csv` (csv)

## Cột trong `chi_so_dien_nuoc.xlsx`
- **Phòng**: mã phòng, nối với `phong.csv`
- **Ngày ghi**: ngày ghi chỉ số trong tháng
- **Điện cũ**: chỉ số điện tháng trước (số)
- **Điện mới**: chỉ số điện tháng này (số)
- **Nước cũ**: chỉ số nước tháng trước (khối)
- **Nước mới**: chỉ số nước tháng này (khối)
- **Đã đóng**: tiền khách đã đóng cho tháng đó, để trống nếu chưa đóng
- **Ghi chú**: ghi chú tự do

## Cột trong `hop_dong.csv`
- **Mã HĐ**: mã hợp đồng
- **Phòng**: mã phòng
- **Khách thuê**: tên khách thuê
- **Ngày vào**: ngày khách vào ở
- **Ngày trả**: ngày khách trả phòng, để trống nếu còn ở
- **Cọc**: tiền cọc (đồng)
- **Ghi chú**: ghi chú; có chữ "huỷ" là hợp đồng đã huỷ

## Cột trong `phong.csv`
- **Phòng**: mã phòng
- **Tầng**: tầng
- **Diện tích (m2)**: diện tích
- **Giá thuê/tháng**: tiền phòng một tháng (đồng)

## Cột trong `don_gia.csv`
- **Hạng mục**: Điện hoặc Nước
- **Đơn giá**: đồng cho mỗi số điện hoặc mỗi khối nước
- **Áp dụng từ**: ngày bắt đầu áp dụng đơn giá này

## Quy ước
- Dữ liệu có đến hết 30/06/2026.
- Ngày trong `chi_so_dien_nuoc.xlsx` và `hop_dong.csv` có thể ghi dạng dd/mm/yyyy, "d thg m yyyy" hoặc số thứ tự ngày của Excel (số ngày tính từ 30/12/1899).
- Tiền ở cột Đã đóng và Cọc có thể ghi "1.500.000đ", "1500k" hoặc số thường.
- Chỉ số điện nước của phòng liên tục qua các tháng (chỉ số cũ của tháng này là chỉ số mới của tháng trước); tháng không có người thuê thì phòng không có dòng trong sheet tháng đó.
- Hợp đồng có chữ huỷ (hoặc hủy) trong ghi chú là hợp đồng đã huỷ.
