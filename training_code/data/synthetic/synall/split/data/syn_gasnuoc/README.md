# Dữ liệu syn_gasnuoc

Giao gas và nước bình. Mỗi dòng là một đơn giao; đơn mỗi tháng một sheet.

## File
- `don_giao.xlsx` (xlsx)
- `loai_binh.csv` (csv)

## Cột trong `don_giao.xlsx`
- **Mã đơn**: mã đơn giao
- **Ngày giao**: ngày giao
- **Khách**: tên khách
- **Loại bình**: tên loại bình
- **Số bình giao**: số bình giao ra
- **Số vỏ thu về**: số vỏ lấy về
- **Đơn giá**: giá một bình (đồng)
- **Thành tiền**: tiền bình giao (đồng)
- **Ghi chú**: huỷ nếu đơn đã huỷ

## Cột trong `loai_binh.csv`
- **Loại bình**: tên loại bình
- **Đơn giá**: giá một bình (đồng)
- **Cọc vỏ**: tiền cọc một vỏ (đồng)

## Quy ước
- Dữ liệu có đến hết 30/06/2026.
- Đơn có ghi chú `huỷ` không tính doanh thu, số bình hay số vỏ.
- Ngày dạng dd/mm/yyyy.
