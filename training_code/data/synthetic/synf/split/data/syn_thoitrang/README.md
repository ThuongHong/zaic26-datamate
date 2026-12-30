# Dữ liệu syn_thoitrang

Shop thời trang. Mỗi dòng là một dòng hàng trên hoá đơn (bán hoặc đổi trả); mỗi tháng một sheet.

## File
- `hoa_don.xlsx` (xlsx)
- `san_pham.csv` (csv)

## Cột trong `hoa_don.xlsx`
- **Mã HĐ**: mã hoá đơn
- **Ngày**: ngày bán hoặc ngày đổi trả
- **Loại**: bán hoặc đổi trả
- **Mã hàng**: mã sản phẩm
- **Màu**: màu sắc
- **Size**: cỡ
- **Số lượng**: số cái
- **Đơn giá**: giá bán một cái (đồng)
- **Thành tiền**: số lượng × đơn giá (đồng)
- **Ghi chú**: huỷ nếu dòng đã huỷ

## Cột trong `san_pham.csv`
- **Mã hàng**: mã sản phẩm
- **Tên hàng**: tên sản phẩm
- **Giá vốn**: giá vốn một cái (đồng)
- **Giá bán**: giá bán niêm yết (đồng)

## Quy ước
- Dữ liệu có đến hết 30/06/2026.
- Dòng có ghi chú `huỷ` không tính.
- Ngày dạng dd/mm/yyyy.
