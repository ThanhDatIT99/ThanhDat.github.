# ACCOUNT MULTI

Ứng dụng desktop quản lý tài khoản Google và mở nhiều website trong các hồ sơ Chrome riêng. Đây là bản **Giai đoạn 1** với đăng nhập thủ công lần đầu và dùng lại phiên Chrome còn hiệu lực.

## Mở trên Windows 64-bit

[Tải bản GUI cho Windows (.zip)](https://github.com/ThanhDatIT99/ThanhDat.github./releases/download/account-multi-v0.1.2/ACCOUNT-MULTI-Windows-x64.zip)

1. Cài **Google Chrome** nếu máy chưa có.
2. Nhấp chuột phải tệp `ACCOUNT-MULTI-Windows-x64.zip` và chọn **Giải nén tất cả**.
3. Nhấp đúp **ACCOUNT MULTI.exe** trong thư mục đã giải nén. Bản này đã kèm Python và các thư viện. Giữ tệp EXE và các thư mục đi kèm trong cùng thư mục đã giải nén.
4. Tạo mật khẩu chính để khởi tạo dữ liệu. Dùng mật khẩu này mỗi lần mở ứng dụng.

## Sử dụng

- Trong tab **Thư viện website**, thêm mỗi URL một lần. Gmail, Google Drive và YouTube đã có sẵn. Trường **Dấu hiệu đăng nhập** nhận CSS selector hoặc `text:Nội dung`. Trên Windows, ACCOUNT MULTI mở Chrome trực tiếp và báo **Đã mở**. Bạn có thể kiểm tra trạng thái đăng nhập trên website.
- Thêm tài khoản, rồi chọn **Trang đích** ở từng dòng. Dùng bộ lọc nhóm và **Chọn dòng hiển thị** để chọn theo nhóm. **Gán trang đích** áp dụng cho toàn bộ dòng đã đánh dấu, kể cả những dòng đang ẩn bởi bộ lọc.
- Bấm **Mở tất cả** để mở các dòng đã đánh dấu. Lần đầu, tự đăng nhập trực tiếp trong cửa sổ Chrome của từng hồ sơ. Chọn **Đăng nhập bằng Google** nếu website có nút đó. **Đăng nhập lại** mở trang tài khoản Google trong hồ sơ tương ứng. Các lần sau Chrome dùng lại phiên còn hiệu lực.
- **Cài đặt** điều chỉnh số cửa sổ mở cùng lúc và khoảng trễ ngẫu nhiên giữa các lần khởi chạy. Nếu đạt giới hạn, các tài khoản còn lại ở trạng thái **Đang chờ** tới khi có cửa sổ được đóng. Dùng **Đóng tất cả** để đóng phiên đang mở và hủy hàng chờ.
- **Lưu bộ cấu hình** ghi lại các cặp tài khoản và website đã đánh dấu. Trong tab **Bộ cấu hình**, chọn một mục rồi bấm **Nạp** hoặc **Nạp và mở**.
- **Nhập tài khoản** hỗ trợ UTF-8 TXT phân cách bằng `|` hoặc CSV phân cách bằng dấu phẩy, theo thứ tự `email|pass|recovery|2fa_secret`. Cột khôi phục và TOTP có thể bỏ qua. Dòng tiêu đề bắt đầu bằng `email` là tùy chọn. Email trùng được bỏ qua.
- **Xuất tài khoản** tạo CSV gồm email, nhóm, website hoặc tạo bản sao lưu `.qlbackup` mã hóa các trường bảo mật. Để khôi phục bản sao lưu, chọn tệp này khi nhập và nhập mật khẩu chính của bản sao lưu. Bản sao lưu tài khoản chỉ chứa thông tin tài khoản, gồm các trường bảo mật đã mã hóa.
- **Nhật ký** hiển thị trạng thái và thông báo bằng tiếng Việt, có nút xuất TXT. Khi thoát ứng dụng, các cửa sổ do ứng dụng quản lý được đóng và phiên được giữ trên đĩa. Thao tác **Xóa tài khoản** có xác nhận và sẽ xóa hồ sơ Chrome tương ứng.

## Mở tab mới trong cùng hồ sơ Chrome

1. Bấm **Mở** ở tài khoản cần dùng trong ACCOUNT MULTI.
2. Đăng nhập trực tiếp trên Google trong cửa sổ Chrome vừa mở nếu được yêu cầu.
3. Bấm **Ctrl+T ngay trong cửa sổ đó**. Tab mới dùng lại phiên của hồ sơ này khi phiên còn hiệu lực.

Phiên trong cửa sổ Chrome mở từ menu Start thuộc hồ sơ Chrome bạn chọn ở đó. Mỗi tài khoản trong ACCOUNT MULTI có một hồ sơ riêng.

Nếu Google báo trình duyệt hoặc ứng dụng có thể không an toàn, hãy kiểm tra đang dùng bản v0.1.2 trở lên và đã đóng các cửa sổ do bản cũ mở. Nếu lỗi vẫn xảy ra, thử cùng tài khoản trong Chrome mở từ menu Start để xác định lỗi có xảy ra với cả Chrome thường hay chỉ với hồ sơ của ACCOUNT MULTI.

## Dữ liệu

Trên Windows, SQLite và hồ sơ Chrome nằm trong `%LOCALAPPDATA%\MultiAccountQuickLogin`. Mật khẩu Google, email khôi phục, khóa TOTP, proxy và ghi chú được bảo vệ bằng AES-256-GCM với khóa dẫn xuất bằng scrypt. Email đăng nhập, nhóm, danh sách website và cấu hình hoạt động là thông tin tra cứu trong SQLite. Hồ sơ Chrome do Chrome quản lý và tách riêng cho từng tài khoản. Bản desktop mới dùng thư mục dữ liệu riêng, nên cần thiết lập hồ sơ Google lần đầu trong bản này.

## Chạy từ mã nguồn

Cần Python 3.11+, Google Chrome bản cài trên máy và môi trường đồ họa. Trên Windows, ứng dụng mở Chrome đã cài với hồ sơ riêng. Trên các hệ điều hành khác, Playwright dùng `channel="chrome"` và mở cửa sổ hiển thị.

```sh
python -m pip install -r requirements.txt
python quick_login.py
```

Có thể truyền `--data-dir` để kiểm thử với kho dữ liệu khác. Không cần chạy `playwright install` khi Google Chrome đã có sẵn.
