# Dữ liệu syn4_tiectiec

Nhà hàng chuyên nhận tiệc (cưới, sinh nhật, liên hoan, thôi nôi) theo ngày; khách đặt trước và cọc. Có sổ chi phí (mặt bằng, lương, điện nước) và giá vốn mỗi bàn để tính lãi.

## File
- `tiec.xlsx` (xlsx) — mỗi sheet một tháng `Thang M-2026`
- `gia_von.csv` (csv)
- `chi_phi.csv` (csv)

## Cột trong `tiec.xlsx`
- **Mã tiệc**: mã tiệc
- **Ngày tổ chức**: ngày tổ chức tiệc (sheet theo cột này)
- **Ngày đặt**: ngày khách đặt và cọc
- **Loại tiệc**: loại tiệc, nối với `gia_von.csv`
- **Chủ tiệc**: tên người đặt
- **Số bàn**: số bàn
- **Giá/bàn**: giá một bàn (đồng)
- **Cọc**: tiền cọc đã nhận (đồng)
- **Ghi chú**: ghi chú; có chữ "huỷ" là tiệc đã huỷ

## Cột trong `gia_von.csv`
- **Loại tiệc**: loại tiệc
- **Giá vốn/bàn**: giá vốn thực phẩm và phục vụ một bàn (đồng)

## Cột trong `chi_phi.csv`
- **Ngày**: ngày chi
- **Nhóm**: Mặt bằng, Lương, Điện nước hoặc Khác
- **Khoản**: nội dung khoản chi
- **Số tiền**: số tiền chi (đồng)
- **Ghi chú**: ghi chú; có chữ "huỷ" là khoản ghi nhầm đã huỷ

## Quy ước
- Dữ liệu có đến hết 30/06/2026.
- `tiec.xlsx` mỗi sheet là một tháng của **ngày tổ chức**, từ `Thang 1-2026` đến `Thang 9-2026`: các sheet tháng 7 đến tháng 9 là tiệc đã đặt trước, chưa tổ chức (ngày đặt đều trước hoặc đúng ngày cuối dữ liệu 30/06/2026).
- Sổ chi phí `chi_phi.csv` có đến hết 30/06/2026. Ngày ở cả hai file có thể ghi dạng dd/mm/yyyy, "d thg m yyyy" hoặc số thứ tự ngày của Excel (số ngày tính từ 30/12/1899).
- Tiền (Giá/bàn, Cọc, Số tiền) có thể ghi "3.500.000đ", "3500k" hoặc số thường.
- Tiệc huỷ được hoàn cọc đầy đủ. Dòng có chữ huỷ (hoặc hủy) trong ghi chú là dòng đã huỷ, ở cả hai file.
