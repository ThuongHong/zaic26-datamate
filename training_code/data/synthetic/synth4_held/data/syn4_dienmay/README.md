# Dữ liệu syn4_dienmay

Cửa hàng điện máy có 2 chi nhánh (Quận 1 và Thủ Đức), mỗi chi nhánh một file sổ bán riêng, dùng chung danh mục hàng (có thời gian bảo hành) và danh sách nhân viên.

## File
- `cn1_quan1.xlsx` (xlsx) — mỗi sheet một tháng `Thang M-2026`
- `cn2_thuduc.csv` (csv)
- `hang.csv` (csv)
- `nhan_vien.csv` (csv)

## Cột trong `cn1_quan1.xlsx`
- **Mã phiếu**: mã phiếu bán
- **Ngày bán**: ngày bán
- **Mã hàng**: mã hàng, nối với `hang.csv`
- **SL**: số lượng
- **Giá bán**: giá bán một cái (đồng)
- **NV bán**: tên gọi nhân viên bán
- **Ghi chú**: ghi chú; có chữ "huỷ" là phiếu đã huỷ

## Cột trong `cn2_thuduc.csv`
- **Ngày**: ngày bán
- **Số phiếu**: mã phiếu bán
- **Mã SP**: mã hàng, nối với `hang.csv`
- **Số lượng**: số lượng
- **Đơn giá**: giá bán một cái (đồng)
- **Nhân viên**: tên gọi nhân viên bán
- **Note**: ghi chú; có chữ "huỷ" là phiếu đã huỷ

## Cột trong `hang.csv`
- **Mã hàng**: mã hàng
- **Tên hàng**: tên hàng
- **Nhóm**: nhóm hàng
- **Giá vốn**: giá vốn một cái (đồng)
- **Giá niêm yết**: giá niêm yết (đồng)
- **Bảo hành (tháng)**: số tháng bảo hành tính từ ngày bán

## Cột trong `nhan_vien.csv`
- **Mã NV**: mã nhân viên
- **Họ tên**: họ tên đầy đủ
- **Chi nhánh**: chi nhánh làm việc

## Quy ước
- Dữ liệu có đến hết 30/06/2026.
- **Hai chi nhánh, hai file khác định dạng**: `cn1_quan1.xlsx` là chi nhánh Quận 1 (mỗi tháng một sheet `Thang M-2026`, cột Ngày bán, SL, Giá bán, NV bán, Ghi chú); `cn2_thuduc.csv` là chi nhánh Thủ Đức (một bảng cả năm, cột Ngày, Số lượng, Đơn giá, Nhân viên, Note). Cùng ý nghĩa, tên cột khác nhau. Hỏi "cả hai chi nhánh" hay "tổng" là cộng cả hai file.
- Ngày ở cả hai file có thể ghi dạng dd/mm/yyyy, "d thg m yyyy" hoặc số thứ tự ngày của Excel (số ngày tính từ 30/12/1899). Giá bán ở file Quận 1 có thể ghi "7.900.000đ", "7900k" hoặc số thường.
- Cột nhân viên ghi tên gọi (tên cuối, có thể kèm a./c./chị); `nhan_vien.csv` có họ tên đầy đủ và chi nhánh.
- Phiếu có chữ huỷ (hoặc hủy) trong ghi chú là phiếu đã huỷ. File bán hàng không ghi khách hàng.
