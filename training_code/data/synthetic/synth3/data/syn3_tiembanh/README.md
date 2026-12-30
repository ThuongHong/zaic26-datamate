# Dữ liệu syn3_tiembanh

Tiệm bánh nhận đặt trước. Mỗi dòng là một đơn đặt (một món); mỗi tháng một sheet theo ngày đặt. Khách đặt trước, nhận cọc, và lấy bánh vào Ngày lấy.

## File
- `don_dat.xlsx` (xlsx) — mỗi tháng một sheet `Thang M-2026`, cùng tiêu đề cột
- `menu.csv` (csv)

## Cột trong `don_dat.xlsx`
- **Mã đơn**: mã đơn đặt
- **Ngày đặt**: ngày khách đặt (sheet theo cột này)
- **Ngày lấy**: ngày khách đến lấy bánh
- **Khách**: tên khách
- **Mã món**: mã món, nối với `menu.csv`
- **Món**: tên viết tắt của món như chủ tiệm ghi tay
- **SL**: số lượng (cái hoặc hộp)
- **Thành tiền**: tiền cả đơn (đồng)
- **Cọc**: tiền cọc đã nhận lúc đặt (đồng), 0 nếu không cọc
- **Ghi chú**: ghi chú; có chữ "huỷ" là đơn đã huỷ

## Cột trong `menu.csv`
- **Mã món**: mã món
- **Tên món**: tên đầy đủ
- **Viết tắt**: tên viết tắt hay dùng trong sổ
- **Nhóm**: Bánh kem, Bánh mì ngọt hoặc Hộp quà
- **Giá**: giá niêm yết một cái hoặc một hộp (đồng)

## Quy ước
- Dữ liệu có đến hết 30/06/2026.
- Ngày có thể ghi dạng dd/mm/yyyy, "d thg m yyyy" hoặc số thứ tự ngày của Excel (số ngày tính từ 30/12/1899).
- Thành tiền và Cọc có thể ghi "450.000đ", "450k" hoặc số thường. Tên khách đôi khi viết thường ("chị hạnh" và "Chị Hạnh" là một người).
- Đơn có Ngày lấy sau ngày cuối của dữ liệu là đơn đã đặt nhưng chưa tới ngày lấy.
- Đơn có chữ huỷ (hoặc hủy) trong ghi chú là đơn đã huỷ.
