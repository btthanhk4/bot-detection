# DATACAT-ML: một mô hình học máy dùng cả bốn phương pháp

Thí nghiệm ngoại tuyến (04/12/2026). Không đổi chính sách đang chạy, không deploy, không đọc production:
dữ liệu lấy từ bản sao lưu `backups/datacat-2026-11-29` (đọc thẳng tệp `mongodump --archive`).
Dữ liệu trung gian nằm ở `backups/ml_fusion/` (ngoài repo, có dữ liệu cá nhân đã bỏ định danh: **không commit**).

## Chạy lại

```
cd research/ml_fusion
python extract.py          # 64.171 phiên -> backups/ml_fusion/sessions.pkl (236 cột, không IP/mã phiên/mã thiết bị/hash)
python rescore_mouse.py    # chấm lại BiLSTM + XGBoost chuột cho MỌI phiên (bỏ rò rỉ), trọng số core_ml/weights
python distill.py          # huấn luyện DATACAT-ML, đánh giá, ablation -> distill_results.json
python stability.py        # 5 hạt giống + ánh xạ ba kết luận -> stability_results.json
python fusion.py           # (kết quả âm) weak supervision, mô hình nhãn không giám sát
python train_ml.py         # bản 2: CV theo thời gian (24 cấu hình), ràng buộc đơn điệu, TreeSHAP, 5 hạt giống (~8 phút)
python final_model.py      # mô hình cuối + thẻ mô hình: backups/ml_fusion/datacat_ml_final.json, model_card.json
```

Kiểm tra dữ liệu khớp khóa luận: khoảng 13–25/11 có 41.572 phiên, 74,2 / 18,0 / 7,7 % HUMAN / BOT / NGHI VẤN,
68,6 % có tham chiếu Fingerprint.

## Mô hình

- **Đặc trưng (223):** số đo thô của bốn phương pháp — (1) chữ ký tự động hóa: 52; (2) mâu thuẫn đặc tả, môi
  trường, vân tay: 50; (3) sự sống: chạm, cảm biến, cơ chế chuột, hiện diện: 91; (4) mô hình chuột: điểm BiLSTM và
  XGBoost chấm lại trên mọi phiên + 20 thống kê chuột: 30.
- **Nhãn huấn luyện (chưng cất):** kết luận *có bằng chứng* của chính sách luật (BOT, hoặc HUMAN không do lớp xếp
  loại), chỉ các phiên **trước khi hoàn thiện bộ luật** (35.117 phiên, 55 % BOT). Fingerprint **không** dùng để
  huấn luyện; tập có nhãn đúng (62 người, 33 bot) **không** dùng để huấn luyện hay chọn ngưỡng.
- **Mô hình:** XGBoost 300 cây, độ sâu 6, lr 0,05 (giống mô hình chuột hiện có). Ba kết luận với ngưỡng đặt trước:
  BOT ≥ 0,9; NGHI VẤN 0,5–0,9; HUMAN < 0,5.

## Hai lỗi đã phát hiện và sửa

1. **Mô hình nhãn không giám sát (weak supervision) không ổn định** (`fusion.py`): các luật cùng chiều hầu như
   không giao nhau nên độ chính xác của từng luật không xác định được; Dawid–Skene học sai dấu, mô hình kiểu Snorkel
   dồn độ chính xác về biên và kết quả lật khi đổi tỷ lệ tiên nghiệm (0,5 → 0,3). Ghi nhận là kết quả âm.
2. **Rò rỉ nhãn qua mô hình chuột:** điểm chuột lưu trong cơ sở dữ liệu chỉ có khi luật chưa kết luận (thiếu ở
   99,8 % phiên BOT đủ dữ liệu, 0 % phiên HUMAN), nên "điểm trống" làm lộ kết luận. Sửa bằng cách chấm lại mô hình
   chuột trên mọi phiên từ quỹ đạo đã lưu (`rescore_mouse.py`).

## Kết quả (sau khi sửa)

Giai đoạn kiểm chứng 20–25/11 (sau khi hoàn thiện bộ luật), so với mọi cờ Fingerprint, ngưỡng 0,5:

| | Precision | Recall | F1 | κ |
|---|---|---|---|---|
| Chính sách luật (DATACAT) | 88,7 | 75,4 | 81,5 | 0,785 |
| DATACAT-ML (5 hạt giống) | 87,9 ± 0,2 | 90,1 ± 1,7 | 89,0 ± 0,9 | 0,87 ± 0,01 |

Ba kết luận trên khoảng 13–25/11 (hạt giống 42):

| | HUMAN (gắn cờ) | NGHI VẤN (gắn cờ) | BOT (gắn cờ) |
|---|---|---|---|
| Chính sách luật | 74,3 % (1,0 %) | 7,7 % (52,6 %) | 18,0 % (87,5 %) |
| DATACAT-ML | 77,5 % (2,4 %) | 0,4 % (88,4 %) | 22,1 % (80,8 %) |

- **Tập có nhãn đúng:** người thật đã biết: 0/62 bị BOT ở ngưỡng 0,9; nhưng ở 4/5 hạt giống có 1 người vượt 0,5
  (điểm cao nhất 0,60 ± 0,08), tức thành NGHI VẤN. Bot có nhãn: 30/33 ≥ 0,5 (luật: 28/33 BOT).
- **Ở 15.566 phiên luật không kết luận được** (NGHI VẤN hoặc lớp xếp loại): điểm < 0,1 thì Fingerprint gắn cờ 3,0 %;
  điểm ≥ 0,9 thì 55,7 % (1.713 phiên). Đây là phần giá trị thêm của mô hình.
- **Đóng góp theo phương pháp** (tỷ lệ độ lợi): đặc tả 86 %, sự sống 13,6 %, chữ ký 0,4 %, mô hình chuột 0 %.
  Bỏ phương pháp đặc tả: F1 85,4 → 57,8, 11 người thật đã biết vượt 0,5. Bỏ mô hình chuột: không đổi.
- **Chỉ số thô** (bỏ hết mã luật, 166 đặc trưng): F1 kiểm chứng 86,0, gần bằng bản đầy đủ → mô hình học được từ
  số đo thô, không chỉ chép mã luật.

## Cách đọc trung thực

- Mô hình học từ kết luận của luật, nên trên các phiên luật đã kết luận nó gần như trùng luật (99,9 %); phần khác
  biệt nằm ở các phiên luật không kết luận. Nó **quyết đoán hơn**: NGHI VẤN giảm từ 7,7 % xuống 0,4 %, đổi lại HUMAN
  bị gắn cờ 2,4 % so với 1,0 % và BOT bị gắn cờ 80,8 % so với 87,5 %.
- Fingerprint vẫn chỉ là tham chiếu, không phải nhãn đúng; giai đoạn kiểm chứng chủ yếu là điện thoại.
- Mô hình chuột không đóng góp gì cho mô hình hợp nhất, nhất quán với kết quả của khóa luận.

## Bản 2 (mô hình cuối, `train_ml.py` + `final_model.py`)

- **Chọn siêu tham số** bằng kiểm định chéo theo thời gian (rolling-origin theo ngày, 7 lượt, 24 cấu hình), đích là
  kết luận có bằng chứng của ngày kế tiếp: độ sâu 4, lr 0,1, 300 cây.
- **Ràng buộc đơn điệu** (65 đặc trưng bằng chứng bot chỉ được làm tăng P) bị **loại**: precision kiểm chứng 83,2 %,
  trung bình 3,8/62 người thật đã biết vượt 0,5. Lý do: ép mỗi mâu thuẫn luôn làm tăng xác suất ở mọi ngữ cảnh mâu
  thuẫn với nguyên tắc "một mâu thuẫn chỉ chặn HUMAN", khi điện thoại có chạm thật vẫn có thể mang một mâu thuẫn.
- **Mô hình cuối (không ràng buộc), 5 hạt giống, giai đoạn kiểm chứng, so với mọi cờ Fingerprint:**
  P 88,1 ± 0,1, R 91,2 ± 0,1, **F1 89,6 ± 0,1**, κ 0,877 (luật: 88,7 / 75,4 / 81,5 / 0,785).
  Người thật đã biết: **0/62 ≥ 0,5 ở cả 5 hạt giống** (điểm cao nhất 0,37 ± 0,07) → qua cổng phát hành. Bot có nhãn: 30/33.
- **Giải thích TreeSHAP** (khoảng 13–25/11): với kết luận BOT, đặc tả 61,4 %, sự sống 32,4 %, chữ ký 5,2 %, mô hình
  chuột 1,0 %; phương pháp đóng góp lớn nhất của từng kết luận BOT: đặc tả 64,6 %, sự sống 35,3 %. Đặc trưng hàng
  đầu: số mâu thuẫn, số nhóm môi trường, mã băm âm thanh mới, cảm biến giả lập, số font, góc nghiêng máy.

## Bộ đánh giá đầy đủ (`evaluate_suite.py`) và tích hợp chế độ bóng

**So sánh mô hình** (giai đoạn kiểm chứng, mọi cờ Fingerprint, cùng dữ liệu và quy trình):

| Mô hình | P | R | F1 | κ | Người thật ≥ 0,5 | Bot ≥ 0,5 | ms/phiên (đơn) |
|---|---|---|---|---|---|---|---|
| Hồi quy logistic | 86,6 | 91,5 | 89,0 | 0,870 | 1 (max 0,88) | 31 | 1,65 |
| Random Forest | 36,7 | 84,4 | 51,1 | 0,381 | 8 | 25 | 37,95 |
| HistGradientBoosting | 87,7 | 92,0 | 89,8 | 0,879 | 1 (max 0,51) | 30 | 5,23 |
| MLP | 84,6 | 87,2 | 85,9 | 0,833 | 2 | 25 | 2,25 |
| **XGBoost (DATACAT-ML)** | 88,1 | 91,0 | 89,5 | 0,876 | **0** (max 0,25) | 30 | 6,55 |
| Chính sách luật | | | 81,5 | | 0 BOT | 28 BOT | |

XGBoost được chọn: F1 ngang mô hình tốt nhất và là mô hình duy nhất không có người thật đã biết nào vượt 0,5.

**Ngưỡng conformal (α = 0,01): bị loại.** Tập hiệu chỉnh 18–20/11 chỉ có 222/52 phiên và dữ liệu trôi mạnh;
ngưỡng tính ra (BOT ≥ 0,14) làm 3/62 người thật đã biết thành BOT. Giữ ngưỡng đặt trước 0,9 / 0,5.

**Độ bền** (che bằng chứng của một phương pháp bằng giá trị trung vị của người, trên 7.466 phiên BOT có bằng chứng):
không tấn công 99,9 %; che chữ ký 99,8 %; che mô hình chuột 99,9 %; che sự sống 67,1 %; **che đặc tả 32,3 %**;
che đặc tả + sự sống 0 %. Mô hình phụ thuộc nặng vào phương pháp đặc tả.

**Trôi dữ liệu:** tỷ lệ điện thoại 70,3 % (phát triển) → 99,5 % (kiểm chứng); PSI của điểm 0,98; 8/33 đặc trưng số
có PSI > 0,25. Mô hình vẫn giữ F1 89,5 trên giai đoạn kiểm chứng, nhưng cần theo dõi khi lưu lượng đổi.

**Cây đại diện** độ sâu 4 bắt chước mô hình 98,2 %: nhánh chính là số nhóm môi trường và mã băm âm thanh mới.

**Tích hợp chế độ bóng** (`core_ml/ml_shadow.py`, mô hình `core_ml/shadow/datacat_ml_v2.json`):
- tính trên đúng dạng tài liệu mà `save_detection_result` lưu; lưu ở trường `ml_shadow` của `detection_results`:
  xác suất, đọc ba kết luận, 3 đặc trưng đóng góp lớn nhất (TreeSHAP) và đóng góp theo phương pháp;
- **không đổi kết luận**, không gửi về bộ thu thập; lỗi chỉ để lại dấu lỗi; tắt bằng `ML_SHADOW_ENABLED=0`;
- khớp nghiên cứu: trên 64.171 tài liệu đã lưu, chênh lệch xác suất lớn nhất 0,0 (`parity.py`);
- độ trễ (máy để bàn, 1 luồng): trung vị 2,0 ms (p95 3,7), có dữ liệu chuột 7,4 ms (p95 11,1); nạp mô hình 11 ms.
