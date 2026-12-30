# Dữ liệu syn_giatui

Tiệm giặt ủi. Mỗi dòng là một phiếu nhận đồ; phiếu mỗi tháng một sheet theo ngày nhận.

## File
- `phieu_giat.xlsx` (xlsx)
- `bang_gia.csv` (csv)

## Cột trong `phieu_giat.xlsx`
- **Mã phiếu**: mã phiếu giặt
- **Ngày nhận**: ngày nhận đồ
- **Hẹn trả**: ngày hẹn trả
- **Ngày trả**: ngày khách lấy đồ, trống nếu chưa trả
- **Dịch vụ**: tên dịch vụ
- **Kg**: số kg
- **Đơn giá/kg**: đơn giá một kg (đồng)
- **Thành tiền**: tiền phiếu (đồng)
- **Trạng thái**: đã trả, chưa trả hoặc huỷ
- **Ghi chú**: huỷ nếu phiếu đã huỷ

## Cột trong `bang_gia.csv`
- **Dịch vụ**: tên dịch vụ
- **Đơn giá/kg**: giá một kg (đồng)

## Quy ước
- Dữ liệu có đến hết 30/06/2026.
- Phiếu có ghi chú `huỷ` không tính kg, phiếu hay tiền.
- Ngày dạng dd/mm/yyyy.
