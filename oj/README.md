# oj: OJ tối thiểu kiêm nền tảng thí nghiệm chấm điểm công bằng

Triển khai theo `../oj_architecture.md`: P1–P3, rồi trên nhánh `oj-contest` thêm chế độ contest, web/API, sức khoẻ máy chấm
và định tuyến giữa các loại node. Ghi chú trạng thái 11/12 ở đầu tệp đó nêu những điểm đã khác thiết kế.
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

## Chế độ contest và chạy nhiều worker
Profile `contest` (`config/profiles.yaml`): dừng ở test sai đầu tiên (các test còn lại là `SKIPPED`), sandbox giết bài ở 1.1 × TL + 0.2 s (các profile nghiên cứu cho chạy tới 3 × TL + 1 s để đo chi phí thật), không dùng perf, không chạy thread lấy mẫu phần cứng.
```bash
python3 -m oj submit p1 cpp sol.cpp --profile contest
python3 -m oj worker --box 1 --cpu 2 --id w1 &      # mỗi worker một box (và một core); box compile = box + 100
python3 -m oj worker --box 2 --cpu 4 --id w2 &
```
- **Lease:** worker giữ job bằng lease (mặc định 60 s, gia hạn mỗi 20 s từ một thread riêng). Worker chết thì job được worker khác chấm lại; job làm hỏng worker quá `--max-attempts` lần (mặc định 3) bị đánh dấu `error`. Worker mất lease thì kết quả của nó bị bỏ qua.
- **Khoá box:** `data/locks/box-N.lock` (flock). Worker thứ hai trên cùng box bị từ chối ngay khi khởi động.
- Worker bị kill thì tiến trình `isolate --run` con vẫn chạy tới hết giới hạn thời gian (isolate là setuid nên kernel bỏ PDEATHSIG); `--init` đợi tối đa 120 s cho box trống.
- SQLite ở chế độ WAL: lệnh đọc (`status`, web sau này) không chặn worker.

## Kỳ thi (ICPC)
Lớp kỳ thi nằm trong `oj/contest/`: `service.py` (mọi quy tắc; CLI và web gọi vào đây), `scoreboard.py` (bảng xếp hạng là hàm thuần của các bài nộp), `auth.py` (mật khẩu scrypt).
```bash
echo "mat-khau-dai" | python3 -m oj user add an --password-stdin       # --admin cho ban tổ chức
python3 -m oj contest create demo --title "Demo" --start 2026-12-10T08:00 --duration 5h --freeze 1h \
    --problems A=p1,B=p2,C=p3 [--languages cpp,py] [--interval 10] [--max-source-kb 64] [--open]
python3 -m oj contest register demo an binh
python3 -m oj contest submit demo an A cpp sol.cpp
python3 -m oj contest subs demo [--user an]
python3 -m oj contest scoreboard demo [--admin]          # công khai: phần đóng băng hiện là "?"
python3 -m oj contest rejudge demo [--label A] [--submission ID] [--only-errors]
python3 -m oj contest finalize demo                      # sau giờ thi: công bố kết quả bị đóng băng
python3 -m oj contest whatif demo median_of_k:k=3 [--retl]  # bảng xếp hạng nếu chấm bằng chính sách khác (replay)
```
- **Quy tắc nộp bài:** chỉ trong giờ thi; phải đăng ký (hoặc `--open`); nhãn bài và ngôn ngữ hợp lệ; mã nguồn ≤ `max_source_kb`; mỗi người cách nhau ≥ `--interval` s (lỗi `rate_limited` kèm thời gian chờ). Admin nộp thử lúc nào cũng được và không bị xếp hạng. Lỗi trả về có `code` cố định để API dùng.
- **Bảng xếp hạng:** giải bài ở lần AC đầu tiên; penalty = phút AC + 20 phút × số lần bị từ chối trước đó; CE và bài đang chấm không tính; sau AC bỏ qua. Xếp theo số bài, penalty, phút AC cuối; bằng nhau thì cùng hạng; `*` = giải đầu tiên.
- **Kết quả = verdict của job mới nhất** của bài nộp: chấm lại tạo job mới, không sửa lần chạy nào. Lỗi của máy chấm hiện là PENDING (không phạt) cho tới khi chấm lại.
- **Hàng đợi:** ưu tiên bài nộp trong giờ thi (10) > chấm lại (5) > thí nghiệm (0); trong cùng mức ưu tiên, xoay vòng theo người dùng (mỗi người được chấm bài thứ nhất trước khi ai được chấm bài thứ hai).
- Mã nguồn lưu theo hash (`data/sources/`); mỗi lần nộp có id riêng kể cả khi hai người nộp mã giống nhau.
- **What-if:** `contest whatif` chấm lại mọi bài nộp bằng chính sách khác **từ các lần chạy đã ghi** (không chạy lại), in bảng xếp hạng mới, các bài đổi kết quả và thay đổi thứ hạng. Bài cần thêm lần chạy hoặc test chưa từng chạy (do dừng ở test sai đầu tiên) hiện là PENDING. Mặc định dùng TL đã ghi lúc chấm; `--retl` dùng TL hiện hành (sau `oj limits`).

**Contest demo dựng sẵn** (ba đội, chín bài nộp pilot, chấm thật bằng isolate, rồi chạy lại dưới các luật khác). Đặt DB trên ext4/btrfs, không đặt trên ntfs3:

```bash
OJ_DB=~/oj-demo.sqlite .venv/bin/python scripts/demo_contest.py setup
OJ_DB=~/oj-demo.sqlite .venv/bin/python -m oj worker --once --no-canary
OJ_DB=~/oj-demo.sqlite .venv/bin/python scripts/demo_contest.py show   # bảng điểm, limits, các kịch bản what-if
```

## Giới hạn thời gian theo (bài, ngôn ngữ)
```bash
python3 -m oj limits compute p1 [--reps 5] [--mult 2] [--margin 0.1] [--dry-run]   # từ problems/p1/refs/<lang>/{pass,tle}/*
python3 -m oj limits show [p1]        # TL mỗi (bài, ngôn ngữ) đang dùng và nguồn của nó
python3 -m oj limits set p1 java 1500 ; python3 -m oj limits clear p1 [java]
```
- Thứ tự ưu tiên: bảng `lang_limits` > `limits:` trong `problem.yaml` > TL của bài × `tl_mult` của ngôn ngữ (chỉ với profile có `tl_lang_fallback`, tức `contest`) > TL của bài (profile nghiên cứu, như trước). Trước đây chính sách `cpu_fixed` của kỳ thi dùng **cùng TL cho mọi ngôn ngữ** (`tl_mult` chỉ nới sandbox).
- `compute`: mỗi lời giải tham chiếu chạy `--reps` lần trên mọi test với profile chấm; chi phí = median CPU ở test chậm nhất. TL = lời giải đúng chậm nhất × `mult`, nhưng ≥ ×(1 + margin) và ≤ lời giải TLE nhanh nhất / (1 + margin); không tách được thì ưu tiên lời giải đúng và cảnh báo. TL lưu theo đơn vị worker tham chiếu (chia cho hệ số TL của worker đo). Các lần chạy được lưu như một thí nghiệm `limits-<bài>-<thời điểm>`.
- Mỗi lần chạy ghi `node_id` (`host:boxN`) và TL đã dùng (`extra.tl_ms`, `tl_source`), để so sánh giữa các node và replay đúng ngưỡng.
- Môi trường chạy tất định hơn: `PYTHONHASHSEED=0` trong box; Java `-Xms = -Xmx`, `-XX:+UseSerialGC`, `-XX:-UsePerfData` (chưa bật chỉ-C1 vì làm chậm vòng lặp nóng).
- **Heap Java:** đỉnh bộ nhớ cgroup của JVM đi theo heap được cấp, không theo dữ liệu sống (đo 11/12 trong isolate: chương trình tạo rác, dữ liệu sống ~0,3 MB, đỉnh 226 MB với heap 768 MB, 139 MB với 448 MB, 70 MB với 192 MB). Profile nghiên cứu giữ heap cố định 768 MB như mọi thí nghiệm (`heap_mb`). Profile `contest` và `contest_turbo` (`heap_from_ml`) cấp heap = giới hạn bộ nhớ − `heap_reserve_mb` (64 MB). Chương trình hết heap (`java.lang.OutOfMemoryError`) bị **MLE**, không phải RE.

## Web và API
```bash
python3 -m venv .venv && .venv/bin/pip install -e '.[web,test]'
.venv/bin/python -m oj web --host 127.0.0.1 --port 8000      # trang thi; tài liệu API tự sinh: /docs
.venv/bin/python -m oj worker --box 1 --cpu 2 &               # tiến trình web không chạy bài nộp
```
- **Trang:** danh sách kỳ thi, trang kỳ thi (đồng hồ, đề, nộp bài bằng tệp hoặc dán mã), đề bài (`problems/<id>/statement.md`), bài nộp của mình (tự tải lại khi còn PENDING), chi tiết bài nộp (log biên dịch chỉ cho người nộp), bảng xếp hạng cập nhật trực tiếp (SSE), trang quản trị (hàng đợi, độ trễ p50/p95, worker, chấm lại, finalize).
- **API JSON** `/api/...`: `login`, `logout`, `me`, `contests`, `contests/{id}`, `.../problems/{label}`, `.../register`, `.../submissions` (POST/GET), `submissions/{id}`, `.../scoreboard` (`?full=true` cho admin), `.../scoreboard/stream` (SSE), `.../rejudge`, `.../finalize`, `queue`; `/healthz`. Lỗi theo quy tắc trả `{"error": code}` với mã HTTP tương ứng (429 kèm `Retry-After`).
- **Phiên đăng nhập:** token ngẫu nhiên, DB chỉ lưu SHA-256; trình duyệt dùng cookie HttpOnly + SameSite=Lax (đặt `OJ_COOKIE_SECURE=1` sau HTTPS), client API dùng `Authorization: Bearer`. Yêu cầu ghi bằng cookie phải có Origin/Referer cùng host (chống CSRF).
- **Bảo vệ khác:** CSP không cho script/style nội tuyến (template tự escape), `nosniff`, chống nhúng khung; request > 512 KB bị từ chối; đăng nhập sai quá 5 lần/5 phút theo tên hoặc IP bị chặn tạm (bộ nhớ trong một tiến trình); đề bài chỉ hiện khi kỳ thi bắt đầu; người dùng chỉ thấy bài nộp của mình.
- **Hiệu năng:** bảng xếp hạng được cache theo phiên bản (số bài nộp, job mới nhất, thời điểm xong): N người xem chỉ tốn một truy vấn nhỏ mỗi giây và một lần tính lại mỗi khi có kết quả mới; SSE thay cho việc trình duyệt hỏi liên tục.

## Triển khai: PostgreSQL, Docker Compose, worker systemd
- **CSDL:** `OJ_DB` (hoặc `--db`) là đường dẫn SQLite hoặc URL `postgresql://...`. Cùng một mã SQL: `oj/store/pg.py` bọc psycopg theo giao diện sqlite3 và dịch phần riêng của SQLite (`?`, `IS ?`, `INSERT OR IGNORE/REPLACE`, `lastrowid`); schema PostgreSQL sinh từ `schema.sql` (identity, DOUBLE PRECISION, trigger plpgsql giữ `runs` chỉ-thêm). Worker lấy job bằng `FOR UPDATE SKIP LOCKED`; web dùng pool kết nối (`OJ_PG_POOL`, mặc định 40/tiến trình). Cài: `.venv/bin/pip install -e '.[pg]'`.
- **Nhiều máy:** mã nguồn bài nộp lưu trong bảng `sources`, worker ở máy khác tự lấy về `data/sources/`; test lấy từ thư mục `problems/` của chính worker (mỗi máy chấm cần một bản `problems/` giống nhau).
- **SQLite chỉ dùng cho một máy và đặt trên filesystem Linux** (ext4/btrfs): trên ntfs3 (`/mnt/sharedpartition`) chế độ WAL báo `disk I/O error` khi nhiều tiến trình ghi (đo được khi thử tải).
- **Compose** (`deploy/`): Postgres + web (`--profile https` thêm Caddy, HTTPS tự động). Container web chạy user thường, read-only, bỏ mọi capability. Worker **không** chạy trong container (isolate cần cgroup v2 và binary setuid trên host): `deploy/oj-worker@.service`, mỗi box một instance.
```bash
cp deploy/env.example deploy/.env            # đặt OJ_PG_PASSWORD
docker compose -f deploy/compose.yaml up -d  # hoặc podman compose (cần podman.socket)
OJ_DB=postgresql://oj:<pw>@127.0.0.1:5432/oj .venv/bin/python -m oj init
OJ_DB=... .venv/bin/python -m oj worker --box 1 --cpu 2      # hoặc systemctl enable --now oj-worker@1
```
- **Web nhiều tiến trình:** `oj web --workers N` (cache bảng xếp hạng và chặn đăng nhập sai là theo tiến trình). Mỗi tiến trình chỉ xử lý tối đa `OJ_WEB_INFLIGHT` (32) request cùng lúc; phần còn lại chờ trên event loop, quá `OJ_WEB_QUEUE_S` (15 s) thì trả 503 + `Retry-After`.
- **Sao lưu:** `docker compose exec db pg_dump -U oj oj | gzip > oj-$(date +%F).sql.gz` trước và sau kỳ thi.

### Thử tải (`scripts/loadtest.py`)
`setup` tạo N thí sinh và kỳ thi `load`. `run` mô phỏng kỳ thi: cả N đăng nhập cùng lúc, sau đó mỗi người cứ `--poll` giây xem bảng xếp hạng và bài nộp của mình một lần, và nộp bài theo phân phối mũ (`--submit-every`). Kết quả là p50/p95/p99 và lỗi theo từng thao tác. Kết quả đo ngày 04/12 (laptop i5-1240P cắm sạc, profile balanced, VS Code mở; web 2 tiến trình trên host; Postgres trong podman; 300 thí sinh; client 4 tiến trình; dữ liệu ở `oj-lab/load/`):

| tải | SQLite (btrfs) | PostgreSQL |
|---|---|---|
| đăng nhập dồn 300 người | 2,7 s, 0 lỗi | 1,7 s, 0 lỗi |
| poll 5 s (~110 req/s) | bảng xếp hạng p50/p95 6,5/12,7 ms; nộp bài 41/64 ms | 7,8/16,6 ms; 51/67 ms |
| poll 2 s (~290 req/s) | bảng xếp hạng p95/p99 13/68 ms | 35/301 ms (0 lỗi ở cả hai) |
| poll 1 s (đặt ~600 req/s) | **sập**: 51 req/s, p50 8 s, web tốn 371 s CPU | 345 req/s, p50 0,29 s (giới hạn bởi CPU của 2 tiến trình web) |

Chấm (Postgres, 30 bài p1 C++ đúng, đã gồm biên dịch): 1 worker 1,13 bài/s (0,86 s/job); 3 worker (box 1–3, CPU 2/4/6) 2,77 bài/s (1,01 s/job); không job nào bị chấm hai lần.

## Sức khoẻ máy chấm: canary, hiệu chỉnh, chấm lại
Lý do (kết quả đo, `oj_context.md` §11–15): cùng một chương trình chậm 9–15% khi PL1 bật, 10–22% khi có tải trên core khác, khoảng 3× ở profile tiết kiệm điện; một verdict đơn lẻ không cho thấy điều đó.
```bash
python3 -m oj calibrate --box 1 --cpu 2 --reference       # máy/box đặt TL; mỗi worker khác: oj calibrate --box N --cpu M
python3 -m oj worker --box 1 --cpu 2                      # canary lúc khởi động, sau 25 job, và ít nhất mỗi 5 phút
python3 -m oj health                                      # mốc chuẩn, các lần kiểm tra, cách ly, job nghi vấn
python3 -m oj contest borderline demo --margin 0.05       # bài có thời gian trong ±5% TL
python3 -m oj contest rejudge demo --borderline 0.05 --policy adaptive:margin=0.05,max_runs=7
python3 -m oj contest rejudge demo --suspect
```
- **Canary** (`oj/worker/canary_src/`): `compute` (tính toán thuần, nhạy với xung nhịp) và `memory` (truy cập ngẫu nhiên 64 MB, phụ thuộc độ trễ RAM). Chạy trong chính box của worker, so với mốc của worker đó (`host:boxN`). Ngưỡng ±max(5%, 5 × rMAD của mốc). Một canary lệch được chạy lại ngay; lệch hai lần liên tiếp thì worker **tự cách ly**: không nhận job, đánh dấu `suspect` các job nó chấm từ lần kiểm tra tốt gần nhất, ghi sự kiện kèm trạng thái máy (profile điện, sạc, turbo, tải, nhiệt độ), kiểm tra lại mỗi 30 s và tự hoạt động lại khi canary về mức chuẩn.
- **Hiệu chỉnh TL theo worker:** TL × (trung bình nhân của tỉ lệ canary so với worker tham chiếu), kẹp trong [0.4, 2.5] (trước là [0.67, 1.5]; ở node-pe-1 việc kẹp làm tỉ lệ sai tăng từ 0,347 lên 0,445); thời gian chấm thực tế lưu trong `evaluations.tl_s` và `runs.extra.tl_scale`. Có cảnh báo khi hai canary lệch nhau quá 10% hoặc hệ số > 15%: chương trình tính toán và chương trình chờ RAM đổi tốc độ khác nhau giữa các máy (pilot H4), nên cách đúng là dùng máy chấm giống hệt nhau; hệ số chỉ để bù chênh lệch nhỏ. Máy khác loại (nhân P/E): dùng định tuyến (mục sau).
- **Bài sát ngưỡng:** `borderline` dựa trên ngưỡng thực đã áp dụng và các lần chạy đã dùng; nên chấm lại bằng `adaptive` (nhiều lần chạy, dừng theo kiểm định) thay vì chấm thêm một lần.
- **`pl1_rerun`** (máy không tắt được turbo, profile `contest_turbo`, cần MSR qua root hoặc `oj hwd`): TLE xảy ra khi PL1 bật ≥ 50% thời gian → nghỉ 30 s rồi chạy lại một lần, lần sau quyết định. Mô phỏng trên dữ liệu đã ghi của pilot (thăm dò) và ba đợt xác nhận: TLE oan từ 67–83% xuống 3–8%, dưới 2 lần chạy trung bình. Trong mô phỏng, lần chạy lại lấy từ các lần đo sau ≥ 120 s nghỉ (đầu mỗi đoạn). Thời gian chờ 30 s (cỡ τ = 28 s của PL1) **chưa được kiểm chứng**. Worker ngủ ngay trong job nên giữ cả box trong lúc chờ; muốn giữ thông lượng thì nên xếp lại test vào hàng đợi với thời điểm sớm nhất được chạy (chưa làm).
- Thử trên máy (04/12): mốc box 1 = 174 ms / 490 ms (rMAD 0,9%). Chạy 10 vòng lặp bận trên CPU 4–13 → canary ×1,63 → cách ly. Máy chuyển sang chạy pin và profile tự đổi `performance` → `balanced` → canary ×1,98 → cách ly, sự kiện ghi `platform_profile: balanced, ac_online: 0`.

## Nhiều loại node: định tuyến về node tham chiếu
Lý do (`oj_context.md` 15.10–15.14, báo cáo §10): không hệ số đơn nào (canary, theo ngôn ngữ, theo loại tải) chuyển TL đủ chính xác giữa nhân P và nhân E, và một chương trình có thể chạy nhanh tương đối trên node chậm (node-stress-2).
```bash
python3 -m oj worker --box 1 --cpu 2 --node-class P --reference-class P     # node tham chiếu (TL đặt trên loại này)
python3 -m oj worker --box 3 --cpu 12 --node-class E --reference-class P    # node khác loại
```
- **`--route-rule screen` (mặc định):** node khác loại chỉ chốt WA/RE/MLE/OLE/CE; mọi AC và TLE được chấm lại trên node tham chiếu. Job mới cho node tham chiếu (ưu tiên +1, `parent_job` trỏ về job cũ) được thêm **trong cùng giao dịch** với việc kết thúc job cũ: thí sinh thấy PENDING chứ không thấy verdict sơ bộ, và worker đã mất lease không chuyển job lần nữa. Giả định: đầu ra không phụ thuộc tốc độ chạy (chương trình tự đọc đồng hồ là ngoại lệ, chưa xử lý). Với Java, đỉnh bộ nhớ dao động giữa các lần chạy, nên MLE sát giới hạn chốt trên node khác loại có thể không lặp lại trên node tham chiếu.
- `--route-rule margin` (`--route-margin`): dải một phía của các đợt node-pe, **không an toàn** (node-stress-2), chỉ để tái lập các đợt đó; worker in cảnh báo.
- **CE do hết thời gian dịch** (30 s CPU) phụ thuộc tốc độ node: không bao giờ chốt trên node khác loại, và bản dịch đó không được dùng lại (`builds.timed_out`); node tham chiếu dịch lại.
- **Bản dịch dùng chung** qua DB và thư mục build. Bản dịch chỉ được dùng lại khi thư mục và mọi tệp kết quả có trên máy đang chấm (máy khác cùng đường dẫn có thể chỉ còn thư mục rỗng sau một lần dịch lỗi).
- **`--route-defer`** (mặc định 2 s): node khác loại chỉ nhận job mới sau khi job đã chờ chừng đó, để node tham chiếu đang rảnh nhận trước (một AC chấm ở node khác loại phải chấm lại ở node tham chiếu). Job dành cho chính loại node đó và job hết lease được nhận ngay.
- Không có worker tham chiếu nào chạy thì job đã chuyển phải chờ; `oj status` hiện số job đã chuyển theo loại node.

## Bảo mật sandbox
- **Compile trong isolate** (box riêng), có giới hạn bộ nhớ (`compile_mem_kb`: C++ 1 GB, Java 2 GB), số tiến trình, 30 s CPU / 60 s wall, kích thước file 256 MB. `#include "/etc/passwd"` không đọc được file của máy chấm; `#include "/dev/zero"` bị cgroup kill.
- **Không truyền biến môi trường của worker** vào box (bỏ `--full-env`): chỉ có `PATH`, `HOME=/tmp`, `LANG=C.UTF-8`, `PYTHONHASHSEED=0`. Chỉ mount thêm `/etc/alternatives` (chỉ chứa symlink của toolchain) và `/sys` khi bật perf.
- **Giới hạn output** (`ol_kb` trong `problem.yaml`, mặc định 64 MB) bằng `--fsize`; stdout được đọc lại có giới hạn. Vượt giới hạn → verdict **OLE** (nhận cả SIGXFSZ của C++ và lỗi EFBIG của Python, vì CPython bỏ qua SIGXFSZ).
- Mạng: tắt (mặc định của isolate, có test kiểm tra).
- **Worker không cần root:** `oj hwd` là daemon chạy bằng root, chỉ trả lời hai câu hỏi đọc (MSR 0x64F của một CPU, năng lượng RAPL) qua Unix socket (0660, nhóm `oj`). Xem `scripts/oj-hwd.service`. Không có daemon thì sampler bỏ qua các số đo đó.

## Kiểm thử
```bash
python3 -m unittest discover -s tests      # 127 test (chạy bằng .venv/bin/python để có test web); test_isolate.py dùng isolate thật (box 150/151/250/251), tự bỏ qua nếu không có
# cùng bộ test trên PostgreSQL (mỗi test một database mới, xoá khi xong):
podman run -d --name oj-pg-test -e POSTGRES_USER=oj -e POSTGRES_PASSWORD=ojtest -p 127.0.0.1:55432:5432 docker.io/library/postgres:17-alpine
OJ_TEST_PG=postgresql://oj:ojtest@127.0.0.1:55432/oj .venv/bin/python -m unittest discover -s tests
```

## Chính sách (`verdict/policies`)
| tên | quy tắc | tham số chính |
|---|---|---|
| `wall_fixed`, `cpu_fixed` | 1 lần, wall hoặc user+sys ≤ TL | |
| `cpu_lang_mult` | CPU ≤ TL × `tl_mult` của ngôn ngữ (`languages.yaml`) | |
| `virtual_time` | instructions (hoặc cycles) ≤ TL × `rate` | `measure`, `rate` (bắt buộc khi `tl_mode=abs`) |
| `best_of_k`, `median_of_k` | min hoặc median của k lần | `k`, `measure` |
| `pl1_rerun` | 1 lần; TLE khi PL1 bật ≥ `pl1_min` thời gian lấy mẫu thì nghỉ `wait_s` rồi chạy lại một lần, lần sau quyết định | `pl1_min` (0.5), `wait_s` (30), `measure`, `lang_mult` |
| `adaptive` | 1 lần nếu xa ngưỡng (±`margin`); gần ngưỡng thì chạy thêm, dừng khi P(median ≤ ngưỡng) ≥ 1−`eps` hoặc ≤ `eps` (kiểm định dấu, prior đều); hết `max_runs` thì lấy đa số | `margin`, `eps`, `max_runs`, `discard_dirty` (bỏ các lần có PL1 > `pl1_max` hoặc "% running" < 99) |

Mọi chính sách đều nhận `tl_mode=rel, r=...`: ngưỡng = r × median của chính bài đó ở profile tham chiếu (cách mô phỏng bài sát ngưỡng của pilot).

## Replay
Với mỗi (bài nộp, test, profile), các lần chạy được duyệt theo thứ tự đã ghi. Chính sách lấy dần lần chạy cho tới khi ra quyết định; mỗi quyết định là một **trial**, và trial sau bắt đầu từ lần chạy chưa dùng. Vì vậy các trial không chồng lên nhau, và chính sách k lần cho khoảng n/k trial. `analyze` tính ρ = 2p(1−p), tỉ lệ phán sai so với oracle (r < 0.98: phải TLE, r > 1.02: phải AC; dải ±`--band` bị loại), CI bootstrap theo bài nộp (mọi test của một bài nộp được lấy mẫu lại cùng nhau; `summarize` vẫn trả thêm CI theo từng ca), và chênh lệch giữa các ngôn ngữ.

## Chưa làm (theo lộ trình)
- `lang_calibrated` (P5): hệ số theo ngôn ngữ chọn từ dữ liệu. Hệ số node theo loại tải đã bị bác bằng thí nghiệm (node-pe-1), nên giữa các loại node dùng định tuyến thay cho hệ số.
- Oracle ở chế độ `abs` hiện dùng median CPU của profile tham chiếu; quy đổi giữa các cấu hình (§7 của kiến trúc) chưa có.
- `measure/cgroup.py`: chưa cần, vì `cg-mem` lấy từ meta của isolate.
- Phiên bản hoá bài toán (hash của test) để chấm lại tái hiện được, và phân phối `problems/` tới các máy chấm (hiện phải sao chép tay).
- Chặn đăng nhập sai và cache bảng xếp hạng dùng chung giữa các tiến trình/máy web (hiện theo tiến trình).
- Thử tải SSE (hiện mới đo kiểu hỏi định kỳ) và thử tải trên máy cloud thật.
