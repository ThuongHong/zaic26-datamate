# Dữ liệu syn4_trasua

Quán trà sữa bán tại quán và qua hai app giao đồ ăn (GrabFood, ShopeeFood). Mỗi dòng là một đơn một món; mỗi tháng một sheet. App thu phí sàn trên tiền đơn.

## File
- `don_hang.xlsx` (xlsx) — mỗi sheet một tháng `Thang M-2026`
- `menu.csv` (csv)
- `topping.csv` (csv)
- `kenh.csv` (csv)

## Cột trong `don_hang.xlsx`
- **Mã đơn**: mã đơn
- **Ngày**: ngày bán
- **Giờ**: giờ tạo đơn
- **Kênh**: Tại quán, GrabFood hoặc ShopeeFood (đôi khi ghi tắt Grab, Shopee)
- **Món**: tên món, nối với `menu.csv`
- **Size**: M hoặc L
- **Topping**: các topping thêm, cách nhau bằng dấu +; trống nếu không thêm
- **SL**: số ly
- **Thành tiền**: tiền khách trả cho cả dòng gồm topping (đồng), trước khi trừ phí sàn
- **Ghi chú**: ghi chú; có chữ "huỷ" là đơn huỷ, có chữ "hoàn" là đơn COD khách không nhận nên bị hoàn về

## Cột trong `menu.csv`
- **Món**: tên món
- **Nhóm**: nhóm món
- **Giá M**: giá size M (đồng)
- **Giá L**: giá size L (đồng)

## Cột trong `topping.csv`
- **Topping**: tên topping
- **Giá**: giá một phần topping (đồng)

## Cột trong `kenh.csv`
- **Kênh**: tên kênh bán
- **Phí sàn (%)**: phần trăm phí sàn app thu trên tiền đơn

## Quy ước
- Dữ liệu có đến hết 30/06/2026.
- Ngày có thể ghi dạng dd/mm/yyyy, "d thg m yyyy" hoặc số thứ tự ngày của Excel (số ngày tính từ 30/12/1899).
- Giờ ghi dạng 14:30, 14h30 hoặc 14h (14h là 14:00). Thành tiền có thể ghi "89.000đ", "89k" hoặc số thường.
- "Grab" và "GrabFood" là một kênh; "Shopee" và "ShopeeFood" là một kênh; "Tại quán" viết hoa hay thường là một kênh.
- Đơn có chữ hoàn trong ghi chú là đơn app giao không được, khách không nhận và hoàn về quán; đơn có chữ huỷ (hoặc hủy) là đơn đã huỷ.
