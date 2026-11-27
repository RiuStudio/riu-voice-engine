RIU VOICE ENGINE — giọng đọc tiếng Việt trên máy
================================================

Cài đặt (1 lần):
  1. Giải nén thư mục này ra chỗ bạn muốn (ví dụ: Ổ D:\Riu Voice Engine).
  2. Bấm đúp vào file:
       - Windows: "Riu Voice Engine" (file .bat)
       - macOS / Linux: "Riu Voice Engine.command"
       - hoặc chạy: bash setup.sh
  3. Nếu máy hỏi có cho phép chạy không, chọn "Cho phép" / "Open".
     (macOS: chuột phải vào file → Open, chỉ lần đầu.)

Xong. Trình duyệt sẽ tự mở trang cài đặt giọng đọc.
Từ lần sau, mỗi khi mở máy, engine tự chạy mà bạn không cần làm gì.

Dùng trong RiuStudio:
  - Vào Cài đặt → Giọng đọc → chọn "Riu Voice Engine (máy của bạn)".
  - Bấm "Kiểm tra kết nối". Nếu trình duyệt hỏi quyền kết nối với máy, chọn Cho phép.

Từ điển phát âm (giống CIT):
  - Mở thư mục "moistdata" → "Mo tu dien" (hoặc Cài đặt → tab Từ điển).
  - Thêm từ viết tắt và cách đọc, ví dụ: TP.HCM → thành phố Hồ Chí Minh.
  - Bấm "Nghe thử" để so sánh trước và sau khi áp từ điển.

Tắt / mở lại / gỡ:
  - Tắt tạm:   moistdata → "Tat engine"   (hoặc: bash scripts/stop.sh)
  - Mở lại:    moistdata → "Mo cai dat"   (hoặc: bash setup.sh)
  - Gỡ hoàn toàn: moistdata → "Go cai dat" (hoặc: bash setup.sh --uninstall)
    Dữ liệu trong thư mục "data" được giữ lại.

Xoá thư mục này (đọc kỹ):
  Muốn bỏ hẳn engine thì chạy "Go cai dat" TRƯỚC, rồi mới xoá thư mục.
  Nếu bạn xoá thư mục trực tiếp, mục khởi động cùng máy vẫn còn và Windows/macOS
  sẽ báo lỗi mỗi lần đăng nhập.

  Cách gỡ khi thư mục đã bị xoá (chọn 1):
    - Windows: tải và bấm đúp file này, không cần cài gì:
        https://github.com/RiuStudio/riu-voice-engine/releases/latest/download/cleanup.bat
      (hoặc: tải cả bản zip, giải nén, chạy scripts\cleanup.ps1)
    - macOS / Linux: chạy 1 dòng trong Terminal:
        curl -fsSL https://raw.githubusercontent.com/RiuStudio/riu-voice-engine/main/scripts/cleanup.sh | bash

  Hai công cụ trên chỉ xoá mục khởi động CỦA ENGINE NÀY và tắt tiến trình của nó.
  Không đụng vào ứng dụng khác.

Bản cài theo hệ điều hành:
  Mỗi máy cần đúng bản của nó (Windows / macOS Apple chip / macOS Intel / Linux).
  Không dùng chéo được: engine chạy bằng mã máy biên dịch sẵn cho từng hệ điều hành.

Lưu ý:
  - Lần đầu tạo giọng đọc, engine có thể mất một lúc để tải model.
  - Không chạy cùng lúc với CIT Voice Studio (cả hai cùng dùng cổng 8001).
  - Cài đặt và từ điển được lưu trong thư mục "data". Sao lưu thư mục này
    nếu bạn muốn giữ từ điển khi chuyển sang máy khác.
  - Log khi cần kiểm tra: data/logs/engine.log, data/logs/supervisor.log

Giấy phép:
  Engine giọng đọc dùng VieNeu-TTS của Phạm Nguyễn Ngọc Bảo, phát hành theo
  Apache License 2.0. Giọng đọc dựng sẵn và audio tạo ra được phép dùng cho cả
  mục đích thương mại. Xem đầy đủ ở:
    - THIRD-PARTY-NOTICES.txt   (danh sách thành phần + điều kiện)
    - LICENSES/Apache-2.0.txt   (toàn văn giấy phép)
  Khi chia sẻ lại thư mục này, giữ nguyên hai file trên.

