# Ôn tập Tư tưởng Hồ Chí Minh – Streamlit

## Có gì trong project?

- `app.py`: ứng dụng Streamlit.
- `questions.json`: 249 câu được trích xuất từ PDF người dùng gửi; đáp án nhận diện theo phần chữ in đậm/nghiêng.
- `supabase_setup.sql`: tạo bảng lưu từng lượt làm và chính sách bảo mật theo tài khoản.
- `requirements.txt`: thư viện cần cài.

## Lưu ý quan trọng về file PDF nguồn

PDF được đánh số đến câu 341, nhưng nội dung trong file hiện tại **không có đủ 341 câu**. Phần đầu chạy từ câu 1 đến câu 209 (không thấy câu 86); sau câu 209, tài liệu nhảy thẳng sang câu 300. Không có phần câu 210–299 trong PDF. Trong đoạn cuối cũng không thấy câu 306. Vì vậy dữ liệu lấy được là **249 câu thực tế**, chia đều thành 3 bài, mỗi bài 83 câu. Project không tự bịa thêm 92 câu còn thiếu.

Khi có trang/file chứa câu 210–299 và các câu bị thiếu, có thể bổ sung vào `questions.json` để hoàn thiện bộ 341 câu.

## Chạy thử trên máy

```bash
python -m venv .venv
```

Windows:

```bash
.venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

Nếu chưa cấu hình Supabase, ứng dụng dùng SQLite cục bộ (`local_attempts.sqlite3`) để chạy thử. Chế độ này chỉ nên dùng trên máy cá nhân; trên Streamlit Cloud, hồ sơ cục bộ được tạo theo phiên và không thay thế việc đăng nhập Supabase để lưu lịch sử lâu dài qua những lần truy cập.

## Cấu hình để deploy Streamlit Community Cloud và lưu lịch sử lâu dài

1. Tạo project Supabase.
2. Mở **SQL Editor**, chạy toàn bộ nội dung `supabase_setup.sql`.
3. Trong Streamlit Community Cloud, mở **App → Settings → Secrets** và thêm:

```toml
SUPABASE_URL = "https://YOUR_PROJECT.supabase.co"
SUPABASE_ANON_KEY = "YOUR_SUPABASE_PUBLISHABLE_OR_ANON_KEY"
```

4. Đẩy các file trong project lên GitHub, chọn `app.py` làm Main file path rồi deploy.
5. Đăng ký tài khoản trên ứng dụng và đăng nhập. Mỗi lượt làm được lưu theo tài khoản.

**Không đưa `service_role` key lên GitHub hoặc Streamlit Secrets cho ứng dụng này.** Chỉ dùng publishable/anon key cùng Row Level Security đã được bật trong file SQL.

## Cách sử dụng

- Chọn Bài 1, Bài 2 hoặc Bài 3 (mỗi bài 83 câu).
- Chọn **Luyện tập** để xem đúng/sai sau mỗi câu hoặc **Thi thử** để xem điểm khi nộp bài.
- Câu trả lời và vị trí làm được tự động lưu.
- Muốn làm lại từ đầu, chọn **Bắt đầu → Tạo lượt làm mới**. Lượt cũ vẫn được giữ trong **Lịch sử**.
- **Ôn câu sai** tổng hợp những câu đã chọn sai trong các lượt đã lưu.

## Ghi chú dữ liệu

- Số câu hiển thị trong giao diện là số câu gốc trong PDF.
- Các câu có ký tự đáp án bị lặp trong tài liệu được hiển thị lại theo nhãn A–D duy nhất để tránh chọn nhầm; nội dung phương án được giữ nguyên.
- Câu trả lời đúng được đọc từ phần in đậm/nghiêng trong PDF gốc.
