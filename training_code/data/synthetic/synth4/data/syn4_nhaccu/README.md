# Dữ liệu syn4_nhaccu

Shop nhạc cụ: bán đàn và phụ kiện (có bán trả góp), cho thuê đàn theo tháng và nhận sửa đàn. Toàn bộ dữ liệu nằm trong một file SQLite.

## File
- `shop_nhac_cu.sqlite` (sqlite) — bảng: `ban_hang`, `thue_dan`, `sua_chua`

## Cột trong bảng `ban_hang` của `shop_nhac_cu.sqlite`
- **ma_phieu**: mã phiếu bán
- **ngay**: ngày bán (text)
- **ma_hang**: mã hàng
- **ten_hang**: tên hàng
- **nhom**: Guitar, Ukulele, Trống, Keyboard, Violin hoặc Phụ kiện
- **serial**: số serial của cây đàn bán ra, mỗi serial một cây; để trống với phụ kiện
- **so_luong**: số lượng
- **don_gia**: giá bán một cái (đồng)
- **hinh_thuc**: tiền mặt hoặc trả góp
- **tra_truoc**: tiền khách trả trước khi mua trả góp (đồng); trống nếu tiền mặt
- **so_ky**: số kỳ trả góp (mỗi kỳ một tháng); trống nếu tiền mặt
- **tien_ky**: tiền mỗi kỳ trả góp (đồng); trống nếu tiền mặt
- **da_tra_ky**: số kỳ khách đã trả tính đến hết ngày cuối dữ liệu; trống nếu tiền mặt
- **ghi_chu**: ghi chú; có chữ "huỷ" là phiếu đã huỷ

## Cột trong bảng `thue_dan` của `shop_nhac_cu.sqlite`
- **ma_thue**: mã phiếu thuê
- **ma_hang**: mã hàng của loại đàn
- **serial**: serial của cây đàn cho thuê (kho đàn thuê riêng, khác serial bán)
- **khach**: tên khách
- **ngay_thue**: ngày bắt đầu thuê (text)
- **so_thang**: số tháng thuê theo phiếu
- **gia_thang**: giá thuê một tháng (đồng)
- **coc**: tiền cọc (đồng)
- **ngay_tra**: ngày khách trả đàn (text); trống nếu chưa trả
- **ghi_chu**: ghi chú; có chữ "huỷ" là phiếu thuê đã huỷ

## Cột trong bảng `sua_chua` của `shop_nhac_cu.sqlite`
- **ma_phieu**: mã phiếu sửa
- **ngay_nhan**: ngày nhận đàn (text)
- **ngay_tra**: ngày trả đàn cho khách (text); trống nếu chưa trả
- **loai_dan**: loại đàn
- **tien_cong**: tiền công sửa (đồng)
- **tien_linh_kien**: tiền linh kiện (đồng)
- **ghi_chu**: ghi chú; có chữ "huỷ" là phiếu sửa đã huỷ

## Quy ước
- Dữ liệu có đến hết 30/06/2026.
- File `shop_nhac_cu.sqlite` có 3 bảng độc lập: `ban_hang`, `thue_dan`, `sua_chua`; không có khoá nối giữa các bảng.
- Cột ngày là TEXT, có thể ghi `yyyy-mm-dd` hoặc `dd/mm/yyyy`.
- Tiền là số nguyên đồng. Mỗi dòng `ban_hang` là một phiếu bán một mặt hàng; đàn bán ra có serial, phụ kiện thì không.
- Dòng có chữ huỷ (hoặc hủy) trong ghi chú là dòng đã huỷ, ở cả 3 bảng.
