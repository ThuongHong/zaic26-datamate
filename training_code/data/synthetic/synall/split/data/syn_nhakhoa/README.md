# Dữ liệu syn_nhakhoa

Phòng khám nha khoa. Phiếu khám mỗi tháng một sheet, kèm danh mục dịch vụ.

## File
- `phieu_kham.xlsx` (xlsx)
- `dich_vu.csv` (csv)

## Cột trong `phieu_kham.xlsx`
- **Mã lượt**: mã lượt khám
- **Ngày khám**: ngày khám
- **Bác sĩ**: tên bác sĩ phụ trách
- **Mã DV**: mã dịch vụ
- **Dịch vụ**: tên dịch vụ
- **Số tiền**: tiền dịch vụ sau giảm (đồng)
- **Hoa hồng (%)**: phần trăm hoa hồng của bác sĩ trên lượt
- **Đã thanh toán**: số khách đã trả (đồng)
- **Còn nợ**: số khách còn nợ (đồng)
- **Ghi chú**: huỷ nếu lượt đã huỷ

## Cột trong `dich_vu.csv`
- **Mã DV**: mã dịch vụ
- **Tên dịch vụ**: tên dịch vụ
- **Đơn giá**: giá niêm yết (đồng)

## Quy ước
- Dữ liệu có đến hết 30/06/2026.
- Lượt có ghi chú `huỷ` không tính vào doanh thu, lượt khám, hoa hồng hay nợ.
- Ngày dạng dd/mm/yyyy.
