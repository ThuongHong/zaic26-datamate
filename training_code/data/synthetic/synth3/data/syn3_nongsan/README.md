# Dữ liệu syn3_nongsan

Đại lý phân bón, thuốc bảo vệ thực vật và hạt giống bán cho nông dân, hay bán chịu. Sổ bán hàng mỗi tháng một sheet; tiền khách trả nợ ghi riêng.

## File
- `ban_hang.xlsx` (xlsx) — mỗi tháng một sheet `Thang M-2026`, cùng tiêu đề cột
- `thu_no.csv` (csv)
- `hang.csv` (csv)

## Cột trong `ban_hang.xlsx`
- **Mã phiếu**: mã phiếu bán
- **Ngày**: ngày bán
- **Khách**: tên khách
- **Mã hàng**: mã hàng, nối với `hang.csv`
- **SL**: số lượng bán
- **ĐV**: đơn vị của số lượng: bao hoặc đơn vị cơ bản của hàng
- **Đơn giá**: giá một ĐV (đồng)
- **Trả ngay**: tiền khách trả ngay lúc mua (đồng), để trống nếu ghi nợ hết
- **Ghi chú**: ghi chú; có chữ "huỷ" là phiếu đã huỷ

## Cột trong `thu_no.csv`
- **Ngày**: ngày thu tiền nợ
- **Khách**: tên khách
- **Số tiền**: tiền khách trả nợ (đồng)
- **Ghi chú**: ghi chú; có chữ "huỷ" là khoản ghi nhầm đã huỷ

## Cột trong `hang.csv`
- **Mã hàng**: mã hàng
- **Tên hàng**: tên hàng
- **Nhóm**: Phân bón, Thuốc BVTV hoặc Hạt giống
- **ĐV cơ bản**: đơn vị cơ bản của hàng (kg, chai hoặc gói)
- **Kg/bao**: số kg trong một bao, để trống nếu hàng không bán theo bao

## Quy ước
- Dữ liệu có đến hết 30/06/2026.
- Ngày có thể ghi dạng dd/mm/yyyy, "d thg m yyyy" hoặc số thứ tự ngày của Excel (số ngày tính từ 30/12/1899).
- Tiền có thể ghi "1.500.000đ", "1500k" hoặc số thường. Không có cột thành tiền: thành tiền của phiếu là SL nhân Đơn giá.
- **Quy đổi**: hàng có Kg/bao khác trống bán được theo bao: 1 bao = Kg/bao kg. Đơn vị không phải bao là đơn vị cơ bản của hàng.
- Tên khách đôi khi viết thường hoặc thừa dấu cách ("chú ba" và "Chú Ba" là một người).
- Phiếu bán và khoản thu nợ có chữ huỷ (hoặc hủy) trong ghi chú là đã huỷ.
