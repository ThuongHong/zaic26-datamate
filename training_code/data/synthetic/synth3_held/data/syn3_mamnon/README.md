# Dữ liệu syn3_mamnon

Nhóm trẻ / mầm non tư thục. Danh sách bé, các ngày nghỉ (mỗi tháng một sheet) và bảng hoàn tiền ăn theo lớp. Học phí tháng trừ tiền ăn các ngày nghỉ có phép.

## File
- `be.csv` (csv)
- `nghi_hoc.xlsx` (xlsx) — mỗi tháng một sheet `Thang M-2026`, cùng tiêu đề cột
- `lop.csv` (csv)

## Cột trong `be.csv`
- **Mã bé**: mã bé
- **Họ tên**: tên bé
- **Lớp**: Mầm, Chồi hoặc Lá
- **Ngày nhập học**: ngày bé bắt đầu đi học
- **Ngày thôi học**: ngày bé thôi học, để trống nếu còn học
- **Học phí/tháng**: học phí một tháng của bé (đồng)
- **Ghi chú**: ghi chú; có chữ "huỷ" là hồ sơ đã huỷ (bé không nhập học)

## Cột trong `nghi_hoc.xlsx`
- **Ngày nghỉ**: ngày bé nghỉ
- **Mã bé**: mã bé
- **Phép**: có nếu nghỉ có xin phép, không nếu nghỉ không phép
- **Ghi chú**: ghi chú; có chữ "huỷ" là dòng ghi nhầm đã huỷ

## Cột trong `lop.csv`
- **Lớp**: tên lớp
- **Cô chủ nhiệm**: cô chủ nhiệm
- **Hoàn tiền ăn/ngày nghỉ có phép**: tiền ăn hoàn lại cho mỗi ngày nghỉ có phép (đồng)

## Quy ước
- Dữ liệu có đến hết 30/06/2026.
- Ngày có thể ghi dạng dd/mm/yyyy, "d thg m yyyy" hoặc số thứ tự ngày của Excel (số ngày tính từ 30/12/1899).
- Học phí/tháng có thể ghi "1.500.000đ", "1500k" hoặc số thường.
- Mỗi dòng trong `nghi_hoc.xlsx` là một bé nghỉ một ngày (chỉ ghi ngày đi học trong tuần).
- Dòng có chữ huỷ (hoặc hủy) trong ghi chú là dòng đã huỷ.
