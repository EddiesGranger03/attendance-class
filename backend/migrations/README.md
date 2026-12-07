# Migrations (Alembic)

Hiện `app.main.auto_migrate` vẫn chạy lúc khởi động (chỉ thêm cột/index, không xóa).
Alembic được chuẩn bị sẵn để các thay đổi schema TỪ NAY có lịch sử và hoàn tác được:

    cd backend
    alembic stamp 0001          # đánh dấu DB hiện tại là baseline (không đổi dữ liệu) - chạy 1 lần
    alembic revision -m "mô tả" # tạo migration mới
    alembic upgrade head        # áp dụng (hãy backup / tạo Neon branch trước)

Chưa nối vào startup có chủ đích: migration chạy tay, có kiểm soát, trên DB thật.
