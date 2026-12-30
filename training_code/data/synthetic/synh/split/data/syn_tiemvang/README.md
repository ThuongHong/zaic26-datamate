# Dữ liệu syn_tiemvang

Tiệm vàng. Giao dịch mua vào, bán ra, đổi mỗi tháng một sheet; bảng giá vàng theo ngày.

## File
- `giao_dich.xlsx` (xlsx)
- `gia_vang.csv` (csv)

## Cột trong `giao_dich.xlsx`
- **Mã GD**: mã giao dịch
- **Ngày**: ngày giao dịch
- **Loại giao dịch**: mua vào, bán ra hoặc đổi
- **Loại vàng**: tên loại vàng
- **Số chỉ**: số chỉ vàng
- **Giá/chỉ**: giá một chỉ theo ngày và loại (đồng)
- **Tiền công**: tiền công (đồng)
- **Thành tiền**: số chỉ × giá/chỉ + tiền công (đồng)
- **Ghi chú**: huỷ nếu giao dịch đã huỷ

## Cột trong `gia_vang.csv`
- **Ngày**: ngày áp dụng bảng giá
- **Giá mua vào/chỉ (SJC)**: giá mua vào một chỉ SJC (đồng)
- **Giá bán ra/chỉ (SJC)**: giá bán ra một chỉ SJC (đồng)

## Quy ước
- Dữ liệu có đến hết 30/06/2026.
- Giao dịch có ghi chú `huỷ` không tính.
- Ngày dạng dd/mm/yyyy.
