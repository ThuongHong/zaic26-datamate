# Dữ liệu syn3_xuongmay

Xưởng may gia công trả công khoán theo sản phẩm. Mỗi dòng là sản lượng một thợ làm một công đoạn của một mã hàng trong một ngày; mỗi tháng một sheet. Xưởng nghỉ Chủ nhật và nghỉ Tết.

## File
- `san_luong.xlsx` (xlsx) — mỗi tháng một sheet `Thang M-2026`, cùng tiêu đề cột
- `don_gia.csv` (csv)
- `tho.csv` (csv)

## Cột trong `san_luong.xlsx`
- **Ngày**: ngày làm
- **Thợ**: tên gọi của thợ (xem `tho.csv`)
- **Mã hàng**: mã hàng, nối với `don_gia.csv`
- **Công đoạn**: công đoạn làm
- **SL làm**: số cái thợ làm ra trong ngày
- **SL lỗi**: số cái lỗi trong số đã làm
- **Ghi chú**: ghi chú; có chữ "huỷ" là dòng ghi nhầm đã huỷ

## Cột trong `don_gia.csv`
- **Mã hàng**: mã hàng
- **Tên mẫu**: tên mẫu hàng
- **Công đoạn**: công đoạn
- **Đơn giá/cái**: tiền công một cái ở công đoạn đó (đồng)

## Cột trong `tho.csv`
- **Mã thợ**: mã thợ
- **Họ tên**: họ tên đầy đủ
- **Tổ**: tổ A hoặc B

## Quy ước
- Dữ liệu có đến hết 30/06/2026.
- Ngày có thể ghi dạng dd/mm/yyyy, "d thg m yyyy" hoặc số thứ tự ngày của Excel (số ngày tính từ 30/12/1899).
- Cột Thợ ghi tên gọi (tên cuối của thợ, có thể kèm anh/chị/a./c.); `tho.csv` có họ tên đầy đủ. Tên cuối của mỗi thợ là duy nhất.
- Dòng có chữ huỷ (hoặc hủy) trong ghi chú là dòng đã huỷ.
