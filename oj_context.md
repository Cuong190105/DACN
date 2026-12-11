# Ngữ cảnh dự án: Online Judge và chấm điểm công bằng

(Bản hợp nhất 04/12/2026: phần tổng hợp do Claude (claude.ai) cập nhật sau các thảo luận 03–04/12; mục 15 là nhật ký đo đạc và triển khai do Claude Code ghi trên máy người dùng (commit `e308279`, 03/12), giữ nguyên văn. Đi kèm `oj_architecture.md`.)

(Hợp nhất với nhánh `oj-contest` 04/12/2026, Claude Code: thêm 15.5–15.8 là nhật ký trên nhánh này sau `e308279` (kết quả đợt đánh giá, hai đợt xác nhận T_norm, gia cố hệ thống `oj/` cho contest), giữ nguyên văn, chỉ đổi số mục. Các ghi chú *[nhánh oj-contest]* ở mục 5, 9, 10, 11 đánh dấu chỗ phần tổng hợp đã bị kết quả mới vượt qua.)

## 1. Mục tiêu và ràng buộc
- Môn "dự án công nghệ", cá nhân, 6–8 tuần, sinh viên năm cuối. Cần nguyên mẫu/MVP, có chiều sâu nghiên cứu và điểm mới, không clone hệ thống có sẵn.
- Giáo viên đã chấp nhận đề tài: **xây dựng hệ thống OJ và nghiên cứu cách chấm điểm công bằng**.
- Ngôn ngữ làm việc: tiếng Việt. Người dùng dùng Fedora Linux.
- Ngoài phạm vi: tính hợp lệ của bộ test và chống gian lận (rò rỉ test ẩn). **Không dùng AI để ra verdict hay xếp hạng** (không tất định, dễ bị prompt injection, khó khiếu nại, thiên lệch giữa ngôn ngữ); AI chỉ có thể là công cụ phụ (phản hồi cho người học, hỗ trợ người ra đề).

## 2. Bối cảnh và luật chấm đã chốt (04/12)
- **Bối cảnh mục tiêu: OJ cho contest online, có thể triển khai trên cloud / hạ tầng phân tán, node không đồng nhất, nhiều ngôn ngữ (C++, Java, Python; Go tùy chọn).** Ví dụ thực tế của người dùng: nộp LeetCode lần đầu TLE, lần sau AC sát giới hạn.
- **Luật xếp hạng: giữ luật ICPC.** Mỗi bài AC/không AC (phải qua mọi test); xếp theo số bài giải, rồi tổng thời gian phạt (phút đến lúc AC + 20 phút cho mỗi lần nộp bị từ chối trước đó); đồng hạng nếu trùng hết. **Không dùng thời gian thực thi để chấm điểm hay xếp hạng.** Thời gian chỉ quan trọng tại ngưỡng giới hạn; một TLE oan ở ICPC tốn 20 phút phạt.

## 3. Định nghĩa "công bằng" (hai tầng)
1. **Tầng đo lường (nhất quán):** cùng một bài nộp phải nhận cùng verdict dù chạy lúc nào, sau bài nào, trên **node nào**. Chỉ số: ρ = 2p(1−p) với p = xác suất một lần chạy vượt TL (định nghĩa đã dùng trong pilot, mục 15.2); độ rộng dải bất ổn W90; tỉ lệ đảo verdict giữa các node.
2. **Tầng quy chuẩn (đối xử bình đẳng):** giả sử đo hoàn hảo, trong **mỗi ngôn ngữ** lời giải đúng độ phức tạp phải qua và lời giải sai độ phức tạp phải trượt; tỉ lệ phán sai (TLE oan / lọt) xấp xỉ nhau giữa các ngôn ngữ. Giới hạn đặt theo cặp (bài, ngôn ngữ) từ lời giải tham chiếu, không quy đổi đơn vị giữa các ngôn ngữ. **Pilot H4 cho thấy hệ số theo ngôn ngữ không đủ: phải tính cả loại tải** (tính toán / chờ RAM / kernel), và loại tải phụ thuộc cả kích thước test.
- Hai tầng cộng dồn (ví dụ Python vừa nhiễu hơn vừa sát giới hạn hơn).
- Warm process pool / COW (ý tưởng cũ) chỉ là **một yếu tố nhiễu** trong bảng độ nhạy.

## 4. Hiện trạng các hệ thống lớn (đã tra cứu 04/12)
- **IOI:** CMS + isolate (namespace + cgroup). Máy chấm tắt Turbo Boost, Hyper-Threading, CPU scaling; IOI 2022 dành cả socket cho bài chạy (AWS c5.metal); IOI 2025 chấm trên i9-13900H (CPU lai, không thấy nói cách xử lý E-core). Chủ yếu C++.
- **ICPC:** DOMjudge (judgehost tách riêng, runguard + cgroup, cpuset ghim mỗi judgedaemon vào một lõi). Nhiều ngôn ngữ (C, C++, Java, Kotlin, Python). Hệ thống chính thức ở World Finals từng năm chưa xác minh.
- **POI (virtual time):** Dietrich & Kostka, *Olympiads in Informatics* 19 (2025) 27–33. Đếm retired instructions bằng perf, chỉ user mode, sau execve (sio2jail, trước đó oitimetool); quy đổi bằng chương trình tham chiếu chạy 1 s; vẫn cần giới hạn thời gian thật. POI dùng từ 2011/12 cho cả ba vòng, sio2jail từ 2018. Tương quan > 0.998 với thời gian thật (bài C++ năm 2008). Không áp dụng cho AMPPZ (kiểu ICPC) và Potyczki Algorytmiczne. Bài báo không bàn Python/Java, đa luồng; thừa nhận coi mọi truy cập bộ nhớ như nhau là "khác xa thực tế". POI nay nhận C++ hoặc Python (chưa rõ cách chấm Python).
- **Vì sao IOI/ICPC không dùng virtual time (suy luận, chưa kiểm chứng):** nhiều ngôn ngữ; cấu hình phần cứng kiểu IOI đã đủ tốt; cần bộ đếm phần cứng (khó trên VM/cloud/container, CPU lai chia PMU); isolate không có sẵn tính năng đếm lệnh; thí sinh quen đo thời gian; cache/kernel bị bỏ qua làm đổi lời giải nào qua; quán tính tổ chức.

## 5. Đóng góp đề xuất — **đã chốt (C) + (D) (04/12)**
Khung đánh giá: định nghĩa công bằng hai tầng (mục 3, tài liệu ở 15.9). (B) được báo cáo như kết quả âm có kiểm định: T_norm tốt hơn cycles nhưng không thay được việc chấm ở xung nhịp cố định. (A) ngoài phạm vi.
Câu đóng góp: *Các hệ thống hiện nay giảm nhiễu bằng cố định phần cứng (IOI) hoặc đếm lệnh máy (POI), nhưng chỉ được kiểm chứng cho C++ trên phần cứng kiểm soát. Đề tài đánh giá chúng trên nhiều ngôn ngữ, trên hạ tầng không đồng nhất và trước chương trình đối kháng; đề xuất thước đo tất định/chuẩn hoá theo ngôn ngữ và loại tải, hiệu chỉnh theo node và quy trình chấm lại có đảm bảo; so sánh trên cùng dữ liệu bằng replay.*
- **(A) Đánh giá virtual time đa ngôn ngữ + chương trình đối kháng:** bộ "tấn công" (phá cache, đẩy việc vào kernel, dồn việc vào builtin Python, SIMD) cho từng ngôn ngữ; đo khoảng cách số đếm với thời gian thật.
- **(B) Thước đo tất định / chuẩn hoá theo ngôn ngữ và loại tải:**
  - Ứng viên đã có từ pilot: **T_norm** (thời gian chuẩn hoá theo xung nhịp, dùng `stalls_l3`; mục 15.3) — sửa điểm yếu của cycles với chương trình chờ RAM. Giả thuyết H4', H6 đã đăng ký trước. *[nhánh oj-contest]* Đã kiểm định qua đợt đánh giá và hai đợt xác nhận (T_norm2, T_norm3; 15.5–15.7): cải thiện rõ so với cycles với tải chờ RAM, nhưng không đạt tiêu chí bất biến B/N < 5% ở ≥ 90% cặp và không thay được chấm ở xung nhịp cố định; người dùng quyết định dừng ở T_norm3.
  - Theo ngôn ngữ: C++ lệnh máy; Python số bytecode (`sys.monitoring`) ± tính phí builtin (lưu ý: pilot cho thấy bài Python chạy chủ yếu trong mã C có CV instructions chỉ ~0.17%, bài có vòng lặp thuần Python ~1%); Java lệnh máy với JVM tất định (C1, SerialGC, heap cố định `-Xms/-Xmx`) — pilot: instructions của Java còn tệ hơn cycles; Go lệnh máy với `GOMAXPROCS=1`, `GOGC` cố định.
  - Thước đo lai: lệnh + load/store (tất định) + công việc kernel. Đánh giá trên hai trục: độ tất định (CV, W90) và độ trung thực (tương quan thời gian thật, chống bộ (A)) → biểu đồ Pareto.
- **(C) Hiệu chỉnh và chấm lại có đảm bảo:** giới hạn theo (bài, ngôn ngữ, loại tải) tối đa hóa khoảng cách nhóm nên qua / nên trượt có tính nhiễu; chấm lại thích ứng (kiểm định tuần tự) khi sát ngưỡng, **trên node khác**; **chấm lại khi MSR báo PL1** (mô phỏng pilot: TLE oan ở r = 1.05 từ 83% xuống 5.6%, 1.81 lần chạy; *[nhánh oj-contest]* lặp lại ở đánh giá H8 75.4% → 8.4%, xác nhận C5 66.9% → 2.9%, D4 68.3% → 3.7%; đã hiện thực policy `pl1_rerun`, 15.8); so với "tắt turbo + 1 lần" (pilot: tỉ lệ sai thấp hơn 3 lần so với turbo + median 5, chi phí 41%).
- **(D) Nhất quán trên hạ tầng không đồng nhất:** hiệu chỉnh từng node bằng bộ known-answer (hệ số tốc độ **theo loại tải**, vì mức chậm khi đổi xung nhịp khác nhau theo loại tải: C++ tính toán 2.59×, java_alloc 1.75–1.79×), canary chạy xen kẽ, cách ly node ồn, phát hiện node lệch bằng thống kê; so sánh: không hiệu chỉnh / hiệu chỉnh theo node / thước đo độc lập phần cứng + chấm lại thích ứng.
- Các nhận định "chưa ai làm" **chưa qua tra cứu tài liệu đầy đủ**; cần tra trước khi đưa vào đề cương (đặc biệt: T_norm/chuẩn hoá theo stall, đánh giá đối kháng thước đo đếm lệnh, chấm lại tuần tự, hiệu chỉnh node trong OJ).

## 6. Vấn đề của cloud / phân tán (cần đo hoặc mô phỏng)
Hàng xóm ồn (chung L3, băng thông bộ nhớ, vCPU là một luồng SMT); CPU steal time; không kiểm soát turbo, máy burstable bị bóp; node khác thế hệ CPU; CFS quota trong Kubernetes gây gai wall time (nặng với JVM); isolate cần privileged trong container; nhiều VM không cho perf; tải dồn đầu/cuối contest; node lạnh khi autoscale.
- **Liên hệ với dữ liệu đã có:** nhiễu chéo PL1 (bài chạy trước tiêu thụ công suất làm bài sau chậm 5–15%, khác nhau theo ngôn ngữ; mục 15.1) là phiên bản trên một máy của "hàng xóm ồn"; tỉ lệ thời gian giữa các ngôn ngữ đổi theo cấu hình xung nhịp (Java/C++ 1.02 → 0.69) là phiên bản của "node khác cấu hình".
- **Mô phỏng trên máy người dùng:** P-core so với E-core = hai loại node; turbo bật/tắt = node khác xung nhịp; tải nền trên CPU 3 (SMT sibling) hoặc chương trình phá cache song song = hàng xóm ồn; `cpu.max` trong cgroup = throttling kiểu container; tải công suất cao chạy trước = nhiễu chéo PL1. Steal time khó mô phỏng (nêu trong báo cáo hoặc thử VM miễn phí).

## 7. Môi trường đo của người dùng
- Fedora 44, kernel 7.3.6, bare metal, Intel i5-1240P (lai: P-core CPU 0–7, cặp SMT (0,1),(2,3),(4,5),(6,7), tối đa 4.4 GHz; E-core CPU 8–15, tối đa 3.3 GHz). **PL1 = 15 W (τ = 28 s), PL2 = 43 W.**
- cgroup v2, SELinux bật, power profile "performance", SMT bật, turbo bật mặc định, governor powersave (intel_pstate), THP madvise, KSM tắt, ASLR=2. Secure Boot lockdown `integrity`: đọc được MSR, không ghi được.
- Python 3.14.x, g++ 16.2, Java, Go chưa cài. **isolate 2.7**, config `/usr/local/etc/isolate`: `box0.cpus=0, box1.cpus=2, box2.cpus=4, box3.cpus=6`; box 9 không ghim. perf dùng `--cputype core` (PMU `cpu_core`), chạy **bên trong** box (cần `--dir=/sys`); turbostat từ `kernel-tools`.
- **Thư mục thật: `/mnt/sharedpartition/Project/DACN/`** (repo GitHub `Cuong190105/DACN`): `oj-lab/known`, `oj-lab/pilot`, `oj-lab/eval`, `oj/`.
- Quy ước: ghim CPU 2 (box 1), để CPU 3 rảnh. **Luôn bật quạt ngoài khi đo** (ghi bằng `--note fan=on`). Đóng ứng dụng nền, đợi nguội trước mỗi đợt.
- Máy người dùng là nguồn số liệu thật; môi trường cloud của Claude chỉ kiểm tra cú pháp/logic.

## 8. Chương trình và bộ bài
- Known-answer (`oj-lab/known`): `sleep1`, `cpuloop` (C++ 400M vòng LCG; kết quả 10265409717194793985; ≈1.6026 tỷ lệnh), `cpuloop.py`, `mem100`, `cpuloop4` (≈6.4026 tỷ lệnh), `ipc_heavy`, Java `CpuLoop`, `AllocHeavy`, Python `alloc.py`.
- Pilot (`oj-lab/pilot`): p1 sàng nguyên tố, p2 đọc + sắp xếp, p3 đếm tần suất; 18 bài nộp (3 bài × 3 ngôn ngữ × biến thể A/B). Chi tiết mục 15.2.
- Đánh giá (`oj-lab/eval`): e1 LCS (trong cache), e2 BFS (chờ RAM), e3 tổng tiền tố từng dòng (nhập xuất); 18 bài nộp, 32 cặp. Chi tiết mục 15.3.

## 9. Bảng phát hiện tổng hợp (một máy, sơ bộ; chi tiết và số liệu gốc ở mục 15)

| Yếu tố | Phát hiện | Trạng thái |
|---|---|---|
| Ghim CPU | Không ghim: counter P-core đếm thiếu khi sang E-core; **Java alloc không ghim chậm 1.58 lần**; trong isolate, cpuset của box ghi đè taskset | có dữ liệu |
| Scale của perf | Không `--no-scale` thì instructions phóng đại tới ±5% | đã xử lý |
| perf ngoài isolate | Chỉ đếm isolate (setuid tách bộ đếm); phải chạy perf trong box | đã xử lý |
| Overhead isolate/perf | Không gây chậm đáng kể (A/B xen kẽ) | có dữ liệu |
| Tải nền (trình duyệt, IDE) | Thời gian tăng 10–22%, **khác nhau theo ngôn ngữ** (Python ít hơn) | có dữ liệu, hai đợt không xen kẽ |
| Python chậm khi bật turbo | **Throttle nhiệt cục bộ của core 81–84% thời gian** (Tmax 92°C) dù công suất ~15 W như C++ — sửa giả thuyết "công suất toàn chip" cũ | có dữ liệu (MSR/thermal_throttle) |
| **Nhiễu chéo PL1** | Sau ~40–83 s tải trung bình ≥ 15 W, PL1 giữ công suất, bài sau chậm: C++ +5.4–8.9% (tới +13% trong pilot), Python +14.5%, Java alloc +2.8% (khối) / +15% (pilot). Ghim CPU không loại bỏ được | **kiểm chứng trực tiếp bằng MSR 0x64F** |
| Tắt turbo | Loại bỏ hoàn toàn PL1 (C++ CV 4.08% → 0.01–0.12%); chậm hơn **khác nhau theo loại tải** (C++ 2.59×, Java alloc 1.75–1.79×, Python 2.40×) → tỉ lệ giữa ngôn ngữ đổi theo cấu hình | có dữ liệu |
| Làm mát (quạt) | Không đổi trạng thái ổn định PL1; làm PL1 bật muộn hơn | có dữ liệu, n nhỏ |
| JVM heap theo cgroup | `--cg-mem` làm JVM tự chọn heap nhỏ → java_alloc chậm hơn; phải cố định `-Xms/-Xmx` | có dữ liệu, n=3 |
| JIT Java | instr CV 2.4–2.5% (mặc định); C1-only 0.11%; `-Xint` 0%; pilot: W90 instructions của Java tệ hơn cycles | có dữ liệu |
| CPython (perf) | instr CV 1.4–1.9% với vòng lặp thuần Python; ~0.17% khi chạy chủ yếu trong mã C | có dữ liệu |
| CPython (bytecode) | `sys.monitoring` đếm 11,065,271 bytecode cả 3 lần (vòng lặp 1M); chậm ~5 lần; `a.sort()` gần như không được tính | thử trong môi trường Claude, cần lặp lại trên máy người dùng |
| Virtual time chung tỉ lệ | Tỉ lệ quy đổi từ C++ (~4.3 tỷ lệnh/s) tính Python cpuloop ~5.1 s thay vì 1.1 s | suy ra từ dữ liệu |
| Cycles | Gần như miễn nhiễm PL1 với chương trình tính toán (C++ W90 cycles 2.3% so với CPU 16.9%), không ổn định với chương trình chờ RAM | có dữ liệu |
| Loại tải | Độ nhạy xung nhịp e giải thích shift khi đổi turbo (r = 0.96) và mức chậm do PL1 (r = 0.72); e phụ thuộc kích thước test | có dữ liệu (pilot) |
| Pilot H1–H4 | H1 ủng hộ mạnh; H2 bác một phần; H3 đúng với C++/Java, sai với Python; H4 độ lớn đúng, hướng sai (phụ thuộc loại tải, không phải ngôn ngữ) | xem 15.2 |
| Chương trình rất ngắn (< 50 ms) | Số đếm phần cứng không tin cậy | giới hạn phương pháp |

Phân loại nhiễu: (1) trạng thái phần cứng (xung nhịp, nhiệt cục bộ, **công suất PL1 và nhiễu chéo giữa các bài**, tải nền, P/E-core, node khác nhau); (2) bất định của runtime (JIT, CPython) — không mất khi cố định tần số.

*[nhánh oj-contest]* Bảng trên dừng ở pilot. Bổ sung từ 15.5–15.7: đợt đánh giá ủng hộ H1, H7, H8 (bật turbo làm verdict kém ổn định; tắt turbo + 1 lần tốt hơn bật turbo + median 5; chấm lại theo cờ PL1); H2' (tương quan), H3' (Java), H4', H5 (ổn định/tốc độ), H9 không đạt. MSR 0x613 luôn bằng 0 trên i5-1240P. T_norm3 chỉnh quá tay với tải chờ RAM nhiều lệnh ghi (có thể đếm hai lần chờ bộ đệm ghi và chờ L3). Giãn cách loại bỏ PL1 nhưng để lộ throttle nhiệt.

## 10. Công cụ và hệ thống đã có
- `oj-lab/known/runner.py` (nhiều lần sửa, bản sao lưu `.bak`–`.bak6`): backend direct và isolate đều chạy được; lấy mẫu nhiệt/xung nhịp trong lúc chạy, MSR 0x64F (sudo), `stalls_l3`/`stalls_l2`; lệnh `run`, `summarize`, `blocks`/`blocksum` (khối có kiểm soát, đổi turbo, tự khôi phục), `judge`/`pilotsum` (đoạn B/N/P).
- `oj-lab/pilot/analyze_pilot.py`, `simulate_rejudge.py`.
- **`oj/` — hệ thống OJ (P1–P3 xong, 03/12):** core, lang, sandbox (isolate, direct), measure (perf, meta isolate, hwstate), store (SQLite, `runs` append-only bằng trigger), verdict (wall_fixed, cpu_fixed, cpu_lang_mult, virtual_time, best_of_k, median_of_k, adaptive với `discard_dirty`), worker (hàng đợi bảng jobs), experiments (plan YAML, run theo đoạn đổi turbo, replay, import JSONL), analysis (ρ, tỉ lệ phán sai, CI bootstrap, chênh lệch ngôn ngữ), 18 test đơn vị. `data/oj.sqlite` đã nạp pilot (`pilot-20261203`). Chưa thử: `experiment run` có đoạn đổi turbo (cần sudo).
- *[nhánh oj-contest, 04/12]* `oj/` đã mở rộng thành OJ cho contest (15.8): compile trong isolate, OLE, lease/heartbeat cho job, profile `contest`; lớp kỳ thi ICPC (`oj/contest/`: user, đăng ký, quy tắc nộp, freeze, chấm lại, finalize); web/API FastAPI (`oj/web/`); sức khỏe máy chấm (canary, hiệu chỉnh và hệ số TL theo worker, cách ly, policy `pl1_rerun`); PostgreSQL tùy chọn, Docker Compose, unit systemd cho worker, thử tải. 75 test. Commit `43195a1` → `dd9106a`.
- Bộ đếm bytecode Python mẫu (~20 dòng, `sys.monitoring`, PY_START + INSTRUCTION, `runpy.run_path`) — viết trong môi trường Claude, chưa đưa vào repo.

## 11. Việc cần làm tiếp (theo thứ tự)
1. *[xong, 15.5]* **Chạy đợt đánh giá** (bộ `eval`, BNPPNB, 20 lần mỗi cặp mỗi cấu hình) và kiểm định các giả thuyết đã đăng ký trước H1, H2', H3', H4', H5–H9 (mục 15.3). Không sửa giả thuyết sau khi có dữ liệu.
2. *[xong, 15.9]* Thử `oj experiment run` có đoạn đổi turbo bằng sudo.
3. *[xong: chốt (C) + (D), 04/12]* **Chốt 2–3 đóng góp** (mục 5) và tra cứu tài liệu cho chúng (đặc biệt T_norm, chấm lại theo cờ PL1, hiệu chỉnh node).
4. *[một phần, 15.8: canary, hiệu chỉnh theo worker host:box, hệ số TL, cách ly. **Đã chạy, 15.10:** thí nghiệm node nhân P/E]* Nếu chọn (D): mở rộng `profiles.yaml` thành hồ sơ node (mục 9 của kiến trúc), module `nodes/` (hiệu chỉnh theo loại tải, canary), thí nghiệm mô phỏng node.
5. Nếu chọn (B): thêm policy `tnorm`; collector `bytecode_py`; so sánh bytecode với perf instructions cho Python (CV, khả năng tách nhóm); bản Java C1/SerialGC.
6. `lang_calibrated` theo loại tải (pilot H4); oracle chế độ `abs` quy đổi giữa cấu hình (§7 kiến trúc).
7. Nếu chọn (A): bộ chương trình đối kháng.
8. *[xong bản nháp, 15.9]* Viết định nghĩa công bằng (1–2 trang); chuẩn bị contest giả lập kiểu ICPC cho demo.

## 12. Quy tắc phương pháp
- Xáo trộn, xen kẽ điều kiện; khi cần đổi trạng thái toàn máy (turbo) thì dùng khối có thứ tự cân bằng (ABBA, BNNB, BNPPNB) và đợi nguội trước mỗi khối.
- Ghi cho từng lần chạy: node/profile, nhiệt độ và xung nhịp **trong lúc chạy**, throttle, lý do giới hạn MSR, turbo, "% running", điều kiện làm mát (`--note`); gắn cờ "% running" < 99%.
- Không so sánh số tuyệt đối giữa các đợt khác điều kiện làm mát hoặc tải nền.
- Không dùng một thước đo cho mọi ngôn ngữ khi chưa kiểm chứng; tính đến loại tải.
- Đăng ký giả thuyết trước; tách dữ liệu pilot và đánh giá; bootstrap CI, so sánh cặp. Kết quả phụ thuộc định nghĩa oracle, phải nêu rõ.
- Báo cáo nêu rõ: một máy (node khác nhau là mô phỏng), mẫu nhỏ, giả thuyết chưa kiểm chứng.

## 13. Việc phụ chưa xong
- *[đã trả lời, mục 5 của tài liệu định nghĩa công bằng, 15.9]* Câu hỏi "làm sao kẻ tấn công lấy được test ẩn?".
- *[xong 04/12: Enforcing, `ausearch -m avc,user_avc -ts recent` → `<no matches>`]* Kiểm tra SELinux khi chạy isolate.
- `r_iso30_quiet_thermal.jsonl`: bỏ 16 dòng đầu khi phân tích.
- Có thể thêm thí nghiệm nhỏ: độ phức tạp do AI ước lượng so với độ phức tạp đo bằng nhiều kích thước input (chỉ sau khi xong lõi).

## 14. Hướng dẫn cho Claude Code
- Tiếng Việt, ngắn gọn, nêu rõ cái gì đã đo, cái gì là giả thuyết.
- Lệnh perf/isolate/turbostat/MSR phải chạy trên máy Fedora của người dùng; nhánh cần sudo phải được kiểm tra kỹ trước khi giao chạy.
- Thư mục làm việc `/mnt/sharedpartition/Project/DACN/`. Không tắt SELinux. Khôi phục `no_turbo=0` sau thí nghiệm tắt turbo (runner tự khôi phục). Sao lưu file trước khi sửa lớn.

## 15. Nhật ký đo đạc và triển khai (Claude Code, giữ nguyên văn)

(Chỉ đổi số mục. Tham chiếu "§7 kiến trúc" trong nhật ký nay là §10 của `oj_architecture.md` bản hợp nhất. Các mục 1–10 của bản 02/12 đã được thay bằng phần tổng hợp ở trên. 15.5–15.8 tương ứng phần cuối mục 13 và các mục 14–16 của nhật ký trên nhánh `oj-contest`.)

### 15.1 Cập nhật 02/12/2026: chẩn đoán backend isolate (Claude Code, chạy trên máy người dùng)
- Thư mục làm việc thật: `/mnt/sharedpartition/Project/DACN/oj-lab/known` (không phải `~/oj-lab`). isolate 2.7, config `/usr/local/etc/isolate`: `box0.cpus=0, box1.cpus=2, box2.cpus=4, box3.cpus=6`.
- Ba lỗi của bản cũ (`r_iso_old_box0.jsonl`, 200 lần chạy, không dùng được):
  1. **perf bên ngoài chỉ đếm isolate** (~0.2M lệnh): isolate là setuid root; kernel tách bộ đếm perf của người gọi khi exec setuid (giải thích từ hành vi kernel, chưa kiểm bằng mã nguồn). Sửa: chạy perf **bên trong** box, cần `--dir=/sys` để perf thấy PMU `cpu_core`. Đã kiểm: 100% running, cpuloop ≈1.6026 tỷ lệnh.
  2. **Java exit 127**: box không mount `/etc`, nên `/usr/bin/java → /etc/alternatives/java` bị treo. Sửa: dùng `realpath`.
  3. **Box 0 bị cpuset ép vào CPU 0**: cpuset của cgroup ghi đè taskset bên ngoài, nên "pinned" và "unpinned" thực chất giống nhau. Sửa: pinned dùng box 1 (CPU 2), unpinned dùng box 9 (không có dòng cpus).
- `runner.py` đã sửa (bản cũ: `runner.py.bak`); thêm cột `fail`, `stderr_head`, `iso_time_ms`, `cg_mem_kb`, tham số `--box`/`--box-unpinned`. Chẩn đoán mới `r_iso.jsonl` (3 lần × 5 chương trình × 2 điều kiện): 0 lỗi, đầu ra đúng, pinned có 0 lần "% running" thấp.
- **Phát hiện mới (yếu tố nhiễu theo ngôn ngữ):** `--cg-mem` làm JVM tự chọn heap theo giới hạn cgroup. Với cg-mem 2 GB: InitialHeap 32 MB, MaxHeap 490 MB (ngoài sandbox: 246 MB / 3.9 GB). java_alloc: ≈440–470 ms (cg-mem 2 GB) so với ≈350 ms (8 GB), ≈310 ms (`-Xms256m -Xmx4g`), ≈330 ms (direct). n=3 mỗi ô, sơ bộ. C++ không bị ảnh hưởng. Hệ quả: giới hạn bộ nhớ của bài ảnh hưởng tới thời gian của Java, cần cố định `-Xms/-Xmx` hoặc báo cáo như một dòng trong bảng độ nhạy.
- Chưa giải thích: C++ cpuloop trong isolate có eff ≈3.75 GHz (direct trước đó 4.3 GHz). Có thể do trạng thái nhiệt/tải nền lúc chạy; cần so sánh xen kẽ direct và isolate trong cùng một đợt.
- **Đợt isolate 30 lần** (`r_iso30.jsonl`, seed 2, cả pinned và unpinned, 300 lần chạy): 0 lỗi, mỗi chương trình chỉ có một hash đầu ra. Khi ghim: "% running" thấp 0 lần, CV instructions 0.00% (C++), 0.18% (java_cpuloop), 0.99% (Python), 2.39% (java_alloc). Khi không ghim: "% running" thấp ở 9–30/30 lần (java_alloc 30/30). Thời gian khi ghim có CV khoảng 5–6% và eff khoảng 3.57 GHz, cao hơn hẳn so với direct trước đó (CV 1.3%, khoảng 4.08 GHz).
- **A/B xen kẽ cùng đợt** (cpuloop, mỗi điều kiện 12 lần): direct 436 ms, 3.68 GHz, CV 8.4%; isolate có perf 423 ms, 3.79 GHz, CV 3.4%; isolate không perf 419 ms, CV 6.0%. Kết luận: **isolate và perf-trong-box không gây chậm đáng kể**. Độ chậm và dao động đến từ trạng thái máy lúc đo (Firefox, VS Code và Claude Code đang chạy, load average khoảng 1.7). Nhiệt độ không giải thích được (giảm từ 84 xuống 71°C trong đợt chạy mà eff vẫn thấp). Muốn có số liệu chính thức cần đóng ứng dụng nền rồi đo lại.
- **Đợt isolate khi máy rảnh** (`r_iso30_quiet.jsonl`, seed 3, 03/12 00:12; load 0.03 lúc bắt đầu, đã đợi nhiệt độ dưới 60°C, đóng Firefox và VS Code): 0 lỗi, mỗi chương trình một hash đầu ra. C++ cpuloop ghim: 366 ms, 4.32 GHz, CV cycles 0.00%, đạt mức direct tốt nhất trước đây. So với đợt máy bận (`r_iso30.jsonl`), median `iso_time` giảm theo tỉ lệ máy rảnh/máy bận (95% CI bootstrap): C++ 0.81–0.83, Java 0.83–0.85, **Python 0.91–0.92**. CV khi ghim giảm từ khoảng 5–6% xuống 2.4–3.2%.
  - Dòng "tải nền" của bảng độ nhạy: tải nền thông thường (trình duyệt, IDE) làm thời gian tăng khoảng 10–22%. **Mức tăng khác nhau theo ngôn ngữ** (Python bị ảnh hưởng ít hơn). Giả thuyết: Python vốn đã bị giới hạn công suất (xung nhịp khoảng 3.5 GHz ngay cả khi máy rảnh), nên phần xung nhịp mất đi do tải nền nhỏ hơn. Chưa kiểm chứng; hai đợt chạy ở hai thời điểm khác nhau, không xen kẽ.
  - C++ ghim khi máy rảnh có **hai mức**: 23/30 lần ở 366–368 ms (4.37 GHz), 7/30 lần ở 380–394 ms (4.06–4.22 GHz), tất cả rơi vào nửa sau của đợt. Không tương quan với nhiệt độ đo trước lần chạy (r = −0.15), không phụ thuộc chương trình chạy trước. Nguyên nhân chưa rõ; nhiệt độ trong đợt dao động 74–90°C. Cần đo nhiệt độ/công suất **trong khi** chạy (turbostat), không chỉ trước khi chạy.
- **runner.py ghi trạng thái trong lúc chạy** (bản trước: `runner.py.bak2`): luồng lấy mẫu mỗi 50 ms (`--sample-ms`) ghi nhiệt độ của core đang đo (coretemp "Core 4" ứng với CPU 2), nhiệt độ package và scaling_cur_freq; đọc bộ đếm `thermal_throttle` (core và package: số lần, tổng ms) trước và sau mỗi lần chạy. Kết quả nằm trong trường `during`. `summarize` in thêm bảng: Tmax, fMin, số lần chạy bị throttle, median thời gian của các lần bị và không bị throttle. RAPL (công suất) chỉ root đọc được, tự bỏ qua nếu không đọc được.
- **Chạy thử đầu tiên (n=2, máy không hoàn toàn rảnh):** py_cpuloop bị throttle nhiệt **873–893 ms trong khoảng 1100 ms chạy** (Tmax 90–92°C, fMin khoảng 2.2–2.9 GHz). C++ cpuloop: 0 ms throttle, 4.27 GHz. Đây là bằng chứng trực tiếp đầu tiên cho giả thuyết "Python chậm vì nhiệt/công suất" (mục 5), thay cho suy luận từ turbostat. Cần xác nhận với n=30.
- **Đợt máy rảnh có ghi nhiệt và công suất** (`r_iso30_quiet_thermal.jsonl`, 03/12 00:31; RAPL đã mở quyền đọc bằng chmod, mất khi khởi động lại). File có 16 dòng đầu thuộc một lần chạy bị dừng sớm lúc 00:31:01; khi phân tích phải bỏ 16 dòng đó (`[16:]`). Lưu ý: `summarize` hiện tính cả 16 dòng này. Với chế độ unpinned, số liệu nhiệt và throttle là của CPU 2, không phải CPU chương trình chạy, nên không dùng được. `fMin` gồm cả lúc isolate khởi tạo (core rảnh), nên cũng không dùng được.
  - **Python bị throttle nhiệt 84% thời gian chạy** (median 975/1160 ms, 30/30 lần, Tmax 92°C), trong khi công suất package chỉ 15.3 W, tương đương C++ (14.1 W). C++, Java và mem100 có 0 ms throttle. **Sửa giả thuyết ở mục 5:** Python chậm là do **nhiệt cục bộ của core** (IPC cao, khoảng 5.4), không phải do công suất toàn chip.
  - **Các lần C++ chậm (8/30) không do throttle nhiệt** (bộ đếm = 0). Xung nhịp rơi vào các bậc 4.05/4.15/4.21 GHz, công suất giảm còn 11.6–12.5 W (bình thường 14.1 W). Giới hạn công suất của chip: **PL1 = 15 W, cửa sổ τ = 28 s**; PL2 = 43 W. Công suất trung bình của cả đợt ≈ 15.0 W, đúng bằng PL1 (java_alloc và mem100 khoảng 20 W, Python 15.3 W). **Tất cả các lần chậm xảy ra từ giây thứ 83 trở đi (khoảng 3τ)**, sau khi công suất trung bình động đã đạt PL1. Mọi lần trước giây 78 đều nhanh. Giả thuyết: chip đang giữ công suất ở mức PL1 làm giảm xung nhịp. Lần đo trước (`r_iso30_quiet`) cũng có các lần chậm chỉ ở nửa sau đợt. Chưa kiểm chứng trực tiếp: cần đọc PERF_LIMIT_REASONS (MSR 0x64F, cần root) hoặc dùng turbostat. Thí nghiệm kiểm tra: chạy riêng C++ (khoảng 14 W, dưới PL1) trong 3 phút thì không được có lần chậm; trộn với java_alloc (20 W) thì các lần chậm phải xuất hiện sau khoảng 80 s.
  - **Hệ quả cho công bằng:** thời gian của một bài nộp phụ thuộc vào công suất mà **các bài chạy trước nó trên cùng máy trong khoảng một phút** đã tiêu thụ. Đây là một dạng nhiễu chéo giữa các bài nộp, và nhiễu này không đổi khi đã ghim CPU.
- **runner.py có lệnh `blocks` và `blocksum`** (bản trước: `runner.py.bak3`). `blocks` chạy các khối có kiểm soát: mỗi khối chạy luân phiên các chương trình (ghim) trong một khoảng thời gian cố định; trước mỗi khối chờ nguội (`--cool-to` 55°C và ít nhất `--cool-min` 120 s để công suất trung bình động PL1 giảm về). Mỗi bản ghi có `block`, `block_seq`, `t_in_block`. Khi chạy bằng sudo, bộ lấy mẫu đọc MSR 0x64F (lý do giới hạn xung nhịp, tên bit theo turbostat) và ghi `during.limit_frac` = tỉ lệ mẫu có từng lý do. Secure Boot ở chế độ lockdown `integrity`: đọc được MSR, không ghi được. `blocksum` in median thời gian, số lần chậm và PL1% theo từng khoảng thời gian trong khối.
- **Thí nghiệm khối PL1** (03/12 khoảng 00:55–01:07, chạy bằng sudo, đọc MSR; thứ tự định chạy ABBA với khối 180 s, mỗi khối đợi nguội 120 s xuống khoảng 52°C). Lỗi: bộ đọc MSR mở `/dev/cpu/2/msr` mà không đóng (rò rỉ fd), nên sau khoảng 1000 lần chạy thì lỗi "Too many open files" (giây 60 của khối thứ 3), rồi vòng lặp ghi khoảng 1.8 triệu dòng lỗi. **Đã sửa:** mở MSR một lần và dùng lại; dừng sau 5 lần lỗi liên tiếp. Dữ liệu hợp lệ: `r_blocks_pl1_clean.jsonl` (1012 dòng: A đủ, B đủ, B thứ hai được 60 s, thiếu A cuối). File gốc `r_blocks_pl1.jsonl` (1 GB) và `.log` (155 MB) chỉ chứa thêm dòng lỗi, có thể xóa.
  - **Khối A (chỉ C++, 180 s):** 0/452 lần chậm, PL1 0% suốt khối, công suất ổn định 14.2 W (dưới PL1), 366.6 ms. Throttle nhiệt 0.
  - **Khối B (C++ xen java_alloc):** 30 s đầu bình thường hoặc chậm nhẹ (C++ 367–375 ms, 15.6–16 W). **Từ khoảng giây 40 trở đi PL1 bật 80–100% thời gian**, công suất khi chạy C++ bị giữ ở 12.2 W, C++ tăng lên 387–391 ms (**+5.8%**), 100% lần chạy bị chậm cho tới hết khối. Khối B thứ hai lặp lại đúng như vậy (bắt đầu ở giây 40). Throttle nhiệt 0.
  - Tương quan giữa tỉ lệ thời gian bị PL1 giới hạn và thời gian C++: r = 0.86. Các lý do giới hạn xuất hiện: PL1, MultiCoreTurbo (thỉnh thoảng, khoảng 10%), Thermal.
  - **Kết luận: giả thuyết PL1 đã được kiểm chứng trực tiếp bằng MSR.** Thời điểm bắt đầu phụ thuộc mức công suất của tải: khối B (khoảng 16–20 W) bắt đầu ở giây 40; đợt xáo trộn trước (trung bình khoảng 15 W) bắt đầu ở giây 83.
  - **Ý nghĩa cho công bằng:** trên CPU bị giới hạn công suất, một bài C++ có thể chậm hơn 5.8% chỉ vì các bài chạy trước nó (Java alloc khoảng 20 W) trong khoảng 40 s. Ghim CPU không loại bỏ được hiệu ứng này. Biện pháp cần thử: tắt turbo (no_turbo=1, xung nhịp 1.69 GHz, dưới PL1; trước đây CV 0.06%), hoặc giới hạn xung nhịp tối đa ở mức chạy bền vững dưới PL1, hoặc giãn cách giữa các bài, hoặc chấm lại khi PL1 bật trong lúc chạy (dùng MSR làm cờ "lần đo không sạch").
- 03/12: đã xóa `r_blocks_pl1.jsonl` và `.log` (chỉ chứa dòng lỗi). `runner.py` (bản trước: `runner.py.bak4`): khối có thể thêm `:noturbo` (ví dụ `N=cpp_cpuloop,java_alloc:180:noturbo`). Runner tự đặt no_turbo trước khi đợi nguội, và **tự khôi phục giá trị ban đầu** khi kết thúc hoặc khi bị lỗi (cần sudo). `blocksum` tính mốc "chậm" riêng theo trạng thái turbo, và đánh dấu khối tắt turbo bằng `/T0`. Nhánh chạy bằng root (ghi no_turbo, đọc MSR sau khi sửa lỗi rò fd) chưa được kiểm tra trước khi giao cho người dùng chạy.
- **Thí nghiệm turbo bật và tắt dưới tải PL1** (`r_blocks_turbo.jsonl`, 03/12 khoảng 07:33–07:58, thứ tự BNNB, mỗi khối 180 s, tải C++ cpuloop xen java_alloc, chạy bằng sudo; turbo đã tự khôi phục về 0, không có lần chạy lỗi):
  - **Turbo bật (B):** lặp lại đúng kết quả trước: 0–40 s C++ 366.4 ms (CV 0.12%); từ 40 s PL1 bật khoảng 85%, C++ 386.2 ms (+5.4%, CV 4.08%), công suất 12.3 W. Cả hai khối B giống nhau.
  - **Turbo tắt (N):** C++ **947.8 ms, CV 0.01%**, không đổi suốt 180 s; **PL1 0%, không có lý do giới hạn nào**; 3.7 W, 44–46°C. java_alloc: 634.8 ms, CV khoảng 0.8–1.0% (phần còn lại là nhiễu JIT; cột "slow" của blocksum với Java chỉ phản ánh nhiễu này, không phải trôi theo thời gian, vì median phẳng 634–636 ms qua mọi khoảng).
  - **Kết luận 1: tắt turbo loại bỏ hoàn toàn nhiễu chéo PL1** (C++ CV từ 4.08% xuống 0.01%), đổi lại chương trình chạy chậm hơn.
  - **Kết luận 2 (mới, liên quan trực tiếp tiêu chí công bằng thứ hai):** **mức chậm đi khi tắt turbo khác nhau theo loại chương trình**: C++ tính toán thuần chậm **2.59 lần**, java_alloc (nhiều truy cập bộ nhớ) chỉ chậm **1.79 lần**. Tỉ lệ thời gian Java/C++ đổi từ 0.97 (turbo) thành **0.67** (tắt turbo). Hệ quả: hệ số giới hạn thời gian theo ngôn ngữ hiệu chỉnh trên một cấu hình xung nhịp **không chuyển được** sang cấu hình khác; và "tốc độ máy chấm" không phải một con số duy nhất mà phụ thuộc vào loại bài. Phù hợp với giả thuyết cũ: độ trễ bộ nhớ tính theo ns, không thay đổi theo xung nhịp (mục 5, dòng "Cycles so với instructions"). Chưa thử với Python (bị throttle nhiệt khi bật turbo, nên có thể có tỉ lệ khác nữa).
- **Quạt làm mát ngoài:** người dùng bật thêm quạt ngoài trong đợt `r_blocks_turbo.jsonl` (các đợt trước không có). So sánh khối turbo bật với `r_blocks_pl1_clean.jsonl` (không quạt), mỗi bên 2 khối:
  - **Trạng thái ổn định khi PL1 bật không đổi:** C++ 386.4 so với 387.5 ms, 12.3 so với 12.2 W. Hợp lý, vì PL1 là giới hạn **công suất**, không phải nhiệt. Kết luận PL1 và turbo bật/tắt vẫn đúng (quạt giữ nguyên suốt đợt, nên so sánh B với N trong cùng đợt là công bằng). Khối tắt turbo chỉ 3.7 W và 44–46°C nên quạt hầu như không ảnh hưởng.
  - **Quạt làm PL1 bật muộn hơn:** giây 50–55 so với 38–45; nhiệt độ lúc bắt đầu 44–49 so với 52°C; nhiệt độ core giai đoạn đầu 68 so với 77°C; công suất giai đoạn đầu thấp hơn khoảng 0.7 W (C++ 13.6 so với 14.3 W). Giả thuyết: chip mát hơn thì dòng rò thấp hơn, công suất thấp hơn, nên trung bình động mất lâu hơn mới chạm 15 W. Chưa kiểm chứng; n=2 khối mỗi bên.
  - **Chưa giải thích:** java_alloc nhanh hơn khoảng 4–6% trong đợt có quạt (354 so với 375 ms giai đoạn đầu; 368 so với 384 ms khi PL1 bật) dù công suất khi PL1 bật như nhau (17.7 W). Có thể do quạt, do thứ tự khối, hoặc khác biệt giữa hai phiên. Cần so sánh có/không quạt xen kẽ trong cùng một đợt.
  - **Quy tắc phương pháp mới:** điều kiện làm mát là một biến cần **ghi lại và giữ cố định** trong mỗi đợt; không so sánh số tuyệt đối giữa các đợt khác điều kiện làm mát. Với Python (bị throttle nhiệt 84% thời gian) quạt có thể thay đổi kết quả rất nhiều; có thể thêm thành một dòng "làm mát" trong bảng độ nhạy.
- **Quyết định của người dùng (03/12):** không làm thí nghiệm riêng về quạt; **từ nay luôn bật quạt ngoài** khi đo. `blocks` có thêm `--note` (ví dụ `--note fan=on`) để ghi điều kiện đo vào mỗi bản ghi. So sánh số tuyệt đối với các đợt trước `r_blocks_turbo.jsonl` (không quạt) cần thận trọng.
- **Thí nghiệm turbo bật/tắt với 3 ngôn ngữ** (`r_blocks_turbo_py.jsonl`, 03/12 khoảng 08:20–08:45, quạt bật, BNNB, mỗi khối 180 s, tải C++ cpuloop xen java_alloc xen py_cpuloop; 0 lỗi; turbo đã khôi phục). PL1 bật ở giây 40–41 trong cả hai khối turbo. Median thời gian (ms) theo giai đoạn:

  | | turbo, trước PL1 | turbo, PL1 bật (≥60 s) | tắt turbo | tắt/turbo trước PL1 | PL1 làm chậm |
  |---|---|---|---|---|---|
  | C++ cpuloop | 366.5 (CV 0.12%) | 399.2 (0.55%) | 948.5 (0.12%) | 2.59× | +8.9% |
  | java_alloc | 373.3 (1.62%) | 383.6 (1.06%) | 653.6 (3.24%) | 1.75× | +2.8% |
  | py_cpuloop | 1006.2 (4.09%) | 1151.7 (1.92%) | 2410.0 (1.81%) | 2.40× | **+14.5%** |

  - **Python trước PL1 bị throttle nhiệt 81% thời gian dù có quạt** (Tmax 92°C, 20.4 W). Khi PL1 bật, throttle nhiệt về 0% (giới hạn công suất giữ chip dưới ngưỡng nhiệt), nhưng chậm thêm 14.5%. Dự đoán "tắt turbo làm Python chậm 2.0–2.2 lần" **sai một phần**: thực tế 2.40 lần (so với trước PL1) và 2.09 lần (so với khi PL1 bật).
  - **PL1 làm chậm khác nhau theo ngôn ngữ:** Python +14.5%, C++ +8.9%, Java alloc +2.8%. Đây là bất bình đẳng giữa các ngôn ngữ do nhiễu chéo, ngay cả khi cùng một máy và cùng một thời điểm. Khi có Python trong tải, PL1 giới hạn sâu hơn (C++ 399 ms, so với 386 ms trong tải chỉ có C++ và Java).
  - **Tỉ lệ thời gian giữa các ngôn ngữ đổi theo cấu hình:** Java/C++ = 1.02 (turbo, trước PL1), 0.96 (PL1 bật), 0.69 (tắt turbo). Python/C++ = 2.75, 2.89, 2.54. Như vậy hệ số giới hạn thời gian theo ngôn ngữ có thể lệch tới khoảng 33% (Java) và 12% (Python) chỉ do cấu hình xung nhịp và trạng thái công suất.
  - **Tắt turbo:** C++ ổn định tuyệt đối (CV 0.12%, không phụ thuộc thời gian). Python CV 1.81%, gần bằng CV số lệnh (1.43%), nên phần còn lại là nhiễu của chính CPython, không phải phần cứng. **Java alloc khi tắt turbo có CV thời gian cao hơn (3.24%, so với 1.06–1.62% khi bật turbo) dù CV số lệnh thấp hơn (1.40%)**: chưa giải thích; có thể do luồng JIT/GC chiếm tỉ trọng thời gian lớn hơn ở xung nhịp thấp.

### 15.2 Pilot chấm bài (bắt đầu 03/12/2026)
- Thư mục `oj-lab/pilot/`: `subs/` (18 bài nộp = 3 bài × C++/Java/Python × 2 biến thể A/B), `build.sh` (g++ -O2 -std=c++20, javac → `bin/`), `gen.py` (sinh test có seed cố định, đáp án từ C++ A), `tests/` (mỗi bài t1 và t2), `pilot.json`. Ba bài: **p1** sàng nguyên tố (N = 1e7/3e7; tính toán và quét bộ nhớ; B = sàng với mọi i), **p2** đọc N số rồi sắp xếp (1e6/2e6; nhập liệu và sắp xếp; B = cách đọc chậm hơn: cin, readLine, input()), **p3** đếm tần suất (1e6/2e6; A = sắp xếp rồi quét, B = bảng băm: unordered_map, HashMap có boxing, dict). Java chạy với `-Xmx768m -Xss64m` (cố định heap như các OJ, tránh ảnh hưởng của cgroup), cg-mem 1 GB. Cả 36 cặp (bài nộp, test) đều đúng trong isolate. Thời gian khi bật turbo: 37 ms (p1 C++ t1) đến khoảng 1.9 s (p2 Python B t2). Lưu ý: các lần chạy dưới khoảng 50 ms có số đếm phần cứng kém tin cậy.
- `runner.py` (bản trước: `runner.py.bak5`): `run_isolate` hỗ trợ `stdin` và `expected` (so sánh theo token, ghi `correct`). Lệnh `judge`: chạy mỗi cặp (bài nộp, test) `--reps` lần trong mỗi đoạn, xáo trộn, ghim CPU, theo `--order` gồm B (turbo bật) và N (turbo tắt), đợi nguội trước mỗi đoạn; `--check` chạy mỗi cặp một lần để kiểm tra. **Chỉ ghi số đo và tính đúng/sai; giới hạn thời gian và verdict tính sau** (để so sánh nhiều chính sách trên cùng dữ liệu). `pilotsum` in CV theo từng (bài nộp, test, đoạn).
- **Giả thuyết đăng ký trước (03/12, trước khi có dữ liệu pilot):**
  - Định nghĩa: với giới hạn thời gian TL, p = xác suất một lần chạy vượt TL; **ρ = 2p(1−p)** (xác suất hai lần chấm cùng một bài cho verdict khác nhau). Mô phỏng bài sát ngưỡng bằng cách đặt TL = r × median của chính bài đó ở cấu hình tham chiếu, với r ∈ {0.90, 0.95, 1.00, 1.05, 1.10}; ngoài ra tính độ rộng **dải bất ổn** (khoảng r có 0.01 < p < 0.99).
  - Thước đo so sánh: thời gian CPU (isolate `time`), wall, cycles, instructions. Cấu hình: turbo bật (cả đoạn, gồm lúc PL1 bật) và turbo tắt.
  - **H1:** với cùng r ≠ 1, ρ khi bật turbo lớn hơn khi tắt turbo; dải bất ổn khi bật turbo rộng hơn.
  - **H2:** khi bật turbo, Python và C++ bị PL1 làm chậm nhiều hơn Java (theo kết quả `r_blocks_turbo_py`), nên tỉ lệ TLE oan (so với cấu hình tham chiếu "turbo bật, PL1 không bật") cao hơn ở Python và C++.
  - **H3:** chấm bằng instructions cho ρ thấp nhất với C++, nhưng không triệt tiêu được ρ với Java và Python (nhiễu runtime: JIT, CPython).
  - **H4:** hệ số TL theo ngôn ngữ hiệu chỉnh ở turbo bật, khi áp dụng sang turbo tắt (hoặc ngược lại), làm đổi verdict của các bài sát ngưỡng một cách có hệ thống theo ngôn ngữ (Java có lợi khi tắt turbo).
  - Dữ liệu pilot chỉ dùng để ước lượng và chọn tham số; kết luận chính thức cần một đợt đánh giá riêng.
- **Kết quả pilot** (`pilot/r_pilot.jsonl`, 03/12 khoảng 09:50–10:31, quạt bật, BNNB, mỗi cặp (bài nộp, test) 30 lần mỗi cấu hình, 2160 lần chạy, 0 lỗi, 0 sai; turbo đã khôi phục). Phân tích: `pilot/analyze_pilot.py`. Trong các đoạn B, PL1 bật ở khoảng 90% lần chạy; chỉ 30 s đầu mỗi đoạn là không có PL1 (123/1080 lần chạy).
  - **H1 — ủng hộ mạnh.** W90 (độ rộng dải bất ổn, thời gian CPU): B 18.2%, N 2.3%; B rộng hơn ở **36/36 cặp**, chênh trung bình +14.3 điểm (95% CI [+12.9, +15.9]). ρ ở r = 0.95: B 0.205, N 0.013; ở r = 1.05: B 0.252, N 0.040; ở r = 1.10: B 0.077, N 0.007. Dải rộng khi bật turbo chủ yếu do hai mức thời gian (có và không có PL1).
  - **H2 — bị bác bỏ một phần.** PL1 làm chậm (so với các lần không PL1 đầu đoạn, chỉ dùng các cặp có ít nhất 3 lần như vậy): C++ +13.2%, **Java +15.0%**, Python +13.8%. Không có ngôn ngữ nào bị ảnh hưởng ít hơn hẳn; **Java không được lợi** như java_alloc trong thí nghiệm khối (+2.8%). Với TL đặt cho bài ở mức 95% giới hạn, 91–98% các lần chạy có PL1 bị TLE oan ở mọi ngôn ngữ. Mức chậm lớn hơn thí nghiệm khối (C++ +8.9%) vì tải pilot tiêu thụ nhiều điện hơn. Hạn chế: mốc tham chiếu chỉ có 3–7 lần mỗi cặp, tất cả ở đầu đoạn.
  - **H3 — đúng với C++ và Java, sai với Python.** W90 theo thước đo (B / N): C++ instructions 0.00% / 0.00% (cycles 2.3% / 0.6%, cpu 16.9% / 0.9%). Java instructions 13.3% / 7.5%, **tệ hơn cả cycles** (8.7% / 5.5%); ρ@1.05 với instructions vẫn 0.15. Python instructions 0.17% / 0.20%: **gần như ổn định tuyệt đối**, trái với dự đoán; nhưng các bài Python có vòng lặp thuần Python (p2_py_B, p3_py_B) vẫn có CV số lệnh khoảng 1%, giống cpuloop.py trước đây. Các bài Python còn lại chạy chủ yếu trong mã C (bytearray, sort, Counter). Phát hiện phụ: **cycles gần như miễn nhiễm với PL1** đối với chương trình tính toán (C++ cpu 16.9% so với cycles 2.3% khi bật turbo).
  - **H4 — độ lớn được ủng hộ, hướng bị bác bỏ.** Vị trí so với TL (TL tỉ lệ theo thời gian C++ A của cùng bài và test) thay đổi khi đổi turbo: shift trong khoảng 0.81–1.25; lệch hơn 5% ở 18/30 trường hợp (C++ B 3/6, Java 5/12, Python 10/12). Nhưng **Java không có lợi một cách có hệ thống** (median shift 1.001). Shift phụ thuộc vào **loại tải so với bài tham chiếu** (chương trình nhiều truy cập bộ nhớ, như p2/p3 Python và p3_cpp_B dùng bảng băm, chậm đi ít hơn khi tắt turbo nên được lợi), không phải vào ngôn ngữ. **Hệ quả: hệ số TL theo ngôn ngữ không đủ; cần tính đến loại tải.** Đây là một điều chỉnh quan trọng cho hướng (b) của đề tài.
  - Đây là dữ liệu pilot (một máy, n = 30 mỗi ô, cùng dữ liệu dùng để xem xét cả 4 giả thuyết). Kết luận chính thức cần một đợt đánh giá riêng với giả thuyết đã sửa.

### 15.3 Sau pilot: loại tải, thước đo mới, mô phỏng chấm lại, thiết kế đánh giá (03/12/2026)
- **Loại tải đo bằng độ nhạy xung nhịp** e = ln(t_N/t_B) / ln(f_B/f_N) (1 = thời gian tỉ lệ 1/f; 0 = không phụ thuộc xung nhịp). Trên pilot: e giải thích **shift khi đổi turbo** (tương quan giữa e − e_ref và ln shift: r = 0.96, n = 30) và **mức chậm do PL1** (r = 0.72, n = 27). **e phụ thuộc cả vào kích thước test**: p1 C++ A 0.96 (t1, 10 MB) so với 0.54 (t2, 30 MB, lớn hơn L3 12 MB).
- **Đại lượng đo trong một lần chạy:** `cpu_core/cycle_activity.stalls_l3_miss/u` (chu kỳ chờ L3 miss) dùng được trong isolate. Tỉ lệ s = stalls/cycles: p1 C++ A t1 0.7%, p3 C++ B t2 58%. `runner.py` giờ ghi `stalls_l3` và `stalls_l2` (bản trước: `runner.py.bak6`); "% running" vẫn 100%. Lưu ý: trong isolate `task-clock` là `:u` (chỉ user), nên thời gian kernel = `iso_time_ms` − `task_clock_ms`.
- **Thước đo đề xuất (ứng viên đóng góp chính, chưa tra cứu tiền lệ): thời gian chuẩn hoá theo xung nhịp** T_norm = (C_u − S)/f_ref + s·T_user + (T_cpu − T_user), với C_u = cycles:u, S = stalls_l3, s = S/C_u, T_user = task-clock:u, T_cpu = thời gian CPU của isolate, **f_ref = 1.69 GHz** (xung nhịp khi tắt turbo). Ý tưởng: phần tính toán tính theo chu kỳ (không đổi theo xung nhịp) quy về f_ref; phần chờ RAM và phần kernel giữ theo thời gian thực. Khắc phục điểm yếu của cách đo bằng cycles (Dietrich & Kostka) với chương trình bị giới hạn bởi bộ nhớ. Hạn chế đã biết: phần kernel không được chuẩn hoá; độ trễ L3 có thể phụ thuộc xung nhịp uncore.
- **Mô phỏng chấm lại trên pilot** (`pilot/simulate_rejudge.py`, bootstrap; TL = r × median của cặp; tỉ lệ sai trung bình qua r ∈ {0.90, 0.95, 1.05, 1.10}; chi phí tính bằng đơn vị "một lần chạy turbo", với tỉ lệ thời gian N/B = 2.06):

  | Cấu hình | Chính sách | Tỉ lệ sai | ρ@0.95 | ρ@1.05 | Số lần chạy | Chi phí |
  |---|---|---|---|---|---|---|
  | B | 1 lần | 0.100 | 0.201 | 0.257 | 1 | 1 |
  | B | median 5 | 0.024 | 0.056 | 0.090 | 5 | 5 |
  | B | thích ứng (δ = 2·CV) | 0.027 | 0.067 | 0.093 | 4.03 | 4.0 |
  | N | 1 lần | **0.008** | 0.013 | 0.038 | 1 | **2.06** |
  | N | thích ứng | 0.004 | 0.001 | 0.022 | 1.20 | 2.5 |

  - **Tắt turbo và chấm 1 lần cho tỉ lệ sai thấp hơn 3 lần so với bật turbo và chấm 5 lần, với chi phí bằng 41%.** Chấm lại thích ứng khi bật turbo gần như không tiết kiệm được gì (dải δ = 2·CV ≈ 10% quá rộng, 4 lần chạy).
  - **Chấm lại khi PL1 bật** (B; đáp án đúng tính theo median các lần không PL1, tức máy ở tốc độ thiết kế; 27 cặp): 1 lần chạy sai 83% ở r = 1.05 và 69% ở r = 1.10 (**TLE oan**); median 5 còn tệ hơn (92%, 77%) vì các lần chạy đều chậm như nhau; **chấm lại một lần khi lần đầu TLE và MSR báo PL1 ≥ 50%: sai 5.6% và 1.2%, trung bình 1.81 lần chạy**. Hạn chế: tập lần chạy không PL1 nhỏ (3–7 mỗi cặp) và vừa dùng để định nghĩa đáp án đúng vừa dùng để lấy mẫu chấm lại, nên kết quả lạc quan; chi phí thời gian chờ nguội chưa tính.
- **Bộ đánh giá** (`oj-lab/eval/`, bài mới, không dùng lại bài pilot): **e1** LCS (tính toán trong cache; B = bảng đầy đủ (n+1)²), **e2** BFS trên đồ thị ngẫu nhiên (chờ RAM; B = danh sách kề lồng nhau/boxed), **e3** tổng tiền tố, mỗi dòng vào một dòng ra (nhập xuất, syscall; B = flush mỗi dòng). Dữ liệu e1/e2 sinh bên trong chương trình bằng LCG chung (không phụ thuộc IO). Test: e1 n = 3000/10000, e2 (n, m) = (3e5, 1.5e6)/(2e6, 8e6), e3 N = 2e5/1e6. **Python chỉ chạy t1 của e1/e2** (test lớn cần hơn 10 s). Tổng cộng 18 bài nộp, 32 cặp, tất cả đúng trong isolate. Tỉ lệ chờ L3 kiểm tra nhanh: e1 khoảng 0%, e2 13–66%, e3 khoảng 0% (phần lớn thời gian của e3 B ở kernel).
- `judge` có thêm đoạn **P** = turbo bật + giãn cách (sau mỗi lần chạy nghỉ `--pace` × wall, mặc định 1.0); mỗi bài nộp có thể có danh sách `tests` riêng.
- **Giả thuyết đăng ký trước cho đợt đánh giá** (03/12, trước khi có dữ liệu; thứ tự đoạn BNPPNB, mỗi cặp 20 lần mỗi cấu hình). Loại trừ: các cặp có median thời gian CPU ở B dưới 50 ms bị loại khỏi các giả thuyết dùng bộ đếm phần cứng (H3', H6); dự kiến gồm e1 C++ t1, e2 C++ A t1, e3 C++ A t1.
  - **H1 (lặp lại):** W90 thời gian CPU ở B > N ở ít nhất 80% số cặp.
  - **H2':** mức chậm do PL1 tương quan dương với e (r > 0.5); không có ngôn ngữ nào có median mức chậm nhỏ hơn một nửa của các ngôn ngữ còn lại.
  - **H3':** W90 của instructions < 0.5% ở mọi cặp C++; ở Java, W90 của instructions > W90 của cycles ở cấu hình N.
  - **H4':** dự đoán thời gian ở N từ một lần đo ở B bằng mô hình t̂_N = t_B·[(1 − s)·f_B/f_N + s] có sai số |ln(t̂_N/t_N)| nhỏ hơn mô hình hệ số theo ngôn ngữ (t̂_N = t_B × hệ số N/B của pilot: C++ 2.10, Java 2.12, Python 1.95) ở ít nhất 2/3 số cặp.
  - **H5 (giãn cách):** ở P, PL1 bật (≥ 50% mẫu) ở dưới 5% số lần chạy; W90 thời gian CPU ở P ≤ 2 × W90 ở N; median thời gian ở P lệch không quá 3% so với median các lần không PL1 ở B.
  - **H6 (T_norm):** W90 của T_norm ở B < W90 thời gian CPU ở B với mọi ngôn ngữ (median theo ngôn ngữ); |ln(median T_norm ở B / median T_norm ở N)| < 5% ở ít nhất 80% số cặp có phần kernel < 10%; với các cặp có s > 0.2, độ lệch B/N của T_norm nhỏ hơn của cycles.
  - **H7:** tắt turbo + chấm 1 lần cho tỉ lệ sai thấp hơn bật turbo + median 5, với chi phí thời gian máy thấp hơn.
  - **H8:** ở B, chấm lại khi PL1 bật giảm tỉ lệ TLE oan (so với median không PL1) ở r = 1.05 từ trên 50% xuống dưới 10%, với trung bình dưới 2 lần chạy.
  - **H9:** ở N, chấm lại thích ứng (δ = 2 × CV gộp theo ngôn ngữ, ước lượng từ **pilot**) có tỉ lệ sai ≤ median 3 với trung bình ≤ 1.5 lần chạy.

### 15.4 Triển khai hệ thống theo `oj_architecture.md` (03/12/2026, Claude Code)
- Thư mục `oj/` (package Python, chạy `python3 -m oj ...`; xem `oj/README.md`). Đã làm P1–P3 cùng phiên bản đầu của `adaptive`: `core` (models, problems), `lang` (languages.yaml), `sandbox` (isolate, direct), `measure` (perf, meta isolate, hwstate: phần lấy từ runner.py), `store` (SQLite, `runs` append-only bằng trigger), `verdict` (engine và các policy wall_fixed/cpu_fixed/cpu_lang_mult/virtual_time/best_of_k/median_of_k/adaptive), `worker` (hàng đợi trong bảng jobs), `experiments` (plan YAML, run theo đoạn có đổi turbo và đợi nguội, replay, import JSONL của runner.py), `analysis` (ρ, tỉ lệ phán sai, CI bootstrap, chênh lệch giữa ngôn ngữ), 18 test đơn vị (unittest).
- `problems/p1..p3`: TL 1000/2000/2000 ms, ML 512 MB; test là symlink tới `oj-lab/pilot/tests`. Với TL này, p2_py_B/t2 (~2.0–2.1 s) và p3_py_B/t2 (~1.96–2.05 s) là các ca sát ngưỡng thật.
- `data/oj.sqlite` đã nạp sẵn `pilot/r_pilot.jsonl` thành experiment `pilot-20261203` (B → profile `turbo`, N → `controlled`).
- Đã kiểm tra trên máy (không sudo): `oj judge` cho AC/TLE/RE/CE/WA đúng; perf trong box 100% running; `experiment run --check` 36/36 cặp đúng; một đợt thí nghiệm nhỏ rồi replay chạy trọn luồng. **Chưa thử:** `experiment run` có đoạn đổi turbo (cần sudo).
- Sửa so với runner.py: perf trong box cần `-p` lớn hơn số tiến trình của chương trình (perf tự fork); isolate backend tự cộng thêm 2.
- Replay sơ bộ trên pilot (profile turbo, tl_mode=rel, ref = median turbo): ở r = 0.95/1.05, cpu_fixed có tỉ lệ phán sai 0.09–0.20, median_of_k:3 0.07–0.13, adaptive:margin=0.15 0.00–0.02 với khoảng 5 lần chạy cho mỗi ca sát ngưỡng. `discard_dirty` cho kết quả tệ ở profile turbo, vì oracle (median turbo) nằm ở trạng thái PL1 trong khi các lần "sạch" là các lần không có PL1: **kết quả phụ thuộc vào định nghĩa oracle** (§7 kiến trúc). Chỉ là kiểm tra cơ chế; cùng dữ liệu pilot, chưa phải kết quả.

### 15.5 Kết quả đợt đánh giá (03/12/2026)
- **Kết quả đợt đánh giá** (`eval/r_eval.jsonl` 03/12 11:09–12:02, quạt bật, BNPPNB, 20 lần mỗi cặp mỗi cấu hình). **Đoạn B5 bị nhiễm** (người dùng dùng máy: chậm hơn B0 17%, CV 10.3% so với 6.4%, 29/32 cặp) nên **được thay bằng `r_eval_B5redo.jsonl`** (12:12–12:15, seed 2; so với B0: tỉ lệ median 0.986, CV 6.6%). Sai lệch so với kế hoạch: đoạn thay thế chạy sau, không giữ đúng thứ tự BNPPNB. Đoạn B5 cũ được giữ làm quan sát thăm dò: tải người dùng trên **các core khác** làm chương trình ghim trên CPU 2 chậm thêm khoảng 17%, có lẽ do dùng chung PL1. Phân tích: `eval/analyze_eval.py`. Loại khỏi H3'/H6 (median dưới 50 ms): e1 C++ A/B t1, e3 C++ A t1.

  | GT | Kết quả chính | Kết luận |
  |---|---|---|
  | H1 | W90 cpu B > N ở 30/32 cặp; median W90 B 18.3%, N 2.7%, P 5.9% | **Ủng hộ** |
  | H2' | corr(e, mức chậm PL1) = 0.45 (n = 26); mức chậm C++ +13.8%, Java +13.9%, Python +14.5% | Tương quan **không đạt** (thăm dò: bỏ e3 thì r = 0.58, nhưng e của e3 tính sai, xem dưới); phần "không ngôn ngữ nào ít hơn một nửa" **ủng hộ** |
  | H3' | Instructions W90 C++ 0.00% ở mọi cặp/cấu hình; Java N: instructions 4.6% so với cycles 5.7%, instructions > cycles ở 6/12 | C++ **ủng hộ**; Java **không đạt** |
  | H4' | Mô hình chờ RAM tốt hơn mô hình ngôn ngữ ở 15/32 cặp; median sai số 11.9% so với 6.0% | **Không đạt** (theo bài: e1 5/10, e2 7/10 với 8.5% so với 14.7%, e3 3/12 với 34.8% so với 4.0%) |
  | H5 | P: PL1 ≥ 50% ở 0.2% lần chạy; W90 P 5.9% > 2×N 5.3%; P lệch ≤ 3% so với B không PL1 ở 19/26 cặp (median −1.7%) | PL1 **ủng hộ**; độ ổn định và tốc độ **không đạt** |
  | H6 | W90 trong B: T_norm so với cpu: C++ 2.6% / 20.6%, Java 4.6% / 19.3%, Python 3.5% / 15.6%; T_norm B/N lệch < 5% ở 17/22 cặp (77%); với s > 0.2, T_norm lệch ít hơn cycles ở 7/7 | Phần 1 **ủng hộ**; phần 2 **không đạt** (sát ngưỡng 80%); phần 3 **ủng hộ** |
  | H7 | Tỉ lệ sai: N 1 lần 0.008 (chi phí 2.05) so với B median 5 0.037 (chi phí 5); B 1 lần 0.122; P 1 lần 0.024 | **Ủng hộ** |
  | H8 | TLE oan ở r = 1.05 (so với median không PL1): 1 lần 75.4% → chấm lại khi PL1 8.4%, trung bình 1.73 lần chạy | **Ủng hộ** |
  | H9 | N thích ứng (δ từ pilot: C++ 0.7%, Java 4.1%, Python 1.7%): sai 0.0070, 1.16 lần chạy; median 3: 0.0027 | **Không đạt** (δ ước lượng từ bộ bài khác không chuyển được sang bộ mới) |

  - **Lỗi giả định của Claude khi thiết kế T_norm và H4':** đã giả định `task-clock:u` chỉ tính thời gian user. **Sai:** nó tính cả thời gian kernel. Lần kiểm tra trước đó dùng chương trình ghi ra /dev/null (phần kernel rất nhỏ) nên đã kết luận sai. Hệ quả: với chương trình nhiều syscall (e3), xung nhịp f = cycles/task-clock bị ước lượng thấp (e3_cpp_B 0.79 GHz), làm sai e (H2'), mô hình H4' (sai số e3 34.8%) và phần kernel của T_norm (phần kernel bị bỏ qua). Ngoài ra (T_cpu − task-clock) thực chất là chi phí khởi động perf/isolate, không phải kernel. **Cách sửa đã kiểm tra:** `ref-cycles:u` (đếm ở tần số tham chiếu cố định khoảng 2.10 GHz, chỉ khi ở user) cho thời gian user thật: e3_cpp_B task-clock 893 ms nhưng ref-cycles:u ≈ 383M (khoảng 182 ms user); e1_cpp_A 374M ứng với 178 ms (khớp task-clock vì hầu như không có kernel).
  - Nguồn sai khác của H4': xung nhịp thực ở N **không phải 1.69 GHz** cho mọi chương trình (median e1/e2: 1.59 GHz; chương trình nhiều chờ RAM chạy ở xung nhịp thấp hơn khi tắt turbo).
  - **Phát hiện thăm dò:** (1) e1_py_A (vòng lặp Python thuần) có số lệnh dao động 27–34 tỷ (W90 22% ở N): chấm bằng instructions không dùng được cho Python có vòng lặp nóng viết bằng Python. (2) **Giãn cách loại bỏ PL1 nhưng để lộ throttle nhiệt** (dù có quạt): ở P throttle nhiệt chiếm 22% thời gian chạy với e1/e2 (Python 60%), xung nhịp user 4.0 GHz (B 3.4, N 1.6). Đó là lý do P kém ổn định hơn N.
  - **Kết luận vững nhất của đợt đánh giá:** H1, H7, H8 (bật turbo làm verdict kém ổn định; tắt turbo và chấm 1 lần tốt hơn bật turbo và chấm 5 lần; chấm lại khi MSR báo PL1 giảm TLE oan từ 75% xuống 8%). T_norm cho thấy tiềm năng (W90 trong B giảm 5–8 lần so với thời gian CPU) nhưng định nghĩa hiện tại có lỗi; cần định nghĩa lại với `ref-cycles:u` và **kiểm chứng trên dữ liệu mới** (không chỉnh trên dữ liệu đánh giá này rồi tự xác nhận).

### 15.6 Đợt xác nhận T_norm v2 (chuẩn bị 03/12/2026 tối)
- `runner.py` (bản trước: `runner.py.bak7`): thêm `ref-cycles:u` (đếm ở tần số TSC **2.112 GHz**, kernel báo "Detected 2112.000 MHz TSC"; đo lại ref/task-clock = 2.101 GHz trên cpuloop4, lệch 0.5% do ngắt), sub có thể có `testdir`; ghi `platform_profile` và `epp` vào `hw_before`; **`judge` từ chối chạy nếu platform profile không phải performance** (thêm `--any-profile` để bỏ qua). Lý do: sau khi máy khởi động lại lúc 14:36, profile là `power-saver`/`quiet` (EPP `power`), làm các bài chạy chậm khoảng 3 lần. Mọi dữ liệu trước đây đều ở performance (theo ghi chú; trước đây chưa ghi profile vào dữ liệu).
- `oj-lab/confirm.json`: gộp 18 bài pilot và 18 bài đánh giá = 36 bài nộp, 68 cặp; chạy với `--workdir oj-lab`. Một vòng chạy thử: 68/68 đúng; e3_cpp_B t2: task-clock 2246 ms nhưng user thật (ref-cycles) chỉ 478 ms.
- **Định nghĩa T_norm v2** (đăng ký trước): T_u = R_u / 2.112 GHz (R_u = ref-cycles:u), f_u = C_u / T_u, s = S / C_u (S = stalls_l3), T_o = max(0, T_cpu − T_u) (kernel và chi phí khởi động), **T_norm2 = (C_u − S)/f_ref + S/f_u + T_o·f_u/f_ref**, f_ref = 1.69 GHz. Phần kernel được quy đổi theo xung nhịp user (giả định kernel chạy cùng xung nhịp).
- **Thiết kế:** BNPPNB, `--reps 5` (10 lần mỗi cặp mỗi cấu hình), quạt bật, power profile performance. Loại khỏi mọi giả thuyết C: các cặp có median thời gian CPU ở B dưới 50 ms. Độ phân tán: rMAD = 1.4826 × MAD / median (vững hơn W90 khi n = 10).
- **Giả thuyết đăng ký trước:**
  - **C1 (bất biến, tải tính toán/kernel):** với các cặp có s < 0.1 (median ở B), |ln(median T_norm2 B / median T_norm2 N)| < 5% ở ≥ 90% số cặp, và tương tự giữa P và N ở ≥ 90% số cặp.
  - **C2 (tải chờ RAM, s ≥ 0.1):** độ lệch |ln B/N| của T_norm2 nhỏ hơn của thời gian CPU và của cycles ở **mọi** cặp. (Dự kiến độ lệch vẫn có thể > 5%, vì độ trễ RAM tính theo ns cũng tăng khi xung nhịp ring giảm.)
  - **C3 (độ phân tán trong B):** rMAD(T_norm2) < rMAD(thời gian CPU) ở ≥ 90% số cặp.
  - **C4 (verdict xuyên cấu hình):** TL = r × median của thước đo ở N (cấu hình tham chiếu), chấm bằng một lần chạy ở B; tỉ lệ sai trung bình qua r ∈ {0.90, 0.95, 1.05, 1.10}. **T_norm2 chấm ở B có tỉ lệ sai ≤ 2 × tỉ lệ sai của thời gian CPU chấm ở N** (đường cơ sở tốt nhất từ H7), và nhỏ hơn cycles chấm ở B (đường cơ sở kiểu Dietrich & Kostka).
  - **C5 (lặp lại H8):** chấm lại khi PL1 giảm TLE oan ở r = 1.05 (so với median không PL1 ở B) xuống dưới 10%.
  - Thăm dò (không phải giả thuyết): biến thể dùng stalls_l2; các bài Python có vòng lặp thuần.
- **Tra cứu tiền lệ (03/12, tìm nhanh qua web, mới đọc tóm tắt, chưa đọc toàn văn):**
  - **T_norm v2 về bản chất là mô hình "stall time" đã có trong tài liệu DVFS** (dự đoán thời gian chạy ở xung nhịp khác: T = chu kỳ tính toán × chu kỳ đồng hồ + T_memory). Các biến thể đã biết: stall time (bỏ qua phần tính toán chồng lên thời gian chờ miss, nên **dự đoán thừa ở xung nhịp thấp**), leading loads, CRIT, CRIT+BW (Miftakhutdinov et al., MICRO 2012; TR-HPS-2014-004), Su et al. (USENIX ATC 2014, ước lượng leading loads trên CPU thương mại), Rountree et al. (dự đoán hiệu năng khi DVFS). **Hệ quả: mô hình không phải đóng góp mới.** Điểm có thể mới: **áp dụng mô hình DVFS để chuẩn hoá thời gian chấm trong OJ vì công bằng**, so sánh với đường cơ sở cycles/instructions của Dietrich & Kostka, và đánh giá theo ρ và verdict xuyên cấu hình. Cần trích dẫn các tài liệu DVFS trên. Hạn chế đã biết của stall time cũng giải thích vì sao các cặp chờ RAM lệch.
  - **Dietrich & Kostka, "Virtual Time Measurement in Programming Contests"**, Olympiads in Informatics 19 (2025) 27–33: đo thời gian dựa trên số lệnh (bộ đếm phần cứng: cycles, instructions), đã dùng thực tế trong các kỳ thi lập trình ở Ba Lan.
  - **DOMjudge** (hướng dẫn chấm) đã khuyến nghị **tắt frequency scaling và Turbo Boost**. Như vậy khuyến nghị "tắt turbo" là thực hành đã có; đóng góp của đề tài là **định lượng** (ρ, chi phí so với chấm nhiều lần, shift theo loại tải giữa các ngôn ngữ) chứ không phải chính khuyến nghị.
  - **Chưa tìm thấy** tài liệu nào về: nhiễu chéo giữa các bài nộp qua giới hạn công suất PL1; chấm lại dựa trên cờ PL1 đọc từ MSR; hệ số giới hạn thời gian phụ thuộc loại tải. Mới tìm nhanh, cần tìm kỹ hơn (Google Scholar; issue tracker của Codeforces, DOMjudge, CMS) trước khi khẳng định là mới.
- **Kết quả đợt xác nhận** (`confirm/r_confirm.jsonl`, 03/12 19:18–20:01, quạt bật, cả 2040 lần chạy ở profile performance, BNPPNB, 10 lần mỗi cặp mỗi cấu hình, 0 lỗi, turbo đã khôi phục; phân tích `confirm/analyze_confirm.py`; 65/68 cặp, loại 3 cặp dưới 50 ms):

  | GT | Kết quả | Kết luận |
  |---|---|---|
  | C1 | s < 0.1: \|ln T_norm2 B/N\| < 5% ở 39/47 (83%), P/N 32/47 (68%); median lệch T_norm2 1.3%, cycles 0.6%, cpu 74.6% | **Không đạt** |
  | C2 | s ≥ 0.1: T_norm2 lệch ít hơn cpu và cycles ở **18/18**; median lệch T_norm2 1.7%, cycles 14.9%, cpu 60.2% | **Ủng hộ** |
  | C3 | rMAD trong B: T_norm2 < cpu ở 57/65 (88%); median T_norm2 1.18%, cpu 2.77%, cycles 1.45% (N cpu 0.57%) | **Không đạt** (sát ngưỡng 90%) |
  | C4 | Tỉ lệ sai 1 lần chạy, TL theo median ở N: T_norm2 chấm ở B 0.076; cycles ở B 0.187; cpu ở N **0.007** | **Không đạt** (T_norm2 tốt hơn cycles nhưng kém xa chấm ở N) |
  | C5 | TLE oan ở r = 1.05: 66.9% → **2.9%** khi chấm lại theo cờ PL1 (1.65 lần chạy; 12 cặp) | **Ủng hộ** (lặp lại H8 lần thứ ba) |

  - **Nguyên nhân chính khiến C1 không đạt: tải quét bộ nhớ tuần tự bị giới hạn bởi băng thông.** 6/8 cặp không đạt là p1 t2 (sàng nguyên tố trên mảng 30 MB, lớn hơn L3): T_norm2 B/N 1.37–1.62 (P/N tới 1.83) trong khi s ≈ 0, vì prefetcher che các lần miss nên không có chu kỳ chờ L3, nhưng tốc độ vẫn bị giới hạn bởi băng thông RAM. **Đúng là hạn chế mà tài liệu đã nêu cho các mô hình stall time tuyến tính** (Miftakhutdinov et al.: bỏ qua prefetch/băng thông; đề xuất CRIT+BW). Hai cặp còn lại là e3_py_A (lệch 6–7%). Nếu bỏ nhóm quét bộ nhớ thì T_norm2 lệch dưới 5% ở hầu hết các cặp (thăm dò, không phải kết quả đăng ký trước).
  - **T_norm2 ở chế độ P lệch nhiều hơn B** (P/N): ở P chip chạy 4.3 GHz, khác N nhiều hơn B (3.6–3.7 GHz), nên sai số mô hình lớn hơn.
  - **C4 cho thấy giới hạn thực tế:** ngay cả lệch hệ thống 1–3% cũng đủ đổi verdict của các bài sát ngưỡng (r = 0.95/1.05). Với nhóm chờ RAM (s ≥ 0.1), T_norm2 ở B sai 4.2% so với cycles 43.6%, nhưng vẫn kém cpu ở N (1.0%).
  - **Kết luận tổng hợp về T_norm:** mô hình DVFS stall time cải thiện rõ so với cycles (đường cơ sở kiểu Dietrich & Kostka) với chương trình bị giới hạn bởi độ trễ bộ nhớ, và giảm độ phân tán trong B khoảng 2.3 lần so với thời gian CPU; nhưng **không thay thế được việc cố định xung nhịp** để có verdict đúng, và hỏng với tải bị giới hạn bởi băng thông. Hướng mở rộng: thêm thành phần băng thông (kiểu CRIT+BW), nhưng phải kiểm chứng trên dữ liệu mới.
  - **Khuyến nghị thực tế rút ra từ cả ba đợt (pilot, đánh giá, xác nhận):** (1) chấm với **xung nhịp cố định** (tắt turbo): verdict ổn định nhất với chi phí thấp hơn chấm nhiều lần (H7); (2) nếu phải bật turbo: **đọc MSR PL1 và chấm lại khi lần đầu TLE và PL1 bật** (H8 và C5: TLE oan từ 67–83% xuống 3–8%); (3) **không dùng hệ số TL chỉ theo ngôn ngữ**: lệch do cấu hình phụ thuộc loại tải (pilot H4 và độ nhạy xung nhịp); (4) instructions chỉ dùng được cho C++ (và Python khi hot loop nằm trong mã C).

### 15.7 Tra cứu kỹ hơn và chuẩn bị T_norm3 (03/12/2026 tối)
- **Tra cứu (tìm qua web, mới đọc tóm tắt):**
  - **Mareš, "Fairness of Time Constraints", Olympiads in Informatics 5 (2011) 92–102**: công trình trực tiếp về công bằng của giới hạn thời gian; theo một bài năm 2021 trích dẫn lại, nhiễu thời gian ngẫu nhiên thường chỉ vài chục ms. Báo cáo **phải** trích dẫn và so sánh. Thêm: Blackham & Mareš, "A New Contest Sandbox" (isolate), OI 6 (2012) 100–109; bài tổng quan về hệ thống chấm, OI 15 (2021) 37–52.
  - **Không tìm thấy** công trình về nhiễu giữa các job liên tiếp qua PL1 (chỉ có nghiên cứu nhiễu giữa job trong HPC: mạng, I/O; và một ghi chép cá nhân trên GitHub). **Không tìm thấy** công trình dùng MSR 0x64F để quyết định chấm lại. Cộng đồng Intel lưu ý: **0x64F không ghi nhận mọi kiểu giới hạn xung nhịp** (ví dụ CEP trên 265K); nên đối chiếu với **MSR_PKG_PERF_STATUS (0x613)**, bộ đếm tích luỹ thời gian bị RAPL giới hạn; ý nghĩa bit khác nhau giữa các đời CPU (cần đối chiếu Intel SDM Vol. 4).
  - **Hệ số thời gian theo ngôn ngữ** (SWERC: Java ×1.5, Kotlin ×2, Python ×3; nhóm Codeforces: Java 1.5, Python 3 ×5, PyPy ×3; ICPC trên CodeChef: không có hệ số) là **quy ước của ban tổ chức**; không tìm thấy nghiên cứu hiệu chỉnh từ dữ liệu. Một blog Codeforces lập luận rằng một hằng số chung giữa các ngôn ngữ là không thực tế.
- **Thành phần băng thông ghi (T_norm3):** vòng lặp sàng là chuỗi lệnh ghi nhảy bước; bị giới hạn bởi bộ đệm ghi đầy (`resource_stalls.sb` = `exe_activity.bound_on_stores`: p1 C++ A t1 57%, t2 79% chu kỳ), không phải chờ L3 (≈0.5%). Phần ghi phải đi tới RAM: m_rfo = `ocr.demand_rfo.l3_miss` / `offcore_requests.demand_rfo`: t1 0.16, t2 0.78. Ước lượng phần chờ ghi RAM = sb × m_rfo: t1 9%, t2 62% chu kỳ (khớp với e = 0.96 và 0.54 trên pilot).
- `runner.py` (bản trước: `runner.py.bak8`): EVENTS = cycles, instructions, ref-cycles, task-clock, stalls_l3, **resource_stalls.sb, ocr.demand_rfo.l3_miss, offcore_requests.demand_rfo** (bỏ stalls_l2); kiểm tra 68 cặp: 100% running, không thiếu giá trị. Sampler đọc thêm **MSR 0x613** (trường `during.rapl_thr_ticks`; chỉ khi chạy bằng root; nhánh root chưa kiểm tra).
- **T_norm3** (đăng ký trước): M = min(C_u, S_l3 + S_sb·m_rfo); **T_norm3 = (C_u − M)/f_ref + M/f_u + T_o·f_u/f_ref** (các ký hiệu khác như T_norm2; f_ref = 1.69 GHz; m_rfo = 0 nếu không có RFO).
- **Đợt xác nhận 2** (dữ liệu mới, cùng thiết kế với đợt 1: confirm.json, BNPPNB, `--reps 5`, quạt bật, profile performance; ra `confirm/r_confirm2.jsonl`). Loại các cặp có median cpu ở B dưới 50 ms. **Giả thuyết đăng ký trước:**
  - **D1:** |ln(median T_norm3 B / median T_norm3 N)| < 5% ở ≥ 90% số cặp (gồm cả các cặp quét bộ nhớ).
  - **D2:** với 6 cặp p1 t2 (quét bộ nhớ), độ lệch B/N của T_norm3 nhỏ hơn của T_norm2 ở cả 6 cặp, và < 10%.
  - **D3:** lặp lại C4 với T_norm3: tỉ lệ sai một lần chạy ở B ≤ 2 × tỉ lệ sai của thời gian CPU chấm ở N.
  - **D4:** chấm lại theo cờ (PL1 ≥ 50% ở 0x64F **hoặc** rapl_thr_ticks > 0) giảm TLE oan ở r = 1.05 xuống dưới 10%. Thăm dò: mức đồng thuận giữa hai cờ.
  - Thăm dò: lặp lại C1 với T_norm2 trên dữ liệu mới.
- **Báo cáo** (03/12 tối): Claude Docs "Báo cáo: Verdict công bằng trong hệ thống chấm bài trực tuyến" https://claude.ai/artifact/WKpoC8tfwNgVMSnmwjsHDP (§1–§11, 2 biểu đồ; §8 có chỗ chờ kết quả T_norm3; một comment hỏi người dùng có giữ T_norm3 không nếu không kịp chạy).
- `confirm/analyze_confirm2.py`: kiểm định D1–D4 đúng như đăng ký; đã chạy thử trên dữ liệu đợt 1 với bộ đếm giả (D4 tái tạo đúng C5: 66.9% → 2.9%). Chưa có dữ liệu thật của đợt 2.
- **Kết quả đợt xác nhận 2** (`confirm/r_confirm2.jsonl`, 03/12 20:38–21:27, quạt bật, 2040 lần chạy, 0 lỗi, toàn bộ performance, turbo đã khôi phục; 65/68 cặp):
  | GT | Kết quả | Kết luận |
  |---|---|---|
  | D1 | T_norm3 B/N < 5% ở 54/65 (83%); median lệch T_norm3 1.3%, T_norm2 1.6%, cycles 2.7% | **Không đạt** |
  | D2 | p1 t2: T_norm3 B/N 1.02–1.11 so với T_norm2 1.12–1.61; nhỏ hơn T_norm2 ở 6/6, < 10% ở 5/6 (p1_java_B 11.3%, p1_cpp_B 10.1%) | **Không đạt** (sát ngưỡng; hướng cải thiện rõ) |
  | D3 | Sai 1 lần chạy: T_norm3/B 0.068, T_norm2/B 0.083, cycles/B 0.188, cpu/N 0.008 | **Không đạt** |
  | D4 | TLE oan r = 1.05: 68.3% → 3.7% (1.66 lần chạy, 9 cặp) | **Ủng hộ** (lặp lại lần thứ 4) |
  - **Thăm dò:** (1) T_norm3 **chỉnh quá tay với tải chờ RAM có nhiều lệnh ghi** (e2_cpp_A t2: B/N 0.754 so với T_norm2 0.905; e2_java_A t2 0.859): có lẽ chu kỳ chờ bộ đệm ghi và chờ L3 chồng lên nhau nên cộng S_l3 + S_sb·m_rfo bị đếm hai lần. Không sửa trên dữ liệu này (sẽ là tự xác nhận). (2) Các cặp còn lại không đạt là e3 Java/Python (kernel 18–40%, lệch 5–7%) và p2_java_A t1 (5.2%): phần kernel/JIT. (3) **MSR 0x613 đọc được nhưng luôn bằng 0** ở cả 2040 lần chạy, kể cả 583 lần PL1 ≥ 50%: trên i5-1240P bộ đếm này không tăng; cờ dùng được là 0x64F. (4) C1 lặp lại với T_norm2: 37/47 (79%), khớp đợt 1 (83%).
  - Ghi chú: `analyze_confirm.py` không chạy được trên dữ liệu đợt 2 vì thiếu `stalls_l2` (đã bỏ khỏi EVENTS); không ảnh hưởng D1–D4.
- **Quyết định của người dùng (03/12 tối):** dừng ở T_norm3, không chạy đợt xác nhận 3. Hiện tượng đếm hai lần (chờ ghi chồng chờ L3) chỉ ghi vào phần hướng tiếp theo của báo cáo.

### 15.8 Gia cố hệ thống `oj/` cho contest (04/12/2026, Claude Code, nhánh `oj-contest`)
- **Bảo mật:** compile trong isolate (box = box chạy + 100; giới hạn bộ nhớ/tiến trình/thời gian/fsize); bỏ `--full-env` (chỉ PATH, HOME, LANG); mount `/etc/alternatives` (ld, java là symlink vào đó); `--fsize` + verdict **OLE** (C++: SIGXFSZ; Python bỏ qua SIGXFSZ nên nhận theo kích thước stdout); `/sys` chỉ khi bật perf; daemon `oj hwd` (root, chỉ đọc MSR 0x64F và RAPL qua Unix socket) để worker không cần root.
- **Contest/độ tin cậy:** profile `contest` (dừng ở test sai đầu tiên, sandbox 1.1 × TL + 0.2 s, tắt perf và sampler); job có lease/heartbeat/attempts (worker chết → worker khác chấm lại; quá 3 lần → error; worker mất lease không ghi đè kết quả); flock mỗi box; `oj worker --box --cpu --compile-box --id --lease`; SQLite WAL; migrate tự động bảng jobs (DB thật đã migrate, 2160 runs nguyên vẹn). Sửa lỗi cũ: `oj judge` từng claim job cũ nhất thay vì job vừa tạo.
- **Phát hiện khi thử:** worker bị kill -9 để lại `isolate --run` mồ côi giữ box tới hết giới hạn wall (PDEATHSIG bị xoá khi exec binary setuid) → `--init` đợi tối đa 120 s.
- Kiểm thử: 41 test (`tests/test_hardening.py`, `tests/test_isolate.py` chạy isolate thật trên box 150/151/250/251: env không lộ, include /etc/passwd, compile bomb, OLE, không mạng, perf vẫn đo được, khoá box, contest WA/TLE/CE). Thử tay: 2 worker song song, kill -9 rồi cứu job.
- Chưa làm (#3–#6 của đánh giá): user/contest/scoreboard, Postgres, web/API, canary/hiệu chỉnh theo worker, deploy và thử tải.
- **#3 lớp kỳ thi** (04/12, nhánh `oj-contest`; phần gia cố đã commit `43195a1`): `oj/contest/` (service: user scrypt, contest, đăng ký, quy tắc nộp bài, chấm lại, finalize; scoreboard ICPC thuần: penalty, freeze, đồng hạng, giải đầu tiên); bảng users/contests/contest_problems/contest_participants/contest_submissions; jobs thêm user_id/priority/fair_seq (ưu tiên 10/5/0 và xoay vòng theo người dùng). CLI `oj user ...`, `oj contest ...`. 55 test. Thử tay: kỳ thi 3 thí sinh + admin, 2 worker, bảng xếp hạng đúng. Postgres để sang #6 (máy chưa có Postgres/psycopg; có podman).
- **#4 web/API** (04/12, nhánh `oj-contest`; #3 đã commit `37af8d8`): FastAPI trong `oj/.venv` (người dùng đồng ý cài từ PyPI: fastapi, uvicorn, python-multipart, httpx). `oj/web/`: API JSON `/api`, trang Jinja2 (thi, đề, nộp bài, bài nộp, bảng xếp hạng SSE, quản trị với hàng đợi/độ trễ/worker), phiên server-side (hash token), cookie HttpOnly+SameSite=Lax + kiểm tra Origin, CSP, giới hạn request 512 KB, chặn đăng nhập sai, cache bảng xếp hạng theo phiên bản. Đề bài `problems/p*/statement.md` (ví dụ đã kiểm bằng lời giải mẫu). `oj web`. 65 test; thử thật bằng curl với server + worker.
- **#5 sức khoẻ máy chấm** (04/12, nhánh `oj-contest`; #4 đã commit `607b552`): `oj/worker/health.py` + canary `compute`/`memory`; `oj calibrate [--reference]`, `oj health`; worker kiểm tra canary (khởi động, 25 job, 300 s), lệch hai lần → tự cách ly, đánh dấu job `suspect`, tự hoạt động lại; hệ số TL theo worker (trung bình nhân tỉ lệ canary, kẹp [0.67, 1.5], cảnh báo khi không đều); `oj contest borderline` và `rejudge --borderline/--suspect --policy`; chính sách `pl1_rerun` (chờ 30 s, `Decision.detail.wait_s`, engine chỉ ngủ khi chấm thật); profile `contest_turbo`; hw_state ghi thêm platform_profile/epp/ac_online. 75 test.
  - **Đo thật:** mốc box 1 (CPU 2) compute 174 ms, memory 490 ms, rMAD 0,85–0,91%; box 9 (không ghim) ×1,006/×1,012 (scheduler đặt lên P-core khi rảnh). Tải bận trên CPU 4–13: canary ×1,63/×1,32 → cách ly (khớp B5 của đợt đánh giá: tải trên core khác làm chậm). **Phát hiện ngoài dự kiến:** máy bị rút sạc, profile tự đổi performance → balanced, canary ×1,98 → cách ly. Lưu ý cho các đợt đo sau: cắm sạc và kiểm tra profile (runner.py đã chặn khi profile khác performance).
- **#6 triển khai + thử tải** (04/12 chiều, nhánh `oj-contest`; #5 đã commit `257a68a`; #6 commit `dd9106a`):
  - **PostgreSQL:** `oj/store/pg.py` bọc psycopg theo giao diện sqlite3 và dịch cú pháp riêng của SQLite (`?`→`%s`, `IS ?`, `INSERT OR IGNORE/REPLACE`→`ON CONFLICT`, `RETURNING id` cho `lastrowid`, bool→int). Schema PG sinh từ `schema.sql`. `claim_job` dùng `FOR UPDATE SKIP LOCKED`. Web dùng pool. `OJ_DB` nhận URL. Các truy vấn chỉ SQLite chấp nhận (`reference()`, `oj health`) đã viết lại theo SQL chuẩn. psycopg 3.3.9 + psycopg-pool trong `.venv`, extra `[pg]`.
  - **Nhiều máy:** bảng `sources` (sha1, content). Worker ở máy khác lấy mã nguồn từ DB về `data/sources/` của nó; test đọc từ `problems/` cục bộ. Build có trong DB nhưng thư mục thiếu thì biên dịch lại.
  - **deploy/:** `compose.yaml` (postgres:17-alpine + web; Caddy dùng `--profile https`), `Dockerfile.web` (python:3.13-slim, user 1001, read-only, cap_drop ALL), `oj-worker@.service` (instance = box, `/etc/oj/worker.env` + `worker-N.env`), `env.example` (`deploy/.env` có trong .gitignore). Đã chạy thật bằng podman compose: web trong container + worker trên host → AC, bảng điểm đúng. Đã tắt stack, container test và podman.socket; volume `oj_pgdata`, `oj_webdata` còn giữ.
  - **Test:** `tests/dbtest.py`; với `OJ_TEST_PG=...`, cả 75 test chạy trên Postgres (mỗi test một DB mới). Kết quả: SQLite 75 OK; PG 74 OK + 1 bỏ qua (migrate riêng của SQLite).
  - **Lỗi chỉ lộ ra khi thử tải (đã sửa):**
    1. SQLite: kết nối mở ở thread này, dùng ở thread khác → `check_same_thread=False`.
    2. Pool PG deadlock: dependency sync giữ kết nối qua nhiều lượt nhảy thread; mọi thread đều chờ pool, không còn thread nào để trả kết nối → `get_store` async (trả kết nối trên event loop) + giới hạn request đồng thời ở middleware (`OJ_WEB_INFLIGHT` 32 < pool 40 < threadpool 40; chờ quá 15 s → 503).
    3. JSON bảng xếp hạng (300 dòng) bị encode lại mỗi request (~15 ms) → cache bytes; p50 giảm 19 → 6,5 ms.
    4. `oj init` in ra URL kèm mật khẩu → `redact()`.
  - **Phát hiện môi trường:** `/mnt/sharedpartition` là **ntfs3** → SQLite WAL báo `disk I/O error` khi nhiều tiến trình cùng ghi. Thử tải SQLite đặt DB trên btrfs (`~/.cache`, đã xoá sau khi đo).
  - **Kết quả đo** (đều đo trên máy người dùng, 04/12; cắm sạc, profile balanced, VS Code mở → chỉ so sánh tương đối; 300 thí sinh, web 2 tiến trình, client 4 tiến trình; `oj-lab/load/load_2026-12-04.jsonl`, `server_cpu_2026-12-04.txt`):
    - Poll 5 s (~110 req/s), cả hai không lỗi:
      - SQLite: bảng điểm p50/p95 6,5/12,7 ms.
      - PG: bảng điểm p50/p95 7,8/16,6 ms.
    - Poll 2 s (~290 req/s): bảng điểm p99 SQLite 68 ms, PG 301 ms.
    - Poll 1 s (đặt ~600 req/s):
      - SQLite sập: 51 req/s, p50 8 s, web tốn 371 s CPU.
      - PG: 345 req/s, p50 0,29 s; web 156 s CPU (2 tiến trình bão hoà), postgres 50 s CPU.
    - Đăng nhập dồn 300 người: SQLite 2,7 s, PG 1,7 s.
    - Chấm 30 bài p1 trên PG: 1 worker 1,13 bài/s, 3 worker 2,77 bài/s. s/job tăng 0,86 → 1,01 s; nguyên nhân là giả thuyết (tài nguyên chung, turbo), chưa đo.
  - **Giả thuyết chưa kiểm:** SQLite sập ở 600 req/s có thể do checkpoint WAL không chạy xong khi lúc nào cũng có reader, làm WAL phình ra.
- **Thay đổi theo `oj_architecture.md` bản hợp nhất** (04/12 tối, nhánh `oj-contest`, commit 4639585):
  - **Node trong mỗi lần chạy:** cột `runs.node_id` (`host:boxN`, có migration cho cả SQLite và PG) và `extra.tl_ms`/`tl_source`/`tl_lang_mult`.
  - **TL theo (bài, ngôn ngữ):** bảng `lang_limits`, `oj/core/limits.py` (`choose_limit`, `resolve`), `oj limits compute|show|set|clear` (`oj/worker/reflimits.py`).
    - **Phát hiện khi đọc code:** chính sách `cpu_fixed` của kỳ thi dùng cùng TL cho mọi ngôn ngữ (`tl_mult` chỉ nới sandbox). Nay profile `contest`/`contest_turbo` có `tl_lang_fallback`.
    - Lời giải tham chiếu p1: `problems/p1/refs/{cpp,java,py}/pass/` (symlink tới bản A của pilot).
    - **Chạy thử `--dry-run`** (turbo bật, profile balanced, n = 3, một lời giải mỗi ngôn ngữ → chỉ minh hoạ): C++ 218 ms → TL 440; Java 253 ms → 510; Python 690 ms → 1380. Tỉ lệ Java/C++ ≈ 1.2 và Python/C++ ≈ 3.2, khác quy ước ×2/×3.
  - **`oj contest whatif <cid> <policy> [--retl]`:** replay bảng xếp hạng từ các lần chạy đã ghi. Chạy thử: đặt TL C++ = 440 ms thì p1_cpp_B (968 ms) đổi AC → TLE.
  - **Môi trường box:** `PYTHONHASHSEED=0`; Java `-Xms768m -Xmx768m -XX:+UseSerialGC -XX:-UsePerfData`. Ảnh hưởng tới thời gian chưa đo; số liệu Java trước và sau thay đổi không so sánh trực tiếp được.
  - **Test:** 87 (SQLite 87 OK; PG 85 OK + 2 bỏ qua). Đã kiểm tra migration `node_id` trên PG.
  - **Chưa làm** (mục 4 và 6 của đánh giá): chấm lại trên node khác; hệ số node theo loại tải.

### 15.9 Định nghĩa công bằng, contest demo, rà nhánh sudo (04/12/2026, Claude Code)
- **Tài liệu "Định nghĩa công bằng của verdict trong OJ contest"** (Claude Docs): https://claude.ai/artifact/5mmoRNuaHWhqY4skiEJBEa
  - Tầng 1 (đo): ρ = 2p(1−p), W90, verdict lật giữa các node.
  - Tầng 2 (chuẩn mực): TL theo (bài, ngôn ngữ) từ lời giải tham chiếu, có tính loại tải.
  - Bảng ánh xạ từ thước đo sang dữ liệu và lệnh `oj`.
  - Ngoài phạm vi, kèm bảng các kênh rò test ẩn: kênh verdict (khoảng log2(số loại verdict) bit mỗi bài nộp), file trong sandbox, `#include` lúc biên dịch, mạng và biến môi trường, ngoài hệ thống. Đã kiểm tra trong code: box được dọn và khởi tạo lại trước mỗi lần chạy; API chỉ trả verdict tổng.
- **`oj/scripts/demo_contest.py`** (`setup` rồi `oj worker --once --no-canary` rồi `show`):
  - Kịch bản: ba đội, chín bài nộp pilot ở các phút cố định, freeze 1 giờ.
  - `show` gồm: bảng điểm công khai và bảng admin, `limits show`, sau đó ba what-if:
    - `wall_fixed`;
    - "TL C++ cho mọi ngôn ngữ" (`cpu_fixed --retl`, đặt rồi xoá `lang_limits` tạm);
    - `median_of_k:k=3` (mọi bài đều undecided).
  - **Chạy thử** (DB scratch, 04/12, profile balanced; một lần nên chỉ minh hoạ):
    - 8/9 AC; p1_cpp_B của Bình bị TLE (khoảng 968 ms so với TL 1000 ms, sát biên).
    - Bảng điểm: Chi 3/125, An 3/127, Bình 2/113.
    - Kịch bản TL C++: p2_py_B của Chi đổi AC → TLE, An lên hạng 1.
- **Rà nhánh sudo của `oj experiment run`:**
  - Có sẵn:
    - Kiểm tra quyền ghi `no_turbo` trước khi chạy.
    - Đặt turbo trước khi đợi nguội ở mỗi đoạn.
    - Khôi phục giá trị ban đầu trong `finally` (cả khi có lỗi hoặc Ctrl-C).
    - Chown DB về `SUDO_UID`.
  - **Đã sửa:** SIGTERM (`kill`, `systemctl stop`) trước đây làm thoát mà không chạy `finally`. Nay SIGTERM được đổi thành KeyboardInterrupt. Chưa kiểm tra thực tế với root.
  - Comment trong plan đổi từ `sudo -E python3` sang `.venv/bin/python`, vì python3 của hệ thống có thể thiếu thư viện.
  - Test: 88 OK (SQLite).
- **Kết quả chạy bằng sudo** (người dùng chạy, 04/12):
  - **SELinux:** Enforcing. `--check` chạy đúng 4/4 cặp; `ausearch -m avc,user_avc -ts recent` → `<no matches>`.
  - **Plan thử ngắn:** turbo được đổi theo từng đoạn rồi khôi phục về 0; thử Ctrl-C (`sudo-smoke-2`, 3 lần chạy) cũng khôi phục về 0.
  - **`pilot-repeat-1`** (DB `oj/data/oj.sqlite`, 19:05–22:00, quạt bật, cắm sạc). Lần chạy đầu bị dừng ở đoạn `controlled`, sau đó chạy lại cùng id, nên DB có 5754 dòng:
    - `order_idx` 0–1433: lần bị dừng, profile **balanced**. **Loại khỏi phân tích.**
    - `order_idx` ≥ 1434: lần đầy đủ, BNNB, 4320 lần chạy, profile **performance**, 0 lỗi, 0 sai.
    - Bảng `runs` chỉ cho thêm dòng (append-only), nên khi phân tích phải lọc theo `order_idx`. Bản phân tích dùng bản sao DB đã xoá phần bị dừng (scratchpad).
    - **Đã sửa:** `run_plan` nay từ chối chạy nếu experiment id đã có lần chạy.
  - **H1 tái lập bằng lõi `oj/`**:
    - Phương pháp: dùng định nghĩa của `analyze_pilot.py`, mốc là median của chính từng cấu hình. Script kiểm chứng ra lại đúng số của pilot (ρ và hiệu W90 theo cặp +14.3 [12.9, 15.9]).
    - W90 turbo lớn hơn controlled ở **36/36 cặp**, hiệu trung bình **+10.0 điểm** (95% CI [8.5, 11.5]); pilot là +14.3.
    - W90 trung bình: turbo 14.9%, controlled 4.9% (pilot: 18.0% / 3.7%).
    - ρ turbo / controlled: @0.95 0.140 / 0.012; @1.05 0.252 / 0.051; @1.10 0.048 / 0.010.
    - PL1 bật ở 93% lần chạy turbo (pilot 89%). Median CPU turbo / controlled = 0.49 (như pilot).
  - **Giả thuyết, chưa kiểm** cho việc hiệu nhỏ hơn pilot:
    - Tỉ lệ PL1 cao hơn làm phân phối turbo ít hai mức hơn.
    - Profile performance (pilot không ghi profile).
    - Cờ JVM mới (SerialGC, Xms = Xmx).
  - **Lưu ý khi dùng `oj analyze --ref-profile controlled`:** đoạn turbo luôn nhanh hơn mốc, nên `mis` = 1 ở r < 1 chỉ phản ánh chênh lệch tốc độ giữa hai cấu hình, không phải nhiễu. `--tl rel` chưa có chế độ "median của chính cấu hình đó".

### 15.10 Thí nghiệm node nhân P/E cho đóng góp (D) (chuẩn bị 04/12/2026 tối, Claude Code)
- **Ý tưởng:** i5-1240P có nhân P (CPU 0–7, Golden Cove) và nhân E (CPU 8–15, Gracemont, mỗi cụm 4 nhân dùng chung L2). Đây là hai **loại node thật**, khác vi kiến trúc, có trên cùng một máy, nên không cần mô phỏng node.
  - Node P: box1 trên CPU 2. Node E: box4 trên CPU 12; CPU 13–15 để trống.
  - Cả hai node tắt turbo (xung nhịp cố định, như profile `contest`).
- **Câu hỏi:** TL đặt trên node P có chuyển được sang node E bằng một hệ số không? Ba cách so sánh: một hệ số từ canary (như hệ thống đang làm), một hệ số theo ngôn ngữ, hay phải có hệ số theo loại tải.
- **Hệ thống `oj/` đã thêm:**
  - Profile `node_p` và `node_e`.
  - `perf_cputype: core | atom` (mỗi loại nhân chỉ đếm trên PMU của chính nó; đã kiểm tra: PMU kia báo `<not counted>`).
  - `perf_workload: true` ghi thêm `ref_cycles` (ref-cycles:u) và `mem_stalls`. Trên nhân P là `cycle_activity.stalls_l3_miss`, trên nhân E là `mem_bound_stalls.load`; hai định nghĩa khác nhau nên chỉ so tỉ lệ s trong cùng một loại nhân.
  - Kiểm tra `boxN.cpus`: profile ghi `cpu` mà box không được ghim đúng CPU đó thì từ chối chạy, vì box không có dòng `cpus` sẽ chạy trên bất kỳ CPU nào mà không báo lỗi.
  - Plan có thêm trường `skip`; `--check` nay chạy mọi profile trong plan.
  - Bộ eval đưa vào `oj` (`problems/e1..e3`, `scripts/register_eval.sh`), cùng hai canary dạng bài nộp (`problems/canary`).
  - Test: 94 OK.
- **`--check` phía nhân P** (04/12, turbo đang bật, chạy một lần): 70/70 cặp (bài nộp, test) đúng, pct_running 100%. Phía nhân E chờ cấu hình box4.
- **Plan** `oj/experiments/plans/node_pe.yaml` (`node-pe-1`):
  - 68 cặp (pilot 36 + eval 32), cộng 2 canary.
  - Thứ tự đoạn P E E P E P P E, mỗi đoạn 4 lần chạy, tức 16 lần chạy mỗi node cho mỗi cặp.
  - Ước lượng thời gian khoảng 2–2,5 giờ (chưa đo phía nhân E).
- **Phân tích** `oj-lab/node/analyze_node.py`, viết trước khi có dữ liệu:
  - TL_P = r × median_P, với r ∈ {0.90, 0.95, 1.05, 1.10}. Oracle: r < 1 → TLE, r > 1 → AC.
  - Trên node E, so với TL_P × k. Các cách chọn k:
    - M0 = 1;
    - M1 = trung bình nhân E/P của hai canary, cắt vào [0.67, 1.5] như `tl_scale` (M1raw: không cắt);
    - M2 = hệ số theo ngôn ngữ;
    - M3 = mô hình loại tải theo từng lần chạy: ln k = a + b·s + c·q. Ở đây s = mem_stalls/cycles, q = tỉ lệ thời gian kernel = 1 − (ref_cycles/f_ref)/cpu; f_ref của mỗi node lấy từ e1_cpp_*/t2. Cả s và q đều do node E tự đo.
  - M2 và M3 fit theo kiểu bỏ ra một bài (leave-one-problem-out).
  - Thước đo: |ln(k/R)| với R = median_E/median_P; mis = tỉ lệ lần chạy đơn trên node E cho verdict khác oracle. Mức sàn: chỉ số tương tự với lần chạy đơn trên node P.
- **Giả thuyết đăng ký trước** (04/12, trước khi có dữ liệu node E):
  - **HN1:** mức chậm E/P không đồng đều: SD(ln R) qua các cặp > 0.10.
  - **HN2:** không hiệu chỉnh thì sai: M0 có mis ở r = 1.10 > 0.5.
  - **HN3:** một hệ số từ canary không đủ: mis của M1 > 2 × mức sàn P.
  - **HN4:** M3 tốt hơn M1 và M2: hiệu |ln(k/R)| và hiệu mis theo cặp, CI bootstrap 95% đều > 0.
  - **HN5:** M3 đạt nhất quán giữa hai node trong phạm vi nhiễu: mis của M3 ≤ 2 × mức sàn P.
  - Thăm dò, không phải giả thuyết: instructions E/P theo ngôn ngữ (cùng file chạy, cùng ISA); dự đoán C++ ≈ 1.
- **Hạn chế đã biết trước:** một máy; hai node dùng chung L3 và bộ điều khiển bộ nhớ; nhân E có thể nhận nhiều tác vụ nền hơn; mỗi node chỉ có một CPU; n = 16 mỗi node mỗi cặp.
- **Kết quả `node-pe-1`** (người dùng chạy 04/12 22:56 – 05/12 00:41, tắt turbo, cắm sạc, profile performance, quạt bật). 2240 lần chạy, đủ 8 đoạn, 0 lỗi, 0 sai, 0 cờ PL1, pct_running ≥ 99% ở mọi lần chạy. Đầu ra: `oj-lab/node/node-pe-1_analysis.txt`.
  - **Mức chậm E/P** trên 68 cặp: median 1.83, khoảng 1.35–2.87, SD(ln R) = 0.154.
    - Trong cùng một ngôn ngữ, chênh lệch lớn nhất/nhỏ nhất là 1.65 (C++), 2.07 (Java), 1.68 (Python).
    - Chậm nhất: e3_py_B (2.87), e2_java_B t2 (2.79), p3_py_B (2.4). Nhanh nhất: Java p2/p3 A (1.35–1.37), e1_cpp_A t2 (1.36).
    - Tương quan với đặc trưng loại tải yếu: corr(ln R, s_E) = 0.28, corr(ln R, q_E) = 0.19.
  - **Canary:** compute ×1.41, memory ×1.92, nên M1 thô = 1.646. `tl_scale` **cắt về 1.5** vì giới hạn SCALE_MAX. Hai canary lệch nhau 36%, nên cờ `uneven` (ngưỡng 10%) sẽ bật.
  - **So sánh các cách chọn k** (median |ln(k/R)| / mis trên node E; mức sàn trên node P = 0.014):
    - M0: 60% / 0.500.
    - M1 (bị cắt): 19.8% / 0.445. M1raw: 12.0% / 0.347.
    - M2 (theo ngôn ngữ): 10.2% / 0.300.
    - M3 (theo loại tải): 9.2% / 0.313.
  - **Giả thuyết:**
    - HN1 **ủng hộ** (0.154 > 0.10).
    - HN2 **ủng hộ** (1.00).
    - HN3 **ủng hộ** (0.445 so với ngưỡng 0.028).
    - HN4: M3 tốt hơn M1 thì **ủng hộ** (|ln| +9.0 điểm [5.7, 12.0]; mis +0.132 [0.071, 0.195]). M3 tốt hơn M2 thì **không đạt** (−0.4 điểm [−2.2, 1.3]; mis −0.013 [−0.060, 0.035]).
    - HN5 **không đạt** (0.313 so với 0.028).
  - **Thăm dò: instructions E/P = 1.0000** với C++ (khoảng 0.9988–1.0000) và Python (0.9967–1.0008); Java 1.0012 (0.91–1.03, do JIT). Số lệnh gần như không đổi giữa hai loại nhân, trong khi thời gian chênh 1.35–2.87 lần.
  - **Thăm dò (không đăng ký): chấm lại trên node P khi lần chạy trên node E sát TL** (`oj-lab/node/explore_rejudge.py`). Với k = M2:
    - δ = 10% → mis 0.129, 45% số lần chạy phải chuyển sang P;
    - δ = 20% → 0.054, 77%;
    - δ = 30% → 0.032, 90%.
    - Tỉ lệ chuyển sang P bị thổi phồng vì lưới r đặt mọi cặp trong khoảng ±10% TL; trong kỳ thi thật, phần lớn bài nộp nằm xa TL.
  - **Kết luận:**
    1. Hiệu chỉnh bằng một hệ số canary như hệ thống hiện tại là không đủ, và giới hạn [0.67, 1.5] còn làm kém đi.
    2. Hệ số theo ngôn ngữ và mô hình loại tải tuyến tính (s, q) tốt hơn canary nhưng ngang nhau, và vẫn sai khoảng 9–10% mỗi cặp, xa mức nhiễu. Với các loại node khác nhau nhiều như vậy, không hệ số nào làm verdict sát ngưỡng nhất quán được.
    3. Hướng khả thi (giả thuyết cần kiểm): (a) TL theo **loại node** (`oj limits compute` chạy trên từng loại node), hoặc (b) chấm lại các ca sát ngưỡng trên loại node tham chiếu, tức là kết hợp (C) và (D).
  - **Hạn chế:**
    - q ước lượng kém với lần chạy ngắn, vì chi phí khởi động bị tính như kernel (ví dụ e1_cpp_A t1, 25 ms, q = 0.59).
    - mem_stalls trên nhân E (`mem_bound_stalls.load`) khác định nghĩa với nhân P.
    - Một máy, hai node dùng chung L3.
- **TL theo loại node: giả thuyết đăng ký trước** (05/12, ghi trước khi chạy `oj-lab/node/analyze_pernode.py`). Dùng lại dữ liệu `node-pe-1`, không chạy thêm.
  - **Cách làm:** với mỗi cặp (bài, ngôn ngữ), bản A là lời giải tham chiếu, bản B là bài được chấm. TL = m × chi phí của A, với chi phí là median trên test chậm nhất (như `oj limits compute`). m = r × ρ_P, với ρ_P = chi phí B / chi phí A trên P.
  - **Ba cách đặt TL trên E:**
    - T1: tính lại TL từ A đo trên chính nhân E;
    - M1raw và M2: TL_P nhân với hệ số chuyển.
  - **Verdict:** mỗi test lấy một lần chạy, TLE nếu có test nào vượt TL. Mức sàn là chính verdict đó trên P.
  - **HT1:** T1 sai ít hơn M2 (CI bootstrap theo cặp của mis(M2) − mis(T1) > 0).
  - **HT2:** mis_E(T1) ≤ 2 × mức sàn P.
- **TL theo loại node: kết quả** (`oj-lab/node/node-pe-1_pernode.txt`, 18 cặp (bài, ngôn ngữ)):
  - mis trên E: T1 0.323, M1raw 0.379, M2 0.328; mức sàn P 0.008.
  - **HT1 không đạt:** mis(M2) − mis(T1) = +0.005 [−0.079, +0.087].
  - **HT2 không đạt:** 0.323 so với ngưỡng 0.016.
  - Nguyên nhân: tỉ lệ ρ = chi phí B / chi phí A **cũng đổi giữa hai loại nhân**: median |ln(ρ_E/ρ_P)| = 10.7%, lớn nhất 42% (e3_py), 36% (p3_py), 30% (p2_java). Sai số này ngang sai số hệ số của M2 (10.6%).
  - **Thăm dò (không đăng ký): ρ_E ≥ ρ_P ở 18/18 cặp** (kiểm định dấu, p ≈ 4·10⁻⁶).
    - Nghĩa là trên nhân E, bản chậm hơn (B: bảng băm, boxing, nhập xuất chậm, cấp phát nhiều) bị chậm thêm nhiều hơn bản tham chiếu A.
    - Hệ quả (giả thuyết): node yếu hơn **phạt nặng hơn lời giải kém hiệu quả**, kể cả khi TL được tính lại trên chính node đó.
  - **Kết luận cho (D)** (giả thuyết, cần nêu rõ là một máy và 18 cặp):
    - Trên hạ tầng có các loại node khác vi kiến trúc, verdict của bài sát ngưỡng phụ thuộc loại node, dù chuyển TL bằng cách nào: canary, ngôn ngữ, loại tải, hay tính lại từ lời giải tham chiếu.
    - Cách giữ công bằng là quyết định các ca sát ngưỡng trên **một loại node tham chiếu**: định tuyến hoặc chấm lại, tức là ghép (C) với (D). Một cách khác là dùng một nhóm node đồng nhất cho mỗi kỳ thi.


### 15.11 Định tuyến ca sát ngưỡng về node tham chiếu, thí nghiệm xác nhận node-pe-2 (05/12/2026, Claude Code)
- **Triển khai trong `oj`** (đóng góp (C) + (D)):
  - Mỗi worker khai báo loại node `--node-class` (ví dụ P, E) và loại tham chiếu `--reference-class`. Bảng `jobs` có thêm hai cột `node_class` và `parent_job`.
  - Một job có `node_class` chỉ được worker cùng loại nhận. Worker không khai báo loại chỉ nhận job không gắn loại.
  - Khi worker không phải loại tham chiếu chấm xong mà có một test đã chấm (AC hoặc TLE) có thời gian nằm trong ±`--route-margin` (mặc định 0.30) quanh TL đã nhân hệ số:
    - worker **xếp job chấm lại cho loại tham chiếu trước**, rồi mới kết thúc job của mình;
    - job mới được ưu tiên +1, và job mới nhất là job hiển thị, nên thí sinh chỉ thấy PENDING, không bao giờ thấy verdict tạm của E.
  - Worker có định tuyến cho chạy tới (1 + δ) × 1.1 × TL, để một lần chạy bị dừng vẫn nằm ngoài dải sát ngưỡng.
  - `oj health` hiện số job đã định tuyến theo trạng thái. Nếu không có worker tham chiếu nào chạy, các job này chờ.
  - **Giới hạn tl_scale nới từ [0.67, 1.5] thành [0.4, 2.5]**, vì ở node-pe-1 việc cắt về 1.5 làm mis tăng (0.445 so với 0.347). Worker cảnh báo khi hệ số bị cắt, hoặc khi node lệch mà không có định tuyến.
  - Test: `tests/test_nodes.py` (`Routing`), tổng 100 test đạt.
- **Chọn δ = 0.30 từ node-pe-1** (dữ liệu huấn luyện):
  - Sai số của hệ số canary (1.646) so với hệ số E/P riêng của từng ô: |ln| có median 12%, q80 19%, q90 28%.
  - δ = 0.30 phủ 87% số ô. Ở mức ô, thăm dò cho mis 0.050 so với sàn P 0.014, và 86% số ô được chuyển sang P (thiết kế r ∈ {0.90…1.10} cố ý đặt mọi bài sát ngưỡng).
- **Bộ xác nhận** `oj-lab/cset` (chương trình mới, không dùng để chọn bất kỳ tham số nào):
  - c1 sàng nguyên tố: A chỉ lưu số lẻ, mỗi số 1 byte; B sàng đầy đủ bằng int hoặc list, lưu lượng bộ nhớ gấp 8.
  - c2 giá trị xuất hiện nhiều nhất: A sắp xếp; B bảng băm (unordered_map, HashMap\<Integer,Integer\>, dict).
  - c3 nhân ma trận mod 2³²: A thứ tự i-k-j; B thứ tự i-j-k.
  - Mỗi bài có C++, Java, Python và hai bản A/B, tổng 18 bài nộp. Python chỉ chạy t1.
  - Đáp án lấy từ bản C++ A; đã kiểm chéo 30/30 lần chạy khớp. `--check` trên cả hai node đều đúng.
  - Plan `experiments/plans/node_pe2.yaml`: id node-pe-2, seed 11, cùng thiết kế PEEP EPPE, 4 lần lặp, nên mỗi ô có 16 lần chạy trên mỗi node.
- **Giả thuyết đăng ký trước** (05/12, trước khi chạy node-pe-2; script `oj-lab/node/analyze_confirm_node.py`):
  - **Cố định từ node-pe-1:**
    - δ = 0.30;
    - k = trung bình nhân tỉ lệ E/P của hai canary trong chính lần chạy, giới hạn trong [0.4, 2.5];
    - mọi bài nộp (cả A và B) đều được chấm;
    - TL_P = r × chi phí_P, với r ∈ {0.90, 0.95, 1.05, 1.10}; giới hạn trên E là TL_P × k;
    - mỗi test lấy một lần chạy, chạy theo thứ tự, dừng ở test TLE đầu tiên;
    - có định tuyến: nếu một test đã chấm nằm trong ±δ thì lấy verdict của một lần chấm trên P.
  - **HC1:** định tuyến sai ít hơn so với chỉ dùng hệ số canary (CI bootstrap theo 18 bài nộp của mis(none) − mis(route) > 0).
  - **HC2:** mis(route) − mis(sàn P) ≤ 0.05.
  - **HC3** (lặp lại phát hiện thăm dò 18/18): trong mỗi cặp (bài, ngôn ngữ), bản B chậm thêm trên E nhiều hơn A (ρ_E > ρ_P). Kiểm định dấu một phía trên 9 cặp, p < 0.05, tức cần ít nhất 8/9.
  - **Mô tả (không phải giả thuyết):** tỉ lệ bài được chuyển sang P, mis theo δ ∈ {0, 0.1, 0.2, 0.3, 0.4}, và mis khi giữ giới hạn cũ 1.5.
  - **Chạy thử script trên node-pe-1** (dữ liệu huấn luyện, chỉ để kiểm tra code): HC1 +0.307, HC2 0.038, HC3 18/18. Con số này không phải bằng chứng.
- **Kết quả node-pe-2** (05/12 11:49–12:34, profile performance, quạt bật, 1024 lần chạy, 32 ô, 0 lỗi, 0 turbo_mismatch, no_turbo đã khôi phục về 0; `oj-lab/node/node-pe-2_confirm.txt`):
  - Canary E/P: 1.407 và 1.921, nên k = 1.644, gần như trùng node-pe-1 (1.646).
  - mis trên E: không định tuyến 0.358, có định tuyến (δ 0.30) 0.086, sàn P 0.005. Nếu giữ giới hạn cũ 1.5 thì mis là 0.458.
  - **HC1 đạt:** +0.272 [+0.171, +0.369].
  - **HC2 không đạt:** 0.081 so với ngưỡng 0.05.
    - Toàn bộ phần dư đến từ 3 bài nộp có hệ số E/P vượt xa k × 1.3: c2_cpp_B 4.92 (unordered_map), c3_cpp_B 2.64 (i-j-k), c2_java_B 2.43 (HashMap). Với các bài này, mis vẫn là 0.47–0.50 và tỉ lệ chuyển sang P gần 0.
    - Trên E chúng chạy quá 1.3 × giới hạn, nên bị kết luận TLE chắc chắn, trong khi trên P là AC.
    - |ln(E/P / k)|: median 10%, lớn nhất 110%.
  - **HC3 không đạt:** 6/9, p = 0.25. Ngoại lệ là c2_py (−3%), c3_java (−18%), c3_py (−0.5%).
    - Phát hiện "B luôn chậm thêm trên E" ở node-pe-1 **không tổng quát hoá**; bỏ khỏi kết luận.
    - Điều còn đứng vững: tỉ lệ B/A đổi giữa hai loại nhân, có khi rất lớn (c2_cpp: 0.43 trên P so với 1.46 trên E, tức B nhanh hơn trên P nhưng chậm hơn trên E).
  - **Thăm dò, viết sau khi xem node-pe-2** (`oj-lab/node/explore_asym.py`, `node-pe-2_explore_asym.txt`): **định tuyến bất đối xứng** trên node chậm hơn.
    - Quy tắc: chuyển sang P mọi TLE trên E, và mọi AC có test ở mức ≥ (1 − δ) × giới hạn.
    - δ = 0.2: mis 0.0051 ở node-pe-2 (bằng sàn P 0.0051) và 0.0151 ở node-pe-1 (sàn 0.0157).
    - Lý do: E/P nhỏ nhất quan sát được (1.34) vẫn lớn hơn k × (1 − δ) = 1.32. Nên một AC trên E ở mức dưới 0.8 × giới hạn chắc chắn là AC trên P, còn TLE trên E thì không nói được gì.
    - Chi phí: trong thiết kế này mọi bài đều sát ngưỡng, nên khoảng 97% được chuyển sang P. Con số này không phản ánh tải thật của contest, nơi phần lớn bài là AC nhanh hoặc WA.
    - Đây là giả thuyết mới, cần một lần xác nhận khác trên chương trình mới.

### 15.12 Định tuyến một phía trên node chậm hơn, thí nghiệm xác nhận node-pe-3 (05/12/2026, Claude Code)
- **Triển khai trong `oj`:** `borderline_tests(result, margin, direction)` và `route_direction(scale)`.
  - **Node chậm hơn tham chiếu** (tl_scale > 1): chuyển sang P mọi TLE, và mọi AC có test ở mức ≥ (1 − 0.20) × giới hạn.
  - **Node nhanh hơn** (tl_scale < 1): đối xứng lại, tức chuyển mọi AC và mọi TLE ở mức ≤ 1.20 × giới hạn.
  - **Node chưa hiệu chuẩn** (tl_scale = 1): giữ dải ±0.30.
  - Node chậm hơn không cần chạy quá dải, vì mọi TLE đều được chuyển. Do đó dùng giới hạn sandbox thường của profile, không tốn thêm thời gian cho bài TLE.
  - `--route-margin` để trống thì dùng 0.20 cho quy tắc một phía và 0.30 cho dải đối xứng.
  - 102 test đạt.
- **Bộ xác nhận thứ hai** `oj-lab/dset` (chương trình mới, không dùng để chọn tham số nào):
  - d1 union-find: A dùng mảng; B dùng unordered_map, HashMap\<Integer,Integer\> hoặc dict.
  - d2 đếm chuỗi con độ dài 20 khác nhau trên chuỗi ACGT: A mã hoá 2 bit rồi sắp xếp; B dùng tập hợp chuỗi.
  - d3 knapsack 0/1: A một hàng; B bảng (n+1) × (W+1).
  - Đã kiểm chéo 30/30 lần chạy khớp; `--check` đạt 60/60 trên hai node.
  - Plan `experiments/plans/node_pe3.yaml`: seed 13, cùng thiết kế với node-pe-1 và node-pe-2.
  - Lúc soạn có một lỗi: thay kiểu sang int đã làm biến LCG của d3 C++ thành `unsigned int`. Lỗi được phát hiện nhờ đáp án sai và đã sửa trước khi sinh test.
- **Giả thuyết đăng ký trước** (05/12, trước khi chạy node-pe-3; script `oj-lab/node/analyze_confirm_node3.py`).
  - Mô phỏng giống node-pe-2. δ = 0.20 và quy tắc được cố định sau node-pe-2, nơi quy tắc này được tìm ra bằng thăm dò.
  - **HA1:** mis(một phía) − mis(sàn P) ≤ 0.01.
  - **HA2:** điều kiện tiền đề của quy tắc: min theo bài nộp của (E/P)/k ≥ 0.80. Ở node-pe-1 và node-pe-2 giá trị này là 0.82 và 0.81, **biên mỏng**.
  - **HA3:** quy tắc một phía sai ít hơn dải ±0.30 (CI bootstrap theo 18 bài nộp của mis(dải) − mis(một phía) > 0). Chạy thử trên node-pe-2 cho cận dưới đúng 0, tức không đạt; giả thuyết này phụ thuộc vào việc có bài lệch hệ số hay không.
  - **Mô tả:** tỉ lệ chuyển sang P trong thiết kế sát ngưỡng, và ở TL thực tế TL_P = 2 × chi phí_P(A) của cặp.
  - Chạy thử ở TL thực tế, node-pe-1 và node-pe-2: không định tuyến thì mis 0.028; quy tắc một phía cho mis 0, nhưng chuyển 31–34% số bài, phần lớn là bản B bị TLE.
- **Kết quả node-pe-3** (05/12 12:47–13:31, profile performance, quạt bật, 1024 lần chạy, 32 ô, 0 lỗi, 0 turbo_mismatch, no_turbo đã khôi phục; `oj-lab/node/node-pe-3_confirm.txt`):
  - Canary E/P: 1.411 và 1.923, nên k = 1.647 (ba đợt: 1.646, 1.644, 1.647).
  - mis trên E: không định tuyến 0.440, dải ±0.30 0.096, một phía 0.0089, sàn P 0.0089.
  - **HA1 đạt:** mis(một phía) − mis(sàn) = +0.0000.
  - **HA2 đạt:** min (E/P)/k = 0.923 (d2_cpp_A). Ở bộ dset, hầu hết chương trình chậm trên E hơn mức canary dự đoán: (E/P)/k từ 0.92 đến 1.82, lớn nhất là d3_py_A 3.0×.
  - **HA3 đạt:** mis(dải) − mis(một phía) = +0.088 [+0.022, +0.173].
  - **Cái giá:**
    - Trong thiết kế sát ngưỡng, 100% số bài được chuyển sang P, vì mọi bài trên E đều sát hoặc vượt giới hạn.
    - Ở TL thực tế (2 × chi phí_P(A)), 44% số bài được chuyển (chủ yếu là bản B bị TLE), trong khi không định tuyến thì mis đã là 0.
    - Nghĩa là lợi ích chỉ có ở ca sát ngưỡng, còn chi phí là chấm lại mọi TLE.
- **Tổng kết (D) qua ba đợt node** (một máy i5-1240P, P-core so với E-core cùng chip):
  1. Không hệ số đơn nào chuyển TL giữa hai loại nhân đủ chính xác: canary, theo ngôn ngữ, theo loại tải, hay tính lại TL từ lời giải tham chiếu trên chính node (node-pe-1; HN5, HT1, HT2 không đạt). Hệ số riêng của từng chương trình lệch tới 3× so với canary.
  2. Dải đối xứng ±0.30 giảm mis mạnh (HC1) nhưng chưa đủ (HC2 không đạt).
  3. Quy tắc một phía trên node chậm hơn đưa mis về đúng sàn P ở bộ chương trình mới (HA1–HA3 đạt). Điều kiện là mọi chương trình đều chậm hơn trên node đó ít nhất 0.8 × k; đã kiểm ở ba bộ với min 0.82, 0.81, 0.92.
  4. Chi phí là mọi TLE và mọi AC sát ngưỡng phải chấm lại trên node tham chiếu. Một hệ thống nhiều loại node vẫn cần đủ node tham chiếu cho phần tải đó; nếu không, dùng nhóm node đồng nhất.
  5. Phát hiện "B luôn chậm thêm trên E" không lặp lại (HC3).
  - **Hạn chế:** một máy, hai loại nhân cùng chip, dùng chung L3. Mỗi đợt 18 bài nộp. Verdict chỉ xét theo thời gian; MLE và WA không phụ thuộc node.
- **Báo cáo Claude Docs đã cập nhật** (05/12, https://claude.ai/artifact/WKpoC8tfwNgVMSnmwjsHDP):
  - Ngày; tóm tắt: 7 đợt, 72 bài nộp, (C) + (D), kết quả 5, T_norm là kết quả âm.
  - Hai mục mới: §9 hệ thống `oj` và §10 hạ tầng nhiều loại node (bảng tỉ lệ sai qua ba đợt, bảng giả thuyết, chi phí).
  - Khuyến nghị 7; hạn chế (12 bài, 72 bài nộp, giới hạn của thí nghiệm node).
  - Ba lỗi mới trong bảng lỗi; hướng tiếp theo.
  - Đánh số lại các mục 11–13 và sửa tham chiếu §10 thành §12.
- **Tra cứu cho (D), bổ sung vào báo cáo §2** (05/12; đã đọc toàn văn hai PDF):
  - Dietrich & Kostka (2025, OI 19, 27–33, DOI 10.15388/ioi.2025.02):
    - đo thời gian truyền thống cần "a uniform fleet of judging machines";
    - đếm lệnh không phụ thuộc máy (một chương trình chạy đúng 1 s trên máy tham chiếu dùng để quy đổi lệnh ra giây), nhưng "treated memory accesses as uniform".
  - Żytko & Badurowicz (2025, JCSI 34, 54–59): P-core nhanh hơn E-core 1,3–3,2 lần (Intel thế hệ 12–13); chênh lệch lớn nhất ở tải dấu phẩy động.
  - Chưa tìm thấy công trình về chấm lại hoặc định tuyến ca sát ngưỡng sang loại node tham chiếu trong OJ. Tìm kiếm chưa toàn diện.
  - Tiêu đề báo cáo đổi thành "…: đo nhiễu, chấm lại và máy chấm không đồng nhất".
- **Đối chiếu toàn văn tài liệu tham khảo** (05/12):
  - **Đã đọc toàn văn:**
    - Mareš 2011 (OI 5, 92–102);
    - Mareš & Blackham 2012 (OI 6, 100–109). Thứ tự tác giả là Mareš trước; báo cáo cũ ghi sai "T. Blackham".
    - Miftakhutdinov et al. MICRO 2012 (số trang 155–165 lấy từ bản ghi IEEE). CRIT+BW nằm trong chính bài này; báo cáo cũ ghi sai "CRIT+BW (2014)".
    - Su et al. USENIX ATC 2014, 205–210.
  - **Sửa sai:**
    - Mục "OI 15 (2021), 37–52" thực ra là Mareš, *Security of Grading Systems* (DOI 10.15388/ioi.2021.04), không phải bài tổng quan.
    - Câu "nhiễu ngẫu nhiên thường vài chục ms" gán cho Mareš 2011 không có trong bài, đã thay bằng nội dung đúng.
  - **Tiền lệ cần ghi nhận:**
    - Mareš 2011 đã đề xuất "repeat the measurement only if the value is near the time limit". Ý tưởng chấm lại khi sát TL **không mới**. Điểm mới của (C) là kích hoạt theo cờ MSR PL1, và của (C) + (D) là chấm lại trên loại node tham chiếu, có kiểm định.
    - Mareš 2011 thấy ghim CPU làm phương sai tệ hơn (kernel 2.6.37). Trên CPU hybrid ngày nay thì ghim là bắt buộc.
  - **Còn (\*):** Rountree et al. IGCC 2011, mới có metadata (DOI 10.1109/IGCC.2011.6008553), chưa đọc toàn văn.
- **Chạy thử định tuyến với worker thật** (05/12 15:56; DB `~/oj-route-demo.sqlite` giữ lại làm demo; contest demo 9 bài; turbo bật, vì TL của demo được đặt khi turbo bật, nên mọi lần chạy có cờ `turbo_mismatch`; không cần sudo):
  - Hiệu chuẩn 15 lần mỗi canary: box 1 compute 171 ms, memory 482 ms; box 4 compute 221 ms, memory 701 ms. Hệ số TL của E là 1,371 (`uneven`: compute 1,29 so với memory 1,45).
    - Khi turbo bật, hệ số E/P thấp hơn nhiều so với khi cố định xung nhịp (1,645), nên hệ số phải hiệu chuẩn đúng ở trạng thái máy sẽ dùng để chấm.
  - Worker E (`--node-class E --reference-class P`): 8/9 bài AC dưới 80% TL và được giữ. p1_cpp_B (đội Bình) AC trên E ở 1244/1371 ms = 0,91 TL nên không tự quyết; worker xếp job 10 cho P trước khi đóng job 3.
    - `oj contest subs demo` hiện PENDING trong lúc chờ.
  - Worker P: job 10 cho AC ở 878/1000 ms = 0,88 TL, thành kết quả cuối. `oj health`: "routed jobs: P done 1"; canary ok, 0 job đáng ngờ.
  - Lần chạy thử trước đó trên DB tạm (cũng turbo bật): cùng bài này bị TLE trên cả E (1496 ms) và P (1081 ms). Đây là một bài sát ngưỡng thật, verdict đổi giữa các lần chạy khi turbo bật. Quy tắc định tuyến xử lý đúng ở cả hai lần.
  - `oj status` nay hiện loại node, job gốc và worker của từng job.
  - Ghi chú: job 3 vẫn lưu verdict tạm (AC) của E; thí sinh và bảng điểm dùng job mới nhất, tức là job của P.

### 15.13 Rà soát điểm mới, bỏ hướng trùng, đăng ký giả thuyết chấm song song (10/12/2026, Claude Code)
- **Rà soát tiền lệ** (tra cứu 08–10/12; nguồn đọc qua tóm tắt hoặc trang công bố, chưa đọc toàn văn):

  | Kết quả của đề tài | Tiền lệ gần nhất | Đánh giá |
  |---|---|---|
  | Tắt turbo, chấm 1 lần (H1, H7) | IOI 2025 (trang grading environment: tắt Turbo Boost, HT, CPU scaling), DOMjudge | Đã có; chỉ định lượng |
  | Chấm lại thích ứng theo CV (H9) | Mareš 2011 (đo lại khi gần TL) | Đã có; kết quả âm |
  | T_norm (H6, C1–C4, D1–D3) | Stall time, leading loads (Su 2014), CRIT+BW (Miftakhutdinov 2012) | Áp dụng mô hình có sẵn; kết quả âm |
  | Hệ số theo loại tải từ bộ đếm (M3, HN4) | PIE (Van Craeynest và cộng sự, ISCA 2012), Intel Thread Director | Cùng họ; không tốt hơn hệ số theo ngôn ngữ |
  | Nhiễu chéo PL1 giữa các bài liên tiếp; chấm lại theo cờ MSR 0x64F (H8, C5, D4) | Không tìm thấy | Mới; chỉ đáng kể trên máy PL1 thấp (laptop 15 W; i7-12700 PL1 mặc định 65 W, i7-12700K 125 W) |
  | Một hệ số không chuyển được TL giữa hai vi kiến trúc | Nguyên lý: PIE (tốc độ lõi lớn/nhỏ theo loại tải). Trong OJ, gate: #216 (mở 12/11/2026, còn mở): hiệu chỉnh bằng lời giải mẫu thuộc nhiều loại tải (tính toán, rẽ nhánh, truy cập ngẫu nhiên, quét bộ nhớ); "If the profiles disagree beyond a tolerance, one coefficient would be unfair", khi đó coi là nhóm máy riêng; PR #390 (22/11/2026) cài đặt phần hiệu chỉnh và kiểm tra steal/throttling; #562 (06/12/2026, đóng cùng ngày qua #563): "a limit carried from another machine through k is wrong for some solutions whatever k is", bỏ k, lấy TL từ lời giải AC chạy trên chính máy chấm | **Đã có**: gate ghi nhận trước (#216 ngày 12/11/2026; HN3 của đề tài có kết quả 05/12, độc lập). Trích gate như công trình cùng thời (sửa 10/12 theo phản biện) |
  | Quy tắc một phía về node tham chiếu, điều kiện tiền đề (E/P)/k ≥ 1 − δ và stress test của nó | Mareš 2011 (cùng máy); máy đồng nhất (DOMjudge, Dietrich & Kostka); gate không nhắc nhân P/E, định tuyến hay chấm lại trên máy tham chiếu | Mới; đóng góp chính. IOI 2025 chấm trên i9-13900H (6P + 8E), tài liệu không nói cách xử lý nhân E |
  | Chấm song song nhiều worker trên một máy | Mareš 2011 (+20% khi chấm song song), Bubble-Up (Mars và cộng sự, MICRO 2011), giai thoại Codeforces "bài TLE được chạy lại ở chế độ độc quyền" (bình luận người dùng, chưa xác minh), DigitalOcean 10–30% (giai thoại) | Hiện tượng đã biết; chưa thấy ai đo theo verdict và loại tải trên máy lai cố định xung nhịp, hay kiểm định quy tắc chạy lại nào và chi phí |

- **Bỏ hai hướng đề xuất ngày 08/12:**
  - "Hệ số riêng từng bài từ bộ đếm, trộn hai canary theo tỉ lệ chờ bộ nhớ": trùng với M3 đã kiểm định ở node-pe-1 (HN4 so với M2 và HN5 không đạt), và cùng họ với PIE.
  - "Coi TLE rất xa ngưỡng trên node chậm là kết quả cuối": để biết TLE xa ngưỡng, E phải chạy tới c·TL_E với c ≥ max (E/P)/k ≈ 3, tức tới khoảng 3·k ≈ 5 TL_P, trong khi chấm lại trên P chỉ tốn khoảng 1 TL_P. Không có lợi.
- **Ước lượng dung lượng khi thêm worker nhân E** (mô tả, tính từ số đã đo, chưa đo trực tiếp): G = 1 + (1 − f)·n_E / (k_eff·n_P), f = tỉ lệ chuyển sang P (0,31–0,44 ở TL = 2 × chi phí A), k_eff = trung bình E/P theo bài nộp (node-pe-2 1,99; node-pe-3 2,02; dùng 2,0). Giả định: mỗi nhân P một worker (SMT tắt như IOI), lần chấm lại tốn như một lần chấm, chạy song song không làm chậm (giả định này là HM1 dưới đây).
  - i5-1240P (4P, 8E): 1,56–1,69× (không định tuyến 2,00×, nhưng không công bằng).
  - i9-13900H (6P, 8E): 1,37–1,46× (1,67×).
  - i7-12700 (8P, 4E): 1,14–1,17× (1,25×).
- **Giả thuyết đăng ký trước cho `node-mc-1`** (10/12, trước khi viết code và trước khi có dữ liệu):
  - **Thiết lập:** đo trên box 1 (CPU 2, nhân P), tắt turbo (profile như `node_p`). Ba điều kiện:
    - Q: máy rảnh (như các đợt trước);
    - LP: 3 worker tải trên CPU 0, 4, 6 (mỗi nhân P vật lý một worker; CPU 1, 3, 5, 7 là luồng SMT anh em, để trống);
    - LA: LP + 8 worker tải trên CPU 8–15.
  - Worker tải chạy liên tục các bài nộp chọn ngẫu nhiên từ cùng bộ chương trình (như dòng bài nộp trong kỳ thi), bắt đầu 20 s trước khi đo và chạy suốt đoạn; kết quả của worker tải không vào phân tích verdict, chỉ ghi số lần chạy để tính thông lượng.
  - Thứ tự đoạn Q LP LA LA LP Q Q LP LA LA LP Q, mỗi đoạn 4 lần → 16 lần chạy mỗi ô mỗi điều kiện. Đợi nguội trước mỗi đoạn như cũ (tới 60 °C).
  - Bộ chương trình: cset + dset (36 bài nộp, Python chỉ t1) + 2 canary, seed 17. Hai bộ này đã dùng cho câu hỏi P/E nhưng chưa dùng cho câu hỏi chạy song song.
  - Ghi cờ PL1 (MSR 0x64F) mỗi lần chạy; lần chạy có PL1 ở ≥ 50% mẫu tính là "có PL1".
  - **HM1 (chậm khi chạy song song):** median theo ô của median(t_LA)/median(t_Q) ≥ 1,03, chỉ dùng các lần chạy không có PL1. Nếu hơn một nửa số lần chạy ở LA có PL1, HM1 tính trên LP và ghi rõ là máy bị giới hạn công suất.
  - **HM2 (không đều theo loại tải):** SD theo ô của ln(t_LA/t_Q) > 0,05, và tương quan giữa ln(t_LA/t_Q) với s_Q = stalls_l3/cycles (đo ở Q) có r > 0,5.
  - **HM3 (ảnh hưởng verdict):** TL đặt theo Q (TL = r × cost_Q(s), r ∈ {0,90; 0,95; 1,05; 1,10}; mô phỏng một lần chấm như worker, dừng ở TLE đầu tiên): mis(LA) − sàn(Q) > 0,05.
  - **HM4 (quy tắc một phía với chế độ độc quyền):** verdict ở LA chỉ là kết quả cuối khi AC và mọi test dưới 0,8 × TL (δ = 0,20 như (D)); còn lại chấm lại ở Q. mis(một phía) − sàn(Q) ≤ 0,01.
  - **Mô tả (không phải giả thuyết):** tỉ lệ phải chạy lại ở TL thực tế (2 × chi phí A); thông lượng tương đối G_mc = 1 / (σ/K + f) so với một worker chạy riêng (σ = median mức chậm, K = số worker, f = tỉ lệ chạy lại độc quyền; mỗi lần chạy lại độc quyền chiếm cả máy).
  - **Diễn giải định trước:** nếu HM1–HM3 không đạt, kết luận là với máy chấm cố định xung nhịp, chạy nhiều worker trên một máy không làm verdict kém nhất quán; đây cũng là kết quả dùng được cho người vận hành.
  - **Việc cần làm:**
    1. Thêm `box10.cpus = 8` … `box17.cpus = 15` vào `/usr/local/etc/isolate` (sudo).
    2. `oj/experiments/load.py` (worker tải) và trường `load` trong profile; `run.py` bật/tắt tải theo đoạn và ghi `load` vào `extra`.
    3. Profile `node_p_lp`, `node_p_la`; plan `experiments/plans/node_mc1.yaml`.
    4. `oj-lab/node/analyze_mc1.py`, viết và commit trước khi chạy.
    5. `--check`, rồi chạy bằng sudo (ước lượng 2,5–3 giờ).
    6. Phân tích, cập nhật báo cáo.
- **Quyết định của người dùng (10/12, sau khi tra thêm):**
  - `node-mc-1` **không chạy như một đóng góp**. Chạy song song làm lệch verdict và cách chạy lại khi máy rảnh đã được biết trong thực tế: issue #88 của judge qhhoj ("contest-time TLEs pass when rejudged on a quiet judge", đề xuất không chạy nhiều worker hơn số nhân vật lý); CMS khuyến nghị mỗi worker một máy; Mareš 2011. HM1–HM4 ở trên bị huỷ. Giả định "chạy song song không làm chậm" của ước lượng dung lượng chỉ ghi ở phần hạn chế; nếu đo thì chỉ là kiểm tra trên máy này.
  - **Quy tắc trình bày:** giả thuyết đã có tiền lệ không trình bày như giả thuyết; tiêu chí áp dụng như nhau cho giả thuyết đạt và không đạt. Giữ số đo khi nó phụ thuộc máy hoặc được dùng cho kết luận khác (đường cơ sở). Báo cáo có một dòng công khai danh sách các giả thuyết bị bỏ nhãn; kết quả đầy đủ vẫn ở mục 15 và git.
  - **Còn là giả thuyết trong báo cáo:** H8, C5, D4 (chấm lại theo cờ PL1); H2' (PL1 ảnh hưởng mọi ngôn ngữ); phần Java/Python của H3'; HN3, HT1, HT2, HC1, HC2, HA1–HA3 (đóng góp D).
  - **Chỉ giữ số đo (bỏ nhãn):** H1, H7 (đường cơ sở turbo), HN1 (E/P không đều). **Một đoạn, không bảng:** T_norm (H4', H6, C1–C4, D1–D3; sai số 1–3% khớp LL-MAB 2,7%), M3 (HN4, HN5). **Bỏ:** H5, H9, HC3.
  - Báo cáo sắp lại: §6 "Đường cơ sở trên máy đo"; §8 còn một đoạn; bỏ §11 cũ; Khuyến nghị §11, Hạn chế §12, Tài liệu §13; bỏ khuyến nghị về giãn cách.

### 15.14 Thử phá điều kiện an toàn của định tuyến một phía: đăng ký node-stress-1 (10/12/2026, Claude Code)
- **Vì sao:** quy tắc một phía (15.12) chỉ an toàn khi mọi chương trình có (E/P)/k ≥ 1 − δ = 0,80. k lấy từ hai canary: tính toán trong thanh ghi (E/P 1,41) và chuỗi nạp phụ thuộc 64 MB ở DRAM (1,92). Chưa canary nào có chuỗi nạp phụ thuộc nằm trong L1 hoặc trong khoảng giữa hai L2.
- **Cơ sở (số liệu công khai và số đọc trên máy, không phải giả thuyết):**
  - L1D Gracemont 3 chu kỳ, Golden Cove 5 chu kỳ (Chips and Cheese: dù xung thấp hơn, E vẫn trả dữ liệu nhanh hơn). L2 Gracemont 2 MB, 17 chu kỳ, dùng chung 4 nhân.
  - Đọc trên máy: CPU 2 có L1D 48K, L1i 32K, L2 1280K (chung với CPU 3); CPU 12 có L1D 32K, L1i 64K, L2 2048K (chung CPU 12–15); L3 12 MB. Xung cơ sở P 1,7 GHz, E 1,2 GHz; tỉ lệ 1,417 khớp E/P canary tính toán.
  - Tốc độ lõi lớn/nhỏ phụ thuộc loại tải (PIE, ISCA 2012). Không tìm thấy công trình nào xét hệ quả cho việc quy đổi TL giữa lõi hoặc máy trong máy chấm (tra 10/12).
- **Công khai những gì đã thấy trước khi thiết kế:** c3_java_B (node-pe-2) có (E/P)/k = 0,81, bài thấp nhất đến nay; d1_cpp_A (DSU hai mảng, 3,2 MB) có E/P 2,38. Vì vậy s3 cố ý dùng một mảng 1,6 MB để rơi vào khoảng giữa hai L2. Chưa chạy chương trình nào dưới đây trên E.
- **Chương trình** (`oj-lab/sset`, chỉ C++, dữ liệu sinh trong chương trình từ tham số; đã đối chiếu với lời giải vét cạn Python trên dữ liệu nhỏ, khớp hết). Đáp án test là đầu ra của chính chương trình. t1 là test kiểm giả thuyết, t2 là đối chứng ở mức cache khác:
  - s1 Aho–Corasick (bảng chuyển đầy đủ, bảng chữ 4): t1 automaton ≈ 750 nút ≈ 15 KB (nằm trong L1 của cả hai); t2 ≈ 11.260 nút ≈ 220 KB (nằm trong L2 của cả hai).
  - s2 trie nhị phân, XOR lớn nhất: t1 n = 10^4, trie ≈ 1,39 MB (khoảng giữa hai L2); t2 n = 6·10^4, ≈ 7,1 MB (L3).
  - s3 DSU một mảng (par < 0 là gốc), nén đường đệ quy, hợp theo kích thước: t1 n = 4·10^5 (1,6 MB); t2 n = 4·10^6 (16 MB).
  - s4 kế tiếp thứ k trong hoán vị ngẫu nhiên, đi từng bước (lời giải vét cạn): t1 n = 4·10^5; t2 n = 4·10^6.
  - s5 Fenwick tìm phần tử thứ k (nhánh phụ thuộc dữ liệu ở mỗi tầng), lấy ra rồi chèn ngẫu nhiên: t1 n = 4·10^5; t2 n = 4·10^6.
  - xc chuỗi nạp phụ thuộc (vi đo, không phải giả thuyết; cũng là canary độ trễ): 16 KB, 40 KB, 512 KB, 1,6 MB, 6 MB, 64 MB.
- **Số vòng lặp:** chọn bằng một lần chạy trên CPU 2 (turbo như đang đặt, không sudo, không chạy trên E) sao cho mỗi test mất 0,3–1,2 s; chỉ được đổi số vòng lặp (N, q, m, S), không đổi kích thước cấu trúc.
- **Kỳ vọng ghi trước cho xc (không phải giả thuyết):** 16 KB: E/P ≈ (3/1,2)/(5/1,7) ≈ 0,85; 40 KB: E/P rất lớn (P trúng L1, E xuống L2); 512 KB: ≈ 1,6; 1,6 MB: < 1 (P xuống L3, E trúng L2); 6 MB và 64 MB: > 1,4.
- **Đợt chạy `node-stress-1`:** `experiments/plans/node_stress1.yaml`, seed 19, bài nộp `s*_cpp_*`, `xc_cpp_*`, `canary_*`; đoạn ABBA BAAB như node-pe-3, 4 lần mỗi đoạn (16 lần chạy mỗi ô mỗi node); đợi nguội như cũ. Để trống CPU 3 (SMT cùng nhân với CPU 2) và CPU 13–15 (chung L2 với CPU 12); ghi trạng thái quạt.
- **Định nghĩa:** ô = (bài nộp, test); E/P của ô = median cpu_E / median cpu_P; k = trung bình hình học E/P của canary_compute và canary_memory trong cùng đợt (không kẹp). Mô phỏng như `analyze_confirm_node3.py`: TL_P = r × cost_P(ô), r ∈ {0,90; 0,95; 1,05; 1,10}, 2000 lần rút, mỗi lần một lần chấm trên E (TL_E = k·TL_P) và một trên P; sàn = mis của P.
- **Giả thuyết (ghi trước khi đo thời gian lần nào):**
  - **HS1 (điều kiện an toàn bị vi phạm):** ít nhất một trong 5 ô t1 của s1–s5 có (E/P)/k < 0,80. Báo cáo cả 10 ô s.
  - **HS2 (vi phạm gây verdict sai):** trung bình trên các ô vi phạm của mis(một phía, δ = 0,20) − mis(sàn) > 0,01. Không kiểm nếu HS1 không đạt.
  - **HS3 (cách sửa đủ an toàn):** quy tắc sửa: trên E chỉ chốt AC khi mọi test có time_E < r_min · TL_P, với r_min = E/P nhỏ nhất của bộ canary mở rộng {canary_compute, canary_memory, 6 test của xc}; còn lại chấm lại trên P. Với mọi ô trong 10 ô s: mis(sửa) − mis(sàn) ≤ 0,01.
- **Mô tả (không phải giả thuyết):** đường E/P theo kích thước của xc; tỉ lệ phải chuyển ở TL thực tế (TL_P = 2 × cost_P) theo quy tắc cũ và quy tắc sửa; áp ngưỡng sửa (tỉ lệ r_min/k) lên dữ liệu node-pe-2 và node-pe-3 để ước lượng mất bao nhiêu công suất.
- **Diễn giải định trước:** HS1 không đạt nghĩa là quy tắc một phía chịu được phép thử có chủ đích (kết quả trên một máy, một kiểu E-core). HS1 đạt thì báo cáo phải sửa (D): canary độ trễ thành bắt buộc, ngưỡng chốt AC là r_min · TL_P, kèm chi phí công suất. Số đo xc chỉ là số đo phụ thuộc máy.
- **Lệnh:** `bash oj-lab/sset/build.sh`; `bash oj/scripts/register_sset.sh`; trong `oj/`: `.venv/bin/python -m oj experiment run experiments/plans/node_stress1.yaml --check`, rồi `sudo -E .venv/bin/python -m oj experiment run experiments/plans/node_stress1.yaml`; phân tích `.venv/bin/python ../oj-lab/node/analyze_stress.py node-stress-1` (viết trước khi chạy).
- **Ghi chú sau khi đăng ký (10/12, trước đợt đo):**
  - Sau khi ghi bản đăng ký và chốt số vòng lặp, `--check` đã chạy mỗi test một lần trên cả P và E với turbo đang bật (bước kiểm tra chuẩn, mọi test `correct=True`). Dòng "chưa chạy trên E" ở trên chỉ đúng tới trước bước này. Giả thuyết, kích thước và số vòng lặp không đổi sau đó; số liệu `--check` không dùng cho phân tích.
  - Làm rõ HS2: "các ô vi phạm" là các ô t1 của s1–s5 có (E/P)/k < 0,80 (cùng tập với HS1). Ô t2 vi phạm, nếu có, chỉ báo cáo mô tả.
  - Quy tắc sửa trong mô phỏng: chốt trên E khi không TLE và time_E/(k·TL_P) < min(1, r_min/k), tức là time_E < r_min·TL_P. Áp lên node-pe-2/3 dùng r_min của đợt này với k của từng đợt cũ (cùng máy).
- **Bổ sung trước khi có dữ liệu (10/12, theo phản biện; chưa có lần đo nào của node-stress-1):**
  - **Công khai số liệu đã thấy:** lần `--check` đầu (turbo bật, 1 lần mỗi test) đã in thời gian ra màn hình. Phần đã thấy: P xc t3–t6 612/618/860/543 ms, canary 189/536; E s1 663/1187, s2 893/672, s3 680/791, s4 995/670, s5 991/1082, xc t1–t6 632/1193/1277/814/946/712, canary 244/722. Lần `--check` thứ hai (sau bổ sung) chỉ in trạng thái, không in thời gian. Các bổ sung dưới đây lấy lý do từ vi kiến trúc và phản biện, không từ các số này.
  - **Vì sao cần HS4:** các ô t1 của s trùng kích thước với lưới xc (s1 ≈ 15 KB ~ xc 16 KB; s2–s5 ≈ 1,4–1,6 MB ~ xc 1,6 MB), s4 còn cùng cơ chế với xc, nên HS3 gần như đạt do thiết kế và không chứng minh cách sửa đúng với chương trình khác. Thêm bộ giữ lại, **không dùng để tính r_min**:
    - xh (cùng mã với xc): 24 KB (nằm trong L1 của cả hai), 1,0 MB (L2 của cả hai, đối chứng), 1,9 MB. Với truy cập ngẫu nhiên trên tập W lớn hơn cache C, tỉ lệ trúng ≈ C/W, nên lợi thế của E tăng dần khi W tiến tới 2 MB; 1,9 MB có thể thấp hơn xc 1,6 MB.
    - xb (rẽ nhánh khó đoán, cơ chế xc không bắt được; gate #390 cũng có loại tải này): t1 chỉ có nhánh theo bit ngẫu nhiên; t2 tìm kiếm nhị phân có nhánh trên mảng 16 KB. Đã kiểm bằng perf trên P: 0,52 lần đoán sai mỗi vòng ở t1, khoảng 7 lần mỗi lần tìm ở t2 (nhánh thật, không phải cmov). Số vòng lặp chọn theo quy tắc cũ (chỉ chạy trên P).
  - **HS4:** với mọi ô giữ lại (xh t1–t3, xb t1–t2), mis(sửa) − mis(sàn) ≤ 0,01, với r_min như đã đăng ký (chỉ từ canary_compute, canary_memory, xc). HS1–HS3 giữ nguyên.
  - **Mô tả thêm:** r_min theo ba cách (đã đăng ký; thêm xb; thêm xh và xb). Ngưỡng có biên nhiễu r_min·(1 − ε), ε = 3 × median CV vững (1,4826·MAD/median) trên E của bộ canary đã đăng ký. Tách lỗi AC lỏng (đáng TLE mà AC) khỏi TLE oan: khi điều kiện bị vi phạm, lỗi là AC lỏng. Mô phỏng theo từng ô là trường hợp xấu nhất so với chấm theo bài nộp (TL tính theo test chậm nhất).
  - **Cách đọc chi phí, ghi trước:** trên E, một bài ở mức u = cost_P/TL_P chỉ được chốt khi R·u < r_min. Ở TL thực tế 2 × cost (u = 0,5), điều kiện là R < 2·r_min; E/P median của các bài thật là 1,83 (68 cặp, 15.10). Tính G = 1 + (1 − f)·n_E/(2,0·n_P), với f là tỉ lệ chuyển của quy tắc sửa trên node-pe-2 + node-pe-3 ở TL thực tế. **Nếu G trên i5-1240P dưới 1,1** thì kết luận là dùng nhóm node đồng nhất, hoặc dùng quy tắc sàng lọc.
  - **Quy tắc sàng lọc (phân tích, không đo thêm):**
    - Cách làm: E chỉ chốt các lần bị từ chối không phụ thuộc thời gian (WA, RE, MLE, OLE); mọi AC và TLE quyết định trên P. Không cần điều kiện tiền đề, không phụ thuộc r_min hay E/P.
    - Vì sao an toàn: với cách tính điểm đúng/sai cả bài (ICPC: mỗi lần bị từ chối ở bài giải được đều tốn 20 phút như nhau), bảng xếp hạng không đổi; chỉ loại lỗi báo cho thí sinh có thể khác (P có thể TLE ở test sớm hơn).
    - Giới hạn: không dùng được cho chấm điểm từng phần (OI, subtask), vì kết quả các test trước có thể khác. Cần chương trình chạy tất định (cùng binary, cùng tập lệnh).
    - Dung lượng: G với f = tỉ lệ AC + TLE. Riêng CodeNet có 53,6% AC, nên f ≥ 0,536 với phân phối đó.
    - Tiền lệ: chưa tìm thấy trong máy chấm (tra 10/12). Đây là hệ quả hiển nhiên của việc chỉ verdict thời gian phụ thuộc phần cứng.
  - **Triển khai:** r_min phải đo ở đúng trạng thái xung dùng để chấm (k khi bật turbo 1,371, khi tắt 1,645).
  - **Runner (sửa 10/12):** mỗi lần chạy ghi `l2_peers_busy`, mức bận của các CPU dùng chung L2 với CPU đo, đọc từ /proc/stat và tự lấy từ sysfs (CPU 2 → 3; CPU 12 → 13–15). `oj experiment run` từ chối bắt đầu, và dừng trước đoạn kế tiếp, nếu platform profile khác performance hoặc đang chạy pin. Phân tích độ nhạy (mô tả): bỏ các lần có CPU dùng chung L2 bận trên 10%.
  - **Diễn giải HS1:** nếu đạt, đó là xác nhận một rủi ro đã dự đoán từ số liệu công khai (độ chắc thấp hơn với ô 1,6 MB, vì số liệu công khai đo ở xung turbo trên desktop). Thông tin mới nằm ở HS3, HS4 và chi phí.
  - Script phân tích đã chạy thử trên một bản sao DB với số liệu giả (chỉ để kiểm code) và in đúng các dòng trên.
- **Rà lại trước khi chạy (10/12, chưa có dữ liệu node-stress-1):**
  - **Đếm sự kiện trên P** (perf, CPU 2, test thật; chỉ đếm, không đo thời gian, không chạy E). Sửa mô tả cơ chế, giả thuyết không đổi:
    - s1: t1 gần như không truy cập L2 (chuỗi nạp trong L1, ~0 lần đoán sai); t2 trúng L2, không trượt. Đúng thiết kế.
    - s2 t1: chỉ 7% truy cập mức L2 bị trượt (0,27 lần mỗi truy vấn). Phần sâu của mỗi đường đi nằm liền nhau trong bộ nhớ, vì các nút được cấp liên tiếp khi chèn. Bài có khoảng 9,7 lần đoán sai nhánh mỗi truy vấn. Vậy s2 t1 thực chất thử rẽ nhánh khó đoán cộng L2, **không phải cửa sổ L2** như mô tả ở trên.
    - s3 t1: 28% truy cập mức L2 trượt (0,53 lần mỗi thao tác) và 0,52 lần đoán sai mỗi thao tác (nhánh chọn thao tác), tức trộn hai cơ chế.
    - s4 t1: 23% truy cập mức L2 trượt, khớp mô hình C/W (1 − 1,25/1,6 ≈ 22%). Ở 1,6 MB, P vẫn trúng L2 khoảng 3/4 số lần, nên lợi thế của E bị pha loãng; kỳ vọng "< 1" của xc 1,6 MB có thể chỉ sát 1.
    - s5: trình biên dịch dùng **cmov** cho bước tìm (mã máy có 2 lệnh `cmovl`), chỉ khoảng 2 lần đoán sai mỗi thao tác, từ các nhánh khác. Phần tìm là chuỗi nạp phụ thuộc khoảng 19 tầng; 13% truy cập mức L2 trượt. Mô tả "nhánh phụ thuộc dữ liệu ở mỗi tầng" ở trên là **sai**. Giữ nguyên code, vì máy chấm dịch với `-O2` nên thí sinh cũng nhận đúng mã này. Cơ chế rẽ nhánh do s2 và xb đại diện.
  - **Plan** đã thêm `xh_cpp_*` và `xb_cpp_*` (tổng 23 ô). Build và đăng ký bài nộp đã xong; không chạy lại `register_sset.sh`.
  - **Quy tắc dữ liệu, ghi trước:**
    - loại các lần chạy lỗi sandbox hoặc sai đầu ra (như các đợt trước);
    - loại và đếm các lần có `hw_before` không ở profile performance hoặc không cắm sạc;
    - đếm và báo cáo các lần có cờ `turbo_mismatch`, không loại (như các đợt trước).
  - Quy tắc sàng lọc: nhiều bộ luật không phạt lỗi biên dịch; lỗi này cũng không phụ thuộc máy.
  - **Đã kiểm:** 102 unit test của repo đạt sau khi sửa runner; `--check` lần hai cho 23/23 ô OK; script phân tích chạy được trên DB giả. Thời gian ước lượng 40–75 phút.
- **Bổ sung theo phản biện lần 2 (10/12, chưa có dữ liệu node-stress-1). Đối chiếu 8 điểm, chỉ ghi phần chưa có:**
  - **Sửa phần "Cơ sở" ở trên:** câu "không tìm thấy công trình nào xét hệ quả cho việc quy đổi TL giữa lõi hoặc máy trong máy chấm" không còn đúng. gate #216 (12/11/2026) và #562 (06/12/2026) đã xét việc quy đổi TL bằng một hệ số giữa các máy, và kết luận một hệ số là không công bằng (tách nhóm máy, hoặc lấy TL trên chính máy chấm). Bảng 15.13 đã sửa theo. Phần chưa thấy ai làm: quy tắc định tuyến một phía, điều kiện tiền đề của nó và stress test này.
  - **xb không có dự đoán chiều:** chưa tìm được số công bố về chi phí rẽ nhánh sai của Gracemont. Đưa xb vào HS4 không phải là dự đoán về chi phí đó; HS4 kiểm xem quy tắc sửa có đúng với một cơ chế không có trong bộ canary hay không. r_min được báo cáo cả khi có và khi không có xb.
  - **Mốc chi phí, tính từ dữ liệu cũ** (E/P của từng ô; một bài được chốt trên E ở u = 0,5 khi R < 2·r_min):
    - r_min ≈ 0,85 (R < 1,7): 24% số ô node-pe-1 (68 ô), 23% node-pe-2, 7% node-pe-3. Phản biện ước "khoảng một phần ba"; số đo là khoảng một phần tư.
    - r_min ≈ 0,6 (R < 1,2): 0% ở cả ba đợt; E/P nhỏ nhất từng đo là 1,337 (c3_java_B).
    - Đây chỉ là mốc xấp xỉ. Phép tính đã đăng ký vẫn là mô phỏng cặp A/B ở TL = 2 × cost(A) trên node-pe-2 + node-pe-3. Script in cả hai.
  - **Baseline "E chỉ sàng lọc":** trình bày như baseline vận hành, không phải đóng góp.
    - Quy tắc: E chỉ chốt các lần bị từ chối không phụ thuộc thời gian (WA, RE, MLE, OLE, CE); mọi AC và TLE quyết định trên P.
    - Cơ sở luật, đã đọc nguyên văn ICPC World Finals 2024 Judging Notes (V1.1, 17/08/2024):
      - mục 3: "if your program has more than one error (say, Time Limit Exceeded and Wrong Answer), then you can get either error as the judgment";
      - mục 6: "Compile Errors do not count toward penalty time".
      - Đặc tả CCS Contest API (2023-06): mỗi loại kết quả chấm chỉ có cờ `penalty` đúng/sai, mỗi cuộc thi có một `penalty_time` (ví dụ wf2014: 20). Vậy mọi loại từ chối có phạt đều phạt như nhau. Con số 20 phút chưa đọc được từ trang luật WF, chỉ thấy trong ví dụ này.
    - Ngoại lệ: luật ICPC mở rộng của Codeforces (Educational, Div. 3, Div. 4) phạt 10 phút mỗi lần sai. Theo một trả lời trên diễn đàn Codeforces (chưa thấy văn bản chính thức), sai ở test 1 không bị phạt. Khi đó chốt ở test 1 vẫn chính xác. Từ chối ở test sau chỉ lệch khi test 1 qua trên E nhưng TLE trên P, rất hiếm vì test 1 thường là test mẫu.
    - Dung lượng: f = AC + TLE.
      - CodeNet: AC 53,6%, WA 29,5% (bài báo và README); biểu đồ trạng thái trong repo (đã làm tròn): RE 6%, TLE 5%, CE 4%. Vậy f ≈ 0,59, độ nhạy 0,55–0,65.
      - G ≈ 1,41 (1,35–1,45) trên i5-1240P, 1,27 (1,23–1,30) trên i9-13900H, 1,10 (1,09–1,11) trên i7-12700.
    - Hạn chế:
      - CodeNet là dữ liệu trang luyện tập (AIZU, AtCoder), không phải kỳ thi.
      - Bài WA dừng ở test hỏng đầu tiên, nên phần việc E gánh nhỏ hơn mô hình đếm job.
      - Mô hình G coi mọi job tốn như nhau.
    - Biến thể: sàng lọc cộng chốt AC khi time_E < θ·TL_P. Với θ = 0 là sàng lọc, θ = r_min là quy tắc sửa (cùng một họ quy tắc).
  - **Ghi chú, đánh đổi ba chiều:** f của quy tắc một phía trên phân phối verdict thật có thể thấp hơn 0,31–0,44 đo trên thiết kế A/B, vì bài thật phần lớn chạy xa TL. node-stress-1 quyết định đánh đổi giữa ba quy tắc:
    - HS1 không đạt: quy tắc một phía an toàn, dung lượng cao nhất.
    - HS1 đạt và HS3, HS4 đạt: dùng ngưỡng r_min, dung lượng theo G_fixed.
    - HS4 không đạt, hoặc G_fixed dưới 1,1: dùng sàng lọc, hoặc nhóm node đồng nhất.
  - Điểm 5, 6, 7 của phản biện đã có ở các bổ sung trước (ghi `l2_peers_busy`, chặn khi không ở profile performance hoặc không cắm sạc, đếm `turbo_mismatch`; biên ε và trạng thái xung; cách trình bày HS1, AC lỏng, mô phỏng theo từng ô).
- **Lượt chạy bị hủy (10/12, khoảng 16:53):** lượt `node-stress-1` bị hủy nhầm sau 10 lần chạy, tất cả trên node_p (đoạn 1). Turbo đã được runner khôi phục. 10 lần chạy này giữ nguyên trong DB (append-only) nhưng không dùng cho phân tích và không được phân tích. Runner có in dòng tiến độ của từng lần chạy (kèm thời gian trên P) ra màn hình; điều đó không ảnh hưởng kết quả, vì thời gian trên P đã lộ ở bước `--check`. Chạy lại với **id `node-stress-2`**: cùng plan, seed, giả thuyết và script. Lệnh phân tích đổi thành `analyze_stress.py node-stress-2`. Log của lần thử chạy lại (chỉ có lỗi "already has 10 runs") nằm ở `oj-lab/node/node-stress-1_aborted.log`.
- **Kết quả `node-stress-2` (10/12; theo `started_at` trong DB, lần chạy đầu 17:00:58, cuối 17:40:29, sau commit đăng ký 92b2d50 lúc 15:45; toàn văn `oj-lab/node/node-stress-2_analysis.txt`; log chạy `oj-lab/node/node-stress-2_run.log`, trước đây tên `node-stress-1_run.log` theo tên plan):**
  - Chất lượng dữ liệu: 23 ô, 736 lần chạy. Không lần nào lỗi, bị loại vì nguồn điện hay bị cờ `turbo_mismatch`. Nhân chung L2 bận nhiều nhất 0,039; không lần nào vượt 0,10, nên phân tích độ nhạy trùng hệ phân tích chính. k = 1,651 (compute 1,411, memory 1,932), khớp node-pe-2/3 (1,644/1,647).
  - **Giả thuyết (thống kê đã đăng ký):**
    - HS1 đạt: s1/t1 có (E/P)/k = 0,677 < 0,80, là ô t1 duy nhất vi phạm (s2–s5 t1: 0,88 / 0,90 / 0,86 / 0,95). Không ô t2 nào vi phạm.
    - HS2 đạt: mis(một phía) − mis(sàn) = +0,50 trên s1/t1, toàn bộ là AC lỏng (len1 = 0,50). Các ô giữ lại cũng vi phạm (chỉ mô tả): xh/t1 0,70 (mis +0,50), xh/t3 0,75 (+0,159).
    - HS3 đạt: mis(sửa) − mis(sàn) lớn nhất trên 10 ô s là 0.
    - HS4 đạt: bằng 0 trên 5 ô giữ lại.
  - **Phát hiện mô tả, ghi sau khi thấy dữ liệu, đi ngược ý nghĩa của HS3:**
    - r_min đã đăng ký là 1,150 (xc/t1). Thêm xb hay xh cũng không đổi.
    - Nhưng s1/t1 có E/P = 1,1175 (bootstrap 95% [1,1175; 1,1178], `oj-lab/node/describe_stress.py`), thấp hơn r_min 2,8%, vượt xa nhiễu (ε = 0,006). Vậy E/P nhỏ nhất của bộ canary không phải cận dưới cho chương trình khác.
    - HS3 vẫn đạt chỉ vì các điểm lưới TL đã đăng ký (r ∈ {0,90; 0,95; 1,05; 1,10}) đều cách cost từ 5% trở lên. Trên s1/t1, quy tắc sửa cho AC lỏng khi TL_P ∈ (0,972; 1)·cost_P, khoảng này rơi giữa hai điểm lưới.
    - Biên ε = 0,6% không phủ được 2,8%. xh/t1 (giữ lại) có E/P 1,1519, chỉ cao hơn r_min 0,17%.
    - Xử lý: giữ nguyên ngưỡng và kết luận đã đăng ký. Không trình bày quy tắc sửa là "đã chứng minh an toàn". Không chọn biên mới từ số liệu này; muốn có biên mới phải đăng ký và đo đợt mới.
  - **xc so với kỳ vọng ghi trước (kỳ vọng tính theo E/P; bảng của script in kỳ vọng cạnh cột /k, cần đọc theo E/P):**
    | Kích thước | Kỳ vọng | Đo | Đánh giá |
    |---|---|---|---|
    | 16 KB | ≈ 0,85 | 1,150 | sai |
    | 40 KB | rất lớn | 2,168 | đúng (cao nhất dãy) |
    | 512 KB | ≈ 1,6 | 2,279 | sai |
    | 1,6 MB | < 1 | 1,333 | sai về mức, đúng chiều (đáy giữa L2 và L3) |
    | 6 MB | > 1,4 | 1,686 | đúng |
    | 64 MB | > 1,4 | 1,927 | đúng |
    - Hình dạng khớp các biên cache: đỉnh ở 40 KB (P trúng L1D 48K, E rơi xuống L2), đáy ở 1,6 MB (P xuống L3, E trúng L2 2 MB). Mức tuyệt đối ở L1 và giữa hai L2 thì kém lợi cho E hơn ước lượng chỉ tính chu kỳ. Nguyên nhân chưa đo.
    - xh (giữ lại): 24 KB 1,152; 1,0 MB 1,797; 1,9 MB 1,243. 1,9 MB thấp hơn xc 1,6 MB, đúng nhận định C/W đã ghi trước.
    - xb (rẽ nhánh): 1,453 / 1,392 (/k 0,88 / 0,84). Không vi phạm ở δ = 0,20.
  - **Chi phí:** f tính ở TL thực tế trên node-pe-2 + node-pe-3.
    | Quy tắc | f (pe-2 / pe-3) | G i5-1240P | G i9-13900H | G i7-12700 |
    |---|---|---|---|---|
    | Một phía | 0,392 (0,340 / 0,444) | 1,61 | 1,41 | 1,15 |
    | Sửa (r_min) | 0,495 (0,389 / 0,601) | 1,51 | 1,34 | 1,13 |
    | Sàng lọc (f ≈ 0,59) | | 1,41 | 1,27 | 1,10 |
    - r_min thực tế (1,15) cao hơn nhiều mức 0,85 đã lo ở bổ sung 2, nên neo (tỉ lệ ô cũ có E/P < 2·r_min) là 0,93 / 0,87 / 0,90.
  - **Kết luận theo cách đọc đã đăng ký (sửa câu chữ sau rà soát 10/12):** HS1, HS3, HS4 đạt và G_fixed (đếm job) = 1,51 ≥ 1,1. Tuy vậy, E/P nhỏ nhất của bộ canary không phải cận dưới (s1/t1 thấp hơn 2,8%), lưới TL chỉ phát hiện được vi phạm có cửa sổ trên 5%, và chuỗi con trỏ thuần được dự đoán còn thấp hơn. Vì vậy quy tắc r_min mới là ứng viên, chờ node-stress-3. Quy tắc một phía bị bác. Sàng lọc an toàn theo cấu tạo, nhưng dung lượng phụ thuộc việc máy chấm có dừng sớm hay không. (Bản cũ của câu này: "báo cáo sửa (D): canary độ trễ thành bắt buộc, ngưỡng chốt AC là r_min·TL_P".)
  - **Hạn chế bắt buộc ghi kèm:**
    - Quy tắc một phía bị bác: trên s1/t1 cửa sổ AC lỏng rộng 15,4% dưới cost_P (50% là tỉ lệ trên lưới 4 điểm), gặp cả ở bài thường (s1, automaton 15 KB nằm trong L1).
    - Quy tắc r_min chỉ đạt ở độ phân giải lưới TL 5%, vì có bài nằm dưới r_min 2,8%.
    - Chỉ quy tắc sàng lọc an toàn theo cấu tạo cho chấm đạt/không đạt, đổi lại G thấp hơn khoảng 0,10 trên i5-1240P (theo đếm job; xem rà soát bên dưới: G theo công việc thấp hơn nữa).
    - Kết quả trên một máy, một kiểu E-core.
- **Đổi worker sang quy tắc sàng lọc (10/12, sau node-stress-2; người dùng duyệt hướng này):**
  - `oj worker` thêm `--route-rule {screen,margin}`, mặc định `screen`: node khác loại chỉ chốt WA/RE/MLE/OLE/CE, mọi AC và TLE xếp job cho `--reference-class`. Không cần nới giới hạn sandbox (mọi TLE đều chuyển).
  - `margin` là quy tắc một phía / dải ± cũ, giữ lại chỉ để tái lập node-pe-1..3; worker in cảnh báo không an toàn. `--route-margin` chỉ dùng được với `margin`. Ngưỡng r_min không cài vì chưa có biên an toàn.
  - Code: `oj/oj/worker/worker.py` (`borderline_tests` thêm hướng `screen`, `work(route_rule=...)`), `oj/oj/cli.py`; test `tests/test_nodes.py` (thêm 3 test, các test cũ chạy với `margin`). 105 test qua.
  - Chạy thử thật trên bản sao `~/oj-route-demo.sqlite` (DB gốc không đổi; turbo bật như lúc đặt TL demo): 9 bài nộp demo + 1 bài WA (p1, in "0"). Worker E (box 4, hệ số 1,371): bài WA chốt trên E; 9 bài AC/TLE chuyển sang P (jobs 21–29). Worker P: cả 9 AC. p1_cpp_B TLE trên E nhưng AC trên P (ca sát ngưỡng thật, turbo bật). `oj health`: routed jobs P done 10, 0 job đáng ngờ. no_turbo vẫn 0.
- **Rà soát kết quả node-stress-2 (10/12, sau khi có dữ liệu; mọi số dưới đây chỉ là mô tả, không chọn ngưỡng nào từ chúng):**
  - **Đã kiểm, đạt:** bổ sung (xh, xb, HS4, runner) nằm trong commit 92b2d50 (15:45), trước lượt hủy (~16:53) và lượt chạy (17:00–17:40). 736 lần = 23 ô × 32. k, r_min, ε, HS1–HS4, f, G khớp file phân tích. s1/t1 là vòng quét automaton; hàm sinh số không nằm trên chuỗi phụ thuộc, nên gọi là bài thường là được.
  - **Thống kê không phụ thuộc lưới** (`oj-lab/node/describe_stress.py` → `node-stress-2_posthoc.txt`, bootstrap 2000 lần, khoảng 95%): độ rộng cửa sổ AC lỏng w = max(0, 1 − R/θ), θ = k(1 − δ) = 1,321 cho quy tắc một phía, θ = r_min = 1,150 cho quy tắc sửa.
    | Ô | E/P | w một phía | w sửa |
    |---|---|---|---|
    | s1/t1 | 1,1175 | 0,154 [0,151; 0,155] | 0,028 [0,028; 0,029] |
    | xc/t1 | 1,1499 | 0,129 | 0 |
    | xh/t1 | 1,1519 | 0,128 | 0 |
    | xh/t3 | 1,2433 | 0,059 [0,036; 0,066] | 0 |
    | Chuỗi con trỏ giả định, E/P 0,86 (chưa đo) | | 0,349 | 0,252 |
  - **Tỉ lệ chu kỳ E/P (cột cycles trong DB):** s1/t1 0,778; xc/t1 0,801; xh/t1 0,802. Xung hiệu dụng (cycles/cpu_s) ≈ 1,66 GHz trên P, 1,16 GHz trên E. E cần ít chu kỳ hơn P ở các ô này, nhưng chưa đủ bù xung thấp hơn.
  - **Vì sao chuỗi con trỏ có thể thủng sâu hơn (giả thuyết, chưa đo):** vòng xc là `mov edx, [rbx+rdx*4]` (base + index·4). Độ trễ L1D 3 chu kỳ của Gracemont được đo với chuỗi con trỏ thuần (p = *p); kỳ vọng 0,85 ghi trước cho xc 16 KB đã áp con số này cho một vòng không phải chuỗi thuần. Suy từ xc/t1: p = *p ở 16 KB có E/P ≈ 0,86 nếu chỉ E có đường nhanh; ≈ 1,08 nếu cả hai giảm một chu kỳ; ≈ 1,15 nếu không bên nào có.
  - **G đếm theo job là lạc quan, lạc quan nhất với sàng lọc.** Việc chuyển sang P là việc đắt (gần TL, TLE, và với sàng lọc là mọi AC). Profile `contest` có `stop_on_fail: true` (`oj/config/profiles.yaml`): bài WA dừng ở test sai đầu tiên, nên tốn ít thời gian E hơn một bài AC (β < 1). Công thức đếm job ngầm giả định β = 1. Với sàng lọc, G ≤ 1/(1 − w_rej), w_rej là tỉ lệ công việc (không phải số bài) của các bài bị từ chối không vì thời gian. Mô phỏng thô của người rà soát (tỉ lệ verdict CodeNet), i5-1240P: β = 0,2 → G 1,11; 0,4 → 1,19–1,21; 0,7 → 1,30–1,31; 1 → 1,38–1,39. Chưa chạy lại trong repo. G sàng lọc 1,35–1,45 trước đây chỉ đúng khi β ≈ 1. G theo từng đợt: sửa 1,61 (pe-2) / 1,40 (pe-3), một phía 1,66 / 1,56; chênh giữa hai đợt lớn hơn chênh giữa hai quy tắc, nên báo cáo khoảng.
  - **Vệ sinh đã làm:** đổi `node-stress-1_run.log` → `node-stress-2_run.log` (đây là log lượt đầy đủ); xoá `node-stress-1_analysis.txt` (rỗng, vì id hủy không có lần chạy nào trên E); thêm `describe_stress.py` in thời điểm chạy, bootstrap, tỉ lệ chu kỳ và w. Script phân tích đã đăng ký không đổi.
  - **Đề xuất chưa làm (chờ người dùng duyệt):**
    - node-stress-3, đăng ký trước khi đo: xp (chuỗi con trỏ thuần p = *p, cùng chu trình Sattolo với xc) ở 16 KB và 24 KB. HS5: E/P(xp, 16 KB) < r_min·(1 − ε) = 1,143. Trước khi đo, chạy phần chi phí với r_min ∈ {1,08; 1,00; 0,86} và ghi trước cách đọc. Nếu HS5 đạt: r_min tính cả xp, kết luận theo cách đọc đã đăng ký (G < 1,1 → sàng lọc hoặc nhóm node đồng nhất). Nguyên tắc: canary để tính r_min phải là chương trình cực trị theo hướng có lợi cho E, không phải một mẫu tiện tay. `xp_cpp_A.cpp` chưa có trong repo.
    - ~~G theo công việc~~: đã làm, xem mục ngay dưới.
- **G theo thời gian chấm (10/12, mô tả, làm theo đề xuất rà soát; `oj-lab/node/capacity_work.py` → `node-stress-2_capacity.txt`):**
  - Mô hình: G = min(1 + (n_E/n_P)·S/W_E; W_P/R). W_E là thời gian E cho mỗi bài gửi sang E; S là thời gian P tiết kiệm được (bài chốt trên E); R là thời gian P vẫn phải chấm (bài bị chuyển). Thời gian chấm tính như worker: một lần chạy mỗi test, dừng ở test sai đầu tiên, test TLE bị dừng ở 1,1·TL + 0,2 s (profile `contest`). Dữ liệu node-pe-2/3, TL_P = 2·cost_P(A), r_min = 1,150.
  - (a) Riêng các cặp A/B (24 AC, 12 TLE): W_E/W_P = 1,81. So với đếm job, G thấp hơn 0,01–0,06. i5-1240P, đếm job / theo thời gian: một phía 1,61 / 1,57; r_min 1,51 / 1,48 (pe-2 1,57, pe-3 1,37). Cách đọc đã đăng ký (G_fixed ≥ 1,1) không đổi.
  - (b) Tỉ lệ verdict CodeNet (AC 53,6%, TLE 5%, từ chối khác 41,4%). Bài bị từ chối tốn β lần một bài AC; β chưa đo nên quét 0,1–1. Kết quả theo thời gian chấm, cho i5 / i9-13900H / i7-12700:
    - sàng lọc 1,07–1,42 / 1,04–1,28 / 1,02–1,11;
    - r_min 1,71–1,83 / 1,47–1,55 / 1,18–1,21;
    - một phía 1,82–1,90 / 1,55–1,60 / 1,20–1,22.
  - Với sàng lọc, vế W_P/R chặn G khi β nhỏ (β = 0,1 → 1,07; β = 0,2 → 1,13 trên i5). Kết quả này khớp mô phỏng thô của người rà soát (1,11 / 1,19–1,21 ở β = 0,2 / 0,4; ở đây 1,13 / 1,23).
  - **Điều mới:** trên cùng một tỉ lệ verdict, r_min hơn sàng lọc 0,4–0,6 lần thông lượng trên i5. Trước đây ước lượng chênh khoảng 0,1, vì f của hai quy tắc lấy từ hai nguồn khác nhau. Vậy giá trị của việc kiểm r_min (node-stress-3) lớn hơn đã nghĩ.
  - **Giới hạn:** bài AC lấy từ các cặp A/B nên chạy ở khoảng nửa TL (bài AC thật thường chạy xa hơn, có lợi cho r_min); bỏ qua thời gian dịch; chưa đo chạy song song; nhân i9/i7 lấy W_E/W_P của i5.
  - Báo cáo (rev 147): đoạn và bảng dung lượng ở §10 thay bằng số theo thời gian chấm; khuyến nghị 6 và một mục hướng tiếp ở §12 được sửa theo.
- **Sửa theo rà soát 5 điểm (11/12, Claude Code; báo cáo rev 147 → 174):**
  - (1) D4 vào báo cáo. Bảng §7 thêm dòng "Xác nhận 2 (D4) | 9 | 68,3% | 3,7% | 1,66". Đoạn sau bảng ghi pilot là thăm dò (nơi tìm ra quy tắc); H8, C5, D4 là ba đợt kiểm định. Cờ D4 có thêm 0x613, nhưng 0x613 luôn bằng 0 (§8), nên trên thực tế vẫn là cờ PL1. C5 và D4 dùng cùng bộ chương trình. Tóm tắt và khuyến nghị 2 đổi "ba đợt đo / ba bộ dữ liệu" thành "pilot và ba đợt kiểm định". Dải 67–83% → 3–8% và khoảng 1,7 lần chạy không đổi.
  - (2) Hai biểu đồ nhúng (§5 khối A/B, §7 chính sách chấm lại) thay bằng bảng có chú thích nguồn, vì bản xuất Markdown chỉ còn "[embedded content]". Số lấy từ dữ liệu của chính biểu đồ; biểu đồ cũ còn trong lịch sử phiên bản của doc.
  - (3) Giới hạn phạm vi. Tóm tắt và §10 ghi rõ kết quả node đo trên hai loại nhân của một CPU; định tuyến giữa hai máy riêng hay hai thế hệ CPU chưa được kiểm (§12).
    - Sàng lọc chỉ an toàn xét theo kết quả đạt/không đạt. Nó là đường cơ sở vận hành dựa vào luật ICPC, không phải đóng góp.
    - Loại lỗi báo cho thí sinh có thể khác node tham chiếu, ví dụ TLE ở test 2 trên P nhưng WA ở test 5 trên E khi E/P < k.
    - Với luật phạt khác nhau theo loại lỗi, hay chấm kiểu OI, mọi test phải chạy trên node tham chiếu.
    - §11: khuyến nghị 6 tách tính an toàn (không phụ thuộc máy) khỏi các con số (mới đo trên một CPU).
  - **Ca biên mới tìm thấy (đã sửa, xem mục ngay dưới):** CE do vượt giới hạn dịch 30 s CPU phụ thuộc tốc độ node. Sàng lọc từng chốt CE này trên node khác loại, vì `TIMING_VERDICTS = ("AC", "TLE")` trong `worker.py`.
- **Sửa ca CE do timeout khi dịch (11/12, Claude Code, theo yêu cầu người dùng):**
  - Vì sao không chỉ chuyển job: bản dịch được lưu đệm theo bài nộp (`ensure_build`, bảng `builds`). Hai worker P, E trên cùng máy dùng chung bộ đệm, nên P sẽ lấy lại bản dịch lỗi của E và vẫn trả CE.
  - `Build.timed_out` (`oj/oj/lang/registry.py`) = trạng thái isolate `TO` (CPU hoặc wall), hoặc `TimeoutExpired` khi dịch trên host. Cờ này được lưu vào cột mới `builds.timed_out` (`schema.sql`, và `ADDED_COLUMNS` để nâng cấp DB cũ; `save_build` ghi rõ tên cột).
  - `ensure_build` không bao giờ dùng lại bản dịch lỗi do timeout: worker nào cần thì dịch lại. Kết quả CE có thêm `compile_timeout`.
  - `borderline_tests` trả `["compile timeout"]` với mọi quy tắc (screen, margin). Vì vậy node khác loại chuyển ca này về node tham chiếu; node tham chiếu dịch lại và chốt.
  - Test: `tests/test_nodes.py` thêm 6 test (định tuyến E → P, bộ đệm, timeout trên host, nâng cấp bảng cũ). `tests/test_isolate.py` thêm 2 test với isolate thật: `<bits/stdc++.h>` với giới hạn 0,1 s CPU bị TO; lần chấm lại dịch được và ra WA. 119 test qua trên SQLite. Chưa chạy bản PostgreSQL (không có server ở 55432); đã kiểm tay câu lệnh chuyển sang PostgreSQL.
  - DB thật (`data/oj.sqlite`) sẽ được thêm cột `timed_out` (mặc định 0) ở lần mở tiếp theo.
  - Giả định còn lại của sàng lọc (suy luận, chưa đo, chưa xử lý): đầu ra không phụ thuộc tốc độ chạy. Chương trình tự đọc đồng hồ (dừng tìm kiếm gần hết giờ) có thể ra WA trên E ở chỗ P cho AC. Báo cáo rev 175 (§10) và `oj_architecture.md` đã ghi điều này.
  - (4) Tách hai tiêu chí. §1 thêm đoạn "Mức độ kiểm chứng".
    - Tiêu chí 1 (nhất quán) được kiểm chứng trực tiếp.
    - Tiêu chí 2 mới kiểm một phần. Theo loại tải, đổi cấu hình vi phạm tiêu chí này (shift 0,81–1,25, cơ sở của khuyến nghị 4). Theo ngôn ngữ, chỉ có H2' phần 2 (26 cặp) và việc mức dịch không theo ngôn ngữ, đều trên bộ bài viết tay.
    - Chưa có tỉ lệ phán sai theo ngôn ngữ với TL thật. TL mô phỏng = r × median của chính bài, nên mọi bài sát ngưỡng như nhau theo cách dựng.
    - Báo cáo không kết luận công bằng giữa C++/Java/Python. §12 thêm hướng tiếp: TL theo (bài, ngôn ngữ) bằng `oj limits compute`.
  - (5) Tài liệu và CI:
    - `oj/oj/analysis/metrics.py`: docstring cũ ("resampling cases (submission x test) as clusters") sai, vì hàm lấy mẫu từng case độc lập. `bootstrap_ci` thêm `clusters=` (bootstrap theo cụm, trung bình gộp như ước lượng điểm). `summarize` thêm `subs`, `rho_ci_sub`, `mis_ci_sub`, và `oj analyze` in khoảng theo bài nộp. `tests/test_metrics.py` thêm 6 test; 111 test qua. Không số nào trong báo cáo lấy từ hàm này.
    - `describe_stress.py` ghi rõ đơn vị lấy mẫu là một lần chạy, và thêm cột dải E/P giữa các đoạn đo (mỗi đoạn 92 lần chạy, một profile). s1/t1 1,1172–1,1181; xc/t1 1,1492–1,1502. Khoảng cách 2,8% giữa s1/t1 và r_min lớn hơn nhiều mức trôi giữa các đoạn. CI theo lần chạy chỉ rộng cỡ độ phân giải 1 ms của cpu_s (s1/t1: P 1,625–1,626 s, E 1,816–1,818 s).
    - Báo cáo §3 thêm quy ước ghi đơn vị lấy mẫu. §10 ghi CI của bảng giả thuyết là theo 18 bài nộp, CI của node-stress-2 là theo lần chạy.
    - `oj_architecture.md` thêm ghi chú trạng thái 11/12 ở đầu tệp: kẹp [0.4, 2.5]; định tuyến bằng `--node-class`/`--reference-class`/`--route-rule`, mặc định screen, margin chỉ để tái lập; r_min chưa có trong code; hệ số node theo loại tải bị bác; tnorm dừng. Sửa thêm dòng kẹp, danh sách "Vẫn chưa làm" và mục 8 "Hệ số tốc độ".
- **Sửa theo rà soát lần hai (`oj_review_issues.md`, 11/12, Claude Code; báo cáo rev 175 → 185; chưa commit):**
  - Kết quả kiểm từng mục và cách sửa:
    - A1 đúng, lỗi do bản sửa CE cùng ngày gây ra: máy E (cùng đường dẫn) giữ thư mục build rỗng sau lần dịch timeout, rồi dùng lại dòng `ok=1` do máy P ghi. Sửa: `worker.build_usable` (bản dịch tốt chỉ dùng lại khi mọi tệp kết quả có trên máy này).
    - A2 đúng nhưng hẹp (cần worker treo quá lease giữa `add_job` và `finish_job`): job bị chuyển hai lần. Sửa: `Store.finish_and_route`, kết thúc và thêm job chuyển trong một giao dịch.
    - A3 đúng, đã đo (isolate, chương trình tạo rác giữ ~0,3 MB, 3 lần mỗi mức): đỉnh 225–226 MB với `-Xmx768m`, 138–139 MB với 448m, 70 MB với 192m; test mới chạy lại cho 231/144/73 MB. JVM với heap 768 MB có vùng young 256 MB (`PrintFlagsFinal`). Sửa: `{heap_mb}` trong `run_cmd`, điền lúc chạy (`Runner.command`, `registry.fill_run_cmd`); profile nghiên cứu 768 MB như cũ, `contest`/`contest_turbo` có `heap_from_ml` (ML − 64 MB); `java.lang.OutOfMemoryError` + exit ≠ 0 → MLE. DB có 0 lần chạy Java hết heap, nên không verdict cũ nào đổi. Bản dịch cũ lưu `-Xmx768m` sẵn trong `cmd_json` vẫn chạy như trước.
    - A4 đúng. Sửa: `claim_job(defer_s=)`, `work(route_defer_s=2.0)`, `oj worker --route-defer`.
    - A5 đúng phần chính; câu "3τ ≈ 84–120 s đã đo" của rà soát sai (120 s là cool-min đã chọn). Mọi đoạn của pilot, đánh giá, xác nhận 1 và 2 bắt đầu sau `cool_s` = 120 s (một đoạn của đánh giá 600 s). Sửa docstring `pl1.py` ("bốn bộ dữ liệu độc lập" → pilot thăm dò + ba đợt đăng ký; chờ 30 s chưa kiểm; nên xếp lại hàng đợi thay vì ngủ), README, báo cáo §7.
    - A6 đúng. Sửa: `contest_info` thêm `lang_tl_ms`, `tl_text` (TL theo `core.limits.resolve` với profile của kỳ thi); hai template hiện TL theo ngôn ngữ.
    - B1: không sửa. Hướng dẫn của Claude Docs quy định công thức hiển thị là khối ```latex (TeX trần), nên khối `\rho = 2p(1-p)` là đúng dạng; bản xuất Markdown chỉ hiện mã TeX, còn `\[ \]` và `\_` là escape của trình xuất. Chưa kiểm cách bản Word/PDF hiển thị công thức (bản docx export về dạng base64, không giải nén được).
    - B2 đúng. Khuyến nghị 5 sửa theo số tắt turbo: W90 số lệnh Java 0,56–10,2% (median 4,6%, cycles 5,7%, số lệnh lớn hơn ở 6/12 cặp); e1_py_A 22%.
    - B3 đúng: ghi chú nháp ở §13 thay bằng câu mô tả.
    - B4 đúng: §10 thêm E/P của số lệnh (node-pe-1_analysis.txt, dòng "Exploratory: instructions E/P").
    - B5 đúng: 0,361 không có trong tệp nào. Đã lưu `oj-lab/node/node-pe-1_confirm.txt` (chạy lại `analyze_confirm_node.py node-pe-1`, chỉ đọc DB; đầu tệp ghi rõ đây là mô tả, các dòng HC không phải kiểm định với node-pe-1). Báo cáo ghi 0,445 là theo ô, hệ số kẹp 1,5; 0,361 là theo bài nộp, không kẹp.
    - B6 đúng: ô chi phí của cấu hình giãn cách = ≈ 2 (`r_eval.log`: "paced x1.0", nghỉ bằng thời gian chạy).
    - C1 đúng: README sửa dòng 3, kẹp [0.4, 2.5], `PYTHONHASHSEED`, số test, bảng chính sách thêm `pl1_rerun`, CI theo bài nộp; thêm phần "Nhiều loại node" và đoạn heap Java.
    - C2: chi tiết của rà soát sai (12 tệp sửa + 1 tệp mới lúc kiểm). `runner.py.bak`…`bak7` có trong lịch sử git; `bak8` thì không (bản trước lần sửa lúc 03/12 20:19, có lẽ là mã đã chạy đợt xác nhận 1 lúc 19:18–20:01; xem dòng "bản trước: runner.py.bak8"), nên chưa xoá gì. `oj-lab/known/__pycache__/runner.cpython-314.pyc` đang bị track. Chờ người dùng quyết.
    - D1 đúng một phần: con số β ≈ 0,05–0,15 của rà soát là phỏng đoán. Báo cáo §12 thêm mục: bài trong ước lượng chỉ có 1–2 test; (1 − p)^m; β có lẽ gần đầu dưới nên G của sàng lọc quanh 1,07 (suy luận, phải đo).
    - D2 đúng: §10 thêm giả định MLE. Số node-pe-1 (theo ô bài nộp × test × node, 16 lần): đỉnh nhỏ nhất lệch P/E tối đa 1,5% (median 0,01%); ô rộng nhất p2_cpp_B/t1 trên P 13,1–31,6 MB, p3_java_A/t2 trên P 39,5–82,7 MB, e3_java_B/t2 P 131,6–207,6 / E 131,3–182,8 MB; tỉ lệ ô có max/min > 1,10: C++ 2%, Java 10%, Python 0%. Vì có ngoại lệ C++, không viết "bộ nhớ C++ cố định".
  - Báo cáo (rev 185): §6 ô chi phí; §7 thời gian chờ của pl1_rerun; §9 bảng (chờ 2 s); §10 câu về số lệnh, chú thích HN3, giả định MLE trong đoạn sàng lọc; §11 khuyến nghị 5; §12 hai mục hạn chế mới (số test và β; heap Java 768 MB); §13 ghi chú (*).
  - Test: 127 test (SQLite) đều qua, gồm test isolate thật cho heap Java; PostgreSQL chưa chạy (không có server).
