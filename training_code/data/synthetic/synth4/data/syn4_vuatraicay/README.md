# Dữ liệu syn4_vuatraicay

Vựa trái cây mua về bán theo kg. Hàng nhập và hao hụt ghi theo tháng ở file Excel dạng bảng ngang (mỗi tháng một cột); bán lẻ ghi từng dòng trong file CSV, giá bán thay đổi theo ngày.

## File
- `nhap_hang.xlsx` (xlsx) — 3 sheet dạng bảng ngang
- `ban_hang.csv` (csv)

## Cột trong `nhap_hang.xlsx`
- **Mặt hàng**: tên mặt hàng, mỗi dòng một mặt hàng
- **T1/2026 … T6/2026**: mỗi tháng một cột; giá trị của mặt hàng trong tháng đó
- **Cộng**: tổng 6 tháng của dòng (có ở sheet `Nhap kg` và `Hao hut kg`)

## Cột trong `ban_hang.csv`
- **Ngày**: ngày bán
- **Mặt hàng**: tên mặt hàng
- **Kg**: số kg khách mua trong lần bán
- **Giá/kg**: giá bán một kg của ngày đó (đồng)
- **Ghi chú**: ghi chú; có chữ "huỷ" là dòng đã huỷ

## Quy ước
- Dữ liệu có đến hết 30/06/2026.
- **Bảng ngang**: `nhap_hang.xlsx` có 3 sheet cùng dạng, mỗi dòng một mặt hàng và mỗi tháng một cột: `Nhap kg` (số kg nhập trong tháng), `Gia nhap dong-kg` (giá nhập bình quân một kg trong tháng, đồng) và `Hao hut kg` (số kg hao hụt, hư hỏng trong tháng). Cột Cộng ở bên phải là tổng 6 tháng, không phải một tháng.
- Kho bắt đầu bằng 0 vào ngày 01/01/2026. Giá nhập có thể ghi "28.000đ", "28k" hoặc số thường; giá bán `Giá/kg` ở file bán cũng vậy.
- Ngày ở `ban_hang.csv` có thể ghi dạng dd/mm/yyyy, "d thg m yyyy" hoặc số thứ tự ngày của Excel (số ngày tính từ 30/12/1899).
- Mỗi mặt hàng có giá bán riêng mỗi ngày, mọi dòng bán của mặt hàng trong cùng một ngày dùng cùng giá.
- Dòng bán có chữ huỷ (hoặc hủy) trong ghi chú là dòng đã huỷ.
