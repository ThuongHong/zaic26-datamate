# Dữ liệu syn_moto

Cửa hàng cho thuê xe máy. Mỗi dòng trong phiếu là một lần thuê; mỗi tháng một sheet.

## File
- `phieu_thue.xlsx` (xlsx)
- `xe.csv` (csv)

## Cột trong `phieu_thue.xlsx`
- **Mã phiếu**: mã phiếu thuê
- **Biển số**: biển số xe
- **Ngày thuê**: ngày bắt đầu thuê
- **Ngày trả dự kiến**: ngày hẹn trả xe
- **Ngày trả thực tế**: ngày khách trả xe, trống nếu chưa trả
- **Số ngày dự kiến**: số ngày thuê theo phiếu
- **Tiền thuê**: tiền thuê ghi trên phiếu (đồng)
- **Cọc**: tiền cọc (đồng)
- **Ghi chú**: huỷ nếu phiếu đã huỷ

## Cột trong `xe.csv`
- **Biển số**: biển số xe
- **Loại xe**: tên dòng xe
- **Giá thuê/ngày**: giá thuê một ngày (đồng)

## Quy ước
- Dữ liệu có đến hết 30/06/2026.
- Phiếu có ghi chú `huỷ` là phiếu đã huỷ.
- Ngày dạng dd/mm/yyyy.
