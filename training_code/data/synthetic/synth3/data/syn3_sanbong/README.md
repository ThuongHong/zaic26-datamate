# Dữ liệu syn3_sanbong

Sân bóng mini và sân cầu lông cho thuê theo giờ. Mỗi dòng là một lượt đặt sân; mỗi tháng một sheet. Tiền sân không ghi trong sổ đặt mà tính theo bảng giá.

## File
- `dat_san.xlsx` (xlsx) — mỗi tháng một sheet `Thang M-2026`, cùng tiêu đề cột
- `san.csv` (csv)
- `bang_gia.csv` (csv)

## Cột trong `dat_san.xlsx`
- **Mã đặt**: mã lượt đặt
- **Ngày**: ngày đá
- **Sân**: tên sân, nối với `san.csv`
- **Giờ bắt đầu**: giờ bắt đầu
- **Giờ kết thúc**: giờ kết thúc (hết giờ này là trống sân)
- **Khách**: tên người đặt
- **Cọc**: tiền cọc đã nhận (đồng)
- **Ghi chú**: ghi chú; có chữ "huỷ" là lượt đặt đã huỷ

## Cột trong `san.csv`
- **Sân**: tên sân
- **Loại sân**: Sân 5, Sân 7 hoặc Cầu lông

## Cột trong `bang_gia.csv`
- **Loại sân**: loại sân
- **Khung giờ**: Thường hoặc Cao điểm
- **Từ giờ**: bắt đầu khung giờ
- **Đến giờ**: kết thúc khung giờ
- **Giá/giờ**: giá một giờ thuê (đồng)

## Quy ước
- Dữ liệu có đến hết 30/06/2026.
- Ngày có thể ghi dạng dd/mm/yyyy, "d thg m yyyy" hoặc số thứ tự ngày của Excel (số ngày tính từ 30/12/1899).
- Giờ ghi dạng 17:30, 17h30 hoặc 17h (17h là 17:00). Mọi lượt đặt nằm trong 06:00 đến 23:00 và không trùng nhau trên cùng một sân.
- Lượt đặt có chữ huỷ (hoặc hủy) trong ghi chú là lượt đã huỷ.
