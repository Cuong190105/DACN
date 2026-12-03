# oj: OJ tối thiểu kiêm nền tảng thí nghiệm chấm điểm công bằng

Triển khai theo `../oj_architecture.md` (giai đoạn P1–P3, cùng phiên bản đầu của `adaptive`).
Python 3.11+, PyYAML, isolate v2, perf. Không cần cài đặt: chạy bằng `python3 -m oj ...` từ thư mục này
(hoặc `pip install -e .` để có lệnh `oj`).

## Nguyên tắc đã hiện thực
- **Tách thực thi, đo đạc và quyết định:** `sandbox/` chỉ chạy, `measure/` chỉ đo, `verdict/` chỉ quyết định.
- **Bảng `runs` chỉ được thêm (append-only)**, có trigger chặn UPDATE và DELETE. Mọi lần chạy đều được lưu cùng số đo thô và trạng thái phần cứng trước, trong và sau khi chạy.
- **Verdict là hàm thuần của các lần chạy**, nên `oj replay` tính lại verdict với chính sách khác mà không phải chạy lại bài.
- **Giới hạn sandbox = 3 × TL (+1 s)**. Ngưỡng TLE do chính sách áp dụng sau.

## Lệnh
```bash
python3 -m oj init                                    # tạo data/oj.sqlite, đăng ký problems/ và languages
python3 -m oj judge p1 cpp sol.cpp                    # nộp và chấm ngay (profile default, cpu_fixed)
python3 -m oj judge p2 py sol.py --policy adaptive:margin=0.15
python3 -m oj submit p1 java Main.java; python3 -m oj worker --once   # qua hàng đợi
python3 -m oj status

# Thí nghiệm (sudo nếu profile đổi no_turbo; sudo cũng bật ghi MSR 0x64F)
scripts/register_pilot.sh
python3 -m oj experiment run experiments/plans/pilot_repeat.yaml --check
sudo -E python3 -m oj experiment run experiments/plans/pilot_repeat.yaml

# Replay và phân tích (dữ liệu pilot 03/12 đã được nạp sẵn: experiment pilot-20261203)
python3 -m oj replay  --experiment pilot-20261203 --policy cpu_fixed --policy median_of_k:k=3 --policy adaptive:margin=0.15
python3 -m oj analyze --experiment pilot-20261203 --profile turbo --tl rel --r 0.95,1.05 --ref-profile turbo \
    --policy cpu_fixed --policy adaptive:margin=0.15 --policy virtual_time:measure=instructions [--cases]
python3 -m unittest discover -s tests
```

## Chính sách (`verdict/policies`)
| tên | quy tắc | tham số chính |
|---|---|---|
| `wall_fixed`, `cpu_fixed` | 1 lần, wall hoặc user+sys ≤ TL | |
| `cpu_lang_mult` | CPU ≤ TL × `tl_mult` của ngôn ngữ (`languages.yaml`) | |
| `virtual_time` | instructions (hoặc cycles) ≤ TL × `rate` | `measure`, `rate` (bắt buộc khi `tl_mode=abs`) |
| `best_of_k`, `median_of_k` | min hoặc median của k lần | `k`, `measure` |
| `adaptive` | 1 lần nếu xa ngưỡng (±`margin`); gần ngưỡng thì chạy thêm, dừng khi P(median ≤ ngưỡng) ≥ 1−`eps` hoặc ≤ `eps` (kiểm định dấu, prior đều); hết `max_runs` thì lấy đa số | `margin`, `eps`, `max_runs`, `discard_dirty` (bỏ các lần có PL1 > `pl1_max` hoặc "% running" < 99) |

Mọi chính sách đều nhận `tl_mode=rel, r=...`: ngưỡng = r × median của chính bài đó ở profile tham chiếu (cách mô phỏng bài sát ngưỡng của pilot).

## Replay
Với mỗi (bài nộp, test, profile), các lần chạy được duyệt theo thứ tự đã ghi. Chính sách lấy dần lần chạy cho tới khi ra quyết định; mỗi quyết định là một **trial**, và trial sau bắt đầu từ lần chạy chưa dùng. Vì vậy các trial không chồng lên nhau, và chính sách k lần cho khoảng n/k trial. `analyze` tính ρ = 2p(1−p), tỉ lệ phán sai so với oracle (r < 0.98: phải TLE, r > 1.02: phải AC; dải ±`--band` bị loại), CI bootstrap theo ca, và chênh lệch giữa các ngôn ngữ.

## Chưa làm (theo lộ trình)
- `lang_calibrated` (P5): hệ số theo ngôn ngữ, hoặc theo loại tải (pilot H4), chọn từ dữ liệu.
- Oracle ở chế độ `abs` hiện dùng median CPU của profile tham chiếu; quy đổi giữa các cấu hình (§7 của kiến trúc) chưa có.
- `measure/cgroup.py`: chưa cần, vì `cg-mem` lấy từ meta của isolate.
- Web/API (P6).
