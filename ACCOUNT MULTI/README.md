# Multi-Account Quick Launcher

Ứng dụng Windows mở các website trong hồ sơ Google Chrome riêng cho từng tài khoản. Bạn đăng nhập trực tiếp trong Chrome lần đầu. Các lượt mở sau dùng lại phiên còn hiệu lực trong hồ sơ đó.

## Chạy trên Windows 64-bit

1. Tải và nhấp đúp **Multi-Account-Quick-Launcher-Windows-x64.exe**. Máy cần có Google Chrome. [Tải bản Windows](https://github.com/ThanhDatIT99/ThanhDat.github./releases/download/account-multi-v0.3.0/Multi-Account-Quick-Launcher-Windows-x64.exe)
2. Tạo hoặc nhập mật khẩu chính. Nếu nâng cấp từ ACCOUNT MULTI, ứng dụng dùng lại SQLite và hồ sơ Chrome trong `%LOCALAPPDATA%\MultiAccountQuickLogin`.
3. Nếu Chrome được cài ở vị trí khác, mở **Cài đặt → Chọn tệp** và chọn `chrome.exe`.

## Kiểm tra với hai tài khoản

1. Vào **Thư viện website** để thêm hai trang đích. Trong tab **Tài khoản**, thêm hai email và chọn một trang đích cho mỗi dòng. Bạn có thể lọc theo nhóm rồi dùng **Gán trang đích** để đổi website cho các dòng đã đánh dấu.
2. Trong **Cài đặt**, đặt số cửa sổ tối đa ít nhất là 2. Bạn cũng có thể chỉnh thời gian chờ mở và số lần thử lại khi Chrome không khởi chạy được. Đánh dấu hai tài khoản rồi bấm **Mở tất cả**. Mỗi tài khoản sẽ mở website được gán trong một hồ sơ riêng.
3. Đăng nhập lần đầu trong từng cửa sổ Chrome. Nếu đã lưu mật khẩu hoặc khóa TOTP, dùng **Copy pass** hoặc **Copy 2FA** để dán thủ công. Ứng dụng xóa nội dung do nó sao chép sau khoảng 30 giây nếu nội dung đó vẫn đang ở clipboard.
4. Tích **Đã đăng nhập** sau khi đăng nhập xong. Đây là trạng thái do bạn đánh dấu, có thể dùng để lọc. Cột **Trạng thái** theo dõi việc mở và đóng cửa sổ.
5. Bấm **Xếp cửa sổ** để xem hai hồ sơ cạnh nhau. Ứng dụng lưu vị trí và kích thước cửa sổ để dùng lại khi mở hồ sơ. Bấm **Đóng tất cả**, rồi mở lại và xác nhận từng website dùng đúng phiên. Có thể lưu các lựa chọn dưới dạng **Bộ cấu hình** rồi dùng **Nạp và mở**.

## Nhập, xuất và proxy

- TXT dùng dấu `|`, CSV dùng dấu phẩy. Thứ tự cột là `email|pass|recovery|2fa_secret`. Có thể dùng hàng tiêu đề. Ứng dụng bỏ qua email trùng.
- **Xuất tài khoản** mặc định tạo bản sao lưu mã hóa. Xuất TXT/CSV sẽ ghi cả mật khẩu và khóa TOTP dạng văn bản sau khi bạn xác nhận.
- Proxy HTTP nhận `host:port` hoặc `host:port:user:pass`. Ứng dụng chỉ chuyển địa chỉ proxy cho Chrome. Nếu proxy yêu cầu xác thực, nhập thông tin trong hộp thoại Chrome. Đóng rồi mở hồ sơ sau khi thay đổi proxy.
- SQLite mã hóa mật khẩu, khóa TOTP, email khôi phục, ghi chú và proxy bằng AES-256-GCM với khóa dẫn xuất bằng scrypt. Nhật ký chỉ chứa thông tin hoạt động. **Xóa tài khoản** yêu cầu xác nhận trước khi xóa hồ sơ Chrome.

## Chạy từ mã nguồn trên Windows

```powershell
py -3 -m pip install -r requirements.txt
py -3 quick_login.py
```

Cần Python 3.11+ và Google Chrome. Trên Windows, `py -3 check_windows_chrome.py` chạy bài kiểm thử ứng dụng với hai hồ sơ Chrome và website thử nghiệm cục bộ.
