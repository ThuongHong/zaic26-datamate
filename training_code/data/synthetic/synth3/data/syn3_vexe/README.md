# Dữ liệu syn3_vexe

Đại lý bán vé xe khách hưởng hoa hồng theo nhà xe. Mỗi dòng là một vé (một mã vé, có thể nhiều ghế); mỗi tháng một sheet theo ngày bán.

## File
- `ve_ban.xlsx` (xlsx) — mỗi tháng một sheet `Thang M-2026`, cùng tiêu đề cột
- `tuyen.csv` (csv)
- `nha_xe.csv` (csv)
- `nhan_vien.csv` (csv)

## Cột trong `ve_ban.xlsx`
- **Mã vé**: mã vé
- **Ngày bán**: ngày bán vé (sheet theo cột này)
- **Ngày đi**: ngày xe chạy
- **Tuyến**: mã tuyến, nối với `tuyen.csv`
- **Nhà xe**: nhà xe, nối với `nha_xe.csv`
- **Số ghế**: số ghế trên vé
- **Giá vé**: giá một ghế (đồng)
- **Người bán**: tên gọi của nhân viên bán (xem `nhan_vien.csv`)
- **Ghi chú**: ghi chú; có chữ "huỷ" là vé đã huỷ

## Cột trong `tuyen.csv`
- **Mã tuyến**: mã tuyến
- **Tên tuyến**: tên tuyến

## Cột trong `nha_xe.csv`
- **Nhà xe**: tên nhà xe
- **Hoa hồng (%)**: phần trăm hoa hồng đại lý được hưởng trên tiền vé

## Cột trong `nhan_vien.csv`
- **Mã NV**: mã nhân viên
- **Họ tên**: họ tên đầy đủ

## Quy ước
- Dữ liệu có đến hết 30/06/2026.
- Ngày có thể ghi dạng dd/mm/yyyy, "d thg m yyyy" hoặc số thứ tự ngày của Excel (số ngày tính từ 30/12/1899).
- Giá vé có thể ghi "280.000đ", "280k" hoặc số thường. Tiền của một vé là Số ghế nhân Giá vé.
- Cột Người bán ghi tên gọi (tên cuối của nhân viên, có thể kèm a./c./chị); `nhan_vien.csv` có họ tên đầy đủ.
- Vé có Ngày đi sau ngày cuối của dữ liệu là vé đã bán cho chuyến chưa chạy.
- Vé có chữ huỷ (hoặc hủy) trong ghi chú là vé đã huỷ.
