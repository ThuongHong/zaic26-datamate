# Dữ liệu syn_thucung

Spa và tiêm phòng thú cưng. Mỗi dòng là một lịch hẹn; lịch mỗi tháng một sheet.

## File
- `lich_hen.xlsx` (xlsx)
- `vaccine.csv` (csv)

## Cột trong `lich_hen.xlsx`
- **Mã lịch**: mã lịch hẹn
- **Ngày hẹn**: ngày hẹn
- **Loại dịch vụ**: Spa hoặc Tiêm phòng
- **Loại thú**: Chó hoặc Mèo
- **Tên thú**: tên thú cưng
- **Vaccine**: tên vaccine, trống với spa
- **Ngày tái tiêm**: ngày nên tiêm lại, trống với spa
- **Giá**: tiền dịch vụ (đồng)
- **Ghi chú**: huỷ nếu lịch đã huỷ

## Cột trong `vaccine.csv`
- **Vaccine**: tên vaccine
- **Số ngày tái tiêm**: số ngày sau ngày tiêm để tiêm lại

## Quy ước
- Dữ liệu có đến hết 30/06/2026.
- Lịch có ghi chú `huỷ` không tính.
- Ngày dạng dd/mm/yyyy.
