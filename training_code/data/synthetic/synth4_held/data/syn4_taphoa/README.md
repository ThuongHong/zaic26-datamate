# Dữ liệu syn4_taphoa

Tạp hoá bán hàng trăm mặt hàng (nước ngọt, bia, mì, sữa, gia vị, bánh kẹo, đồ dùng). Sổ bán hàng viết tay mỗi tháng một sheet; khách quen mua chịu thì ghi sổ, trả nợ ghi ở file riêng.

## File
- `so_ban_hang.xlsx` (xlsx) — mỗi sheet một tháng `Thang M-2026`
- `hang_hoa.csv` (csv)
- `quy_doi.csv` (csv)
- `tra_no.csv` (csv)

## Cột trong `so_ban_hang.xlsx`
- **Ngày**: ngày bán
- **Mã hàng**: mã hàng, nối với `hang_hoa.csv`
- **ĐV**: đơn vị của số lượng: đơn vị cơ bản của hàng, lốc hoặc thùng (xem `quy_doi.csv`)
- **SL**: số lượng theo ĐV
- **Đơn giá**: giá một ĐV (đồng)
- **Thành tiền**: SL nhân Đơn giá (đồng), số thường
- **Ghi sổ**: tên khách mua chịu; để trống là khách trả tiền ngay
- **Ghi chú**: ghi chú; có chữ "huỷ" là dòng đã huỷ

## Cột trong `hang_hoa.csv`
- **Mã hàng**: mã hàng
- **Tên hàng**: tên hàng
- **Nhóm**: nhóm hàng
- **ĐV cơ bản**: đơn vị nhỏ nhất tiệm đếm
- **Giá bán lẻ**: giá bán một đơn vị cơ bản (đồng)

## Cột trong `quy_doi.csv`
- **Mã hàng**: mã hàng
- **ĐV**: đơn vị lớn (lốc hoặc thùng)
- **Hệ số**: một ĐV lớn bằng bao nhiêu đơn vị cơ bản

## Cột trong `tra_no.csv`
- **Ngày**: ngày khách trả nợ
- **Khách**: tên khách
- **Số tiền**: tiền khách trả (đồng)
- **Ghi chú**: ghi chú; có chữ "huỷ" là khoản ghi nhầm đã huỷ

## Quy ước
- Dữ liệu có đến hết 30/06/2026.
- **Định dạng sổ**: mỗi sheet `Thang M-2026` của `so_ban_hang.xlsx` bắt đầu bằng dòng tiêu đề "SỔ BÁN HÀNG THÁNG M/2026", rồi 1 hoặc 2 dòng trống, rồi mới đến dòng tiêu đề cột (dòng có chữ Ngày ở cột đầu); như vậy dòng tiêu đề cột ở dòng 3 hoặc dòng 4 tuỳ sheet.
- Cuối mỗi sheet có một dòng "Tổng cộng" (tổng tay Thành tiền của các dòng không huỷ trong sheet), một dòng trống và một dòng ghi chú. Dòng Tổng cộng và dòng ghi chú không phải dòng bán hàng.
- Ngày có thể ghi dạng dd/mm/yyyy, "d thg m yyyy" hoặc số thứ tự ngày của Excel (số ngày tính từ 30/12/1899).
- Đơn giá và Số tiền (trả nợ) có thể ghi "150.000đ", "150k" hoặc số thường. Tên khách đôi khi viết thường ("chị hai" và "Chị Hai" là một người).
- Dòng có chữ huỷ (hoặc hủy) trong ghi chú là dòng đã huỷ.
