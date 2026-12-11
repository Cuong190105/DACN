# Kiến trúc đề xuất: OJ nghiên cứu chấm điểm công bằng

(Bản hợp nhất 04/12/2026: thiết kế 04/12 (contest online trên hạ tầng không đồng nhất, luật ICPC, thước đo theo ngôn ngữ) + trạng thái triển khai thực tế của `oj/` (P1–P3, 03/12, Claude Code). Đi kèm `oj_context.md`. Các mục đánh dấu **[đã có]** đã được hiện thực; **[mới]** là phần thiết kế chưa làm.)

(Hợp nhất với nhánh `oj-contest` 04/12/2026, Claude Code: thêm mục 0b về trạng thái trên nhánh này; các ghi chú *[nhánh oj-contest]* đánh dấu phần đã hiện thực hoặc đã khác thiết kế. Nhật ký chi tiết: `oj_context.md` 15.8.)

(Ghi chú trạng thái 11/12/2026, Claude Code: phần thiết kế bên dưới giữ như bản 04/12 để làm tư liệu, không mô tả hệ thống hiện tại. Những điểm đã khác:
- `worker/health.py` kẹp hệ số TL trong [0.4, 2.5], trước là [0.67, 1.5]. Giới hạn được nới ở commit `c416697` (05/12), vì ở node-pe-1 việc kẹp làm tỉ lệ sai tăng từ 0,347 lên 0,445.
- Chấm lại trên node khác đã có, dưới dạng định tuyến về node tham chiếu. Worker nhận `--node-class` và `--reference-class`. Mặc định là `--route-rule screen` (commit `7ccedb1`, 11/12): node khác loại chỉ chốt WA/RE/MLE/OLE/CE, còn mọi AC và TLE chấm trên node tham chiếu. `--route-rule margin` (dải một phía, `--route-margin`, commit `c416697`) chỉ còn để tái lập các đợt node-pe, và worker in cảnh báo khi nó được bật. Ngưỡng `r_min` chưa có trong code. CE do vượt giới hạn thời gian dịch cũng phụ thuộc tốc độ node, nên với mọi quy tắc nó không được chốt trên node khác loại. Node tham chiếu dịch lại, vì bản dịch lỗi do timeout không bao giờ được dùng lại (cột `builds.timed_out`). Giả định còn lại của sàng lọc: đầu ra của chương trình không phụ thuộc tốc độ chạy. Chương trình tự đọc đồng hồ là ngoại lệ, chưa xử lý.
- Hệ số node theo loại tải (mục 8, mục 9) bị bác bằng thí nghiệm. Không hệ số đơn nào (canary, theo ngôn ngữ, theo loại tải từ bộ đếm) chuyển TL đủ chính xác giữa nhân P và nhân E (node-pe-1: HN4 so với M2 và HN5 không đạt). Hệ số canary vẫn được nhân vào TL khi node khác loại chấm sơ bộ, nhưng không chốt AC/TLE.
- `tnorm` dừng ở nghiên cứu, vì còn sai 1–3% (báo cáo §8).
- `analysis` in khoảng tin cậy bootstrap theo bài nộp (mọi test của một bài nộp được lấy mẫu lại cùng nhau). Khoảng theo từng cặp (bài nộp, test) vẫn có trong `summarize`.
- Sửa theo rà soát lần hai (11/12):
  - Bản dịch dùng chung chỉ được dùng lại khi thư mục và mọi tệp kết quả có trên máy đang chấm (`worker.build_usable`).
  - Kết thúc job và thêm job chuyển về node tham chiếu nằm trong một giao dịch (`Store.finish_and_route`), nên worker đã mất lease không chuyển job lần nữa.
  - Node khác loại chỉ nhận job mới sau `--route-defer` giây (mặc định 2), để node tham chiếu đang rảnh nhận trước.
  - Heap Java: profile nghiên cứu giữ 768 MB (mọi thí nghiệm); profile `contest`, `contest_turbo` (`heap_from_ml`) cấp heap = ML − `heap_reserve_mb` (64 MB). Vẫn `-Xms = -Xmx`. `java.lang.OutOfMemoryError` → MLE (`verdict.base.hard_outcome`).
  - Trang kỳ thi hiện TL theo từng ngôn ngữ (`core.limits.resolve` với profile của kỳ thi).
  - Thời gian chờ 30 s của `pl1_rerun` chưa được kiểm: mô phỏng lấy lần chạy lại từ các lần đo sau ≥ 120 s nghỉ.
Nhật ký chi tiết: `oj_context.md`.)

## 0. Trạng thái triển khai (03/12)
- **[đã có]** `oj/` chạy bằng `python3 -m oj ...`: `core` (models, problems), `lang` (languages.yaml), `sandbox` (isolate, direct), `measure` (perf trong box, meta isolate, hwstate có lấy mẫu trong lúc chạy và MSR 0x64F khi sudo), `store` (SQLite, `runs` append-only bằng trigger), `verdict` (engine + wall_fixed, cpu_fixed, cpu_lang_mult, virtual_time, best_of_k, median_of_k, adaptive), `worker` (hàng đợi bảng jobs), `experiments` (plan YAML, run theo đoạn đổi turbo + đợi nguội, replay, import JSONL của runner.py), `analysis` (ρ, tỉ lệ phán sai, CI bootstrap, chênh lệch ngôn ngữ), 18 test đơn vị. Dữ liệu pilot đã nạp (`pilot-20261203`).
- **[đã có]** Giới hạn sandbox = 3 × TL (+1 s); mọi chính sách nhận `tl_mode=rel, r=...` để mô phỏng bài sát ngưỡng.
- **Chưa thử:** `experiment run` có đoạn đổi turbo (sudo). **Chưa làm:** `lang_calibrated`, oracle chế độ `abs` quy đổi giữa cấu hình, `nodes/`, `contest/`, `bytecode_py`, `tnorm`, `pl1_rejudge`, web/API.
- Hiện "profile" (`config/profiles.yaml`: default, controlled, turbo, realistic, direct) đóng vai trò cấu hình worker. Thiết kế dưới đây nâng profile thành **node** (mục 9).

## 0b. Trạng thái trên nhánh `oj-contest` (04/12, commit `43195a1` → `dd9106a`)
- **[đã có] Gia cố sandbox và contest:** compile trong isolate (box chạy + 100, giới hạn bộ nhớ/tiến trình/thời gian/fsize), biến môi trường theo danh sách trắng, mount `/etc/alternatives`, `--fsize` + verdict **OLE**; profile `contest` (dừng ở test sai đầu tiên, sandbox 1.1 × TL + 0.2 s, tắt perf/sampler); job có lease/heartbeat/attempts, ưu tiên (contest > chấm lại > thí nghiệm) và xoay vòng theo người dùng; `oj-hwd` (daemon root chỉ đọc MSR/RAPL, worker không cần sudo).
- **[đã có] `contest/`** (luật ICPC: phạt 20 phút, freeze, finalize, đồng hạng, giải đầu tiên; user scrypt, đăng ký, giới hạn tần suất nộp, chấm lại theo bài/lỗi/sát ngưỡng/suspect) và **web/API** (FastAPI: trang thi, đề, nộp bài, bảng xếp hạng SSE, trang quản trị; phiên lưu SHA-256, cookie HttpOnly + kiểm tra Origin, CSP, chặn đăng nhập sai, cache bảng xếp hạng).
- **[đã có, một phần của `nodes/`]** `worker/health.py`: canary compute/memory, hiệu chỉnh theo worker `host:boxN`, hệ số TL so với worker tham chiếu (trung bình nhân, kẹp [0.67, 1.5]; *[11/12]* nay là [0.4, 2.5]), kiểm tra định kỳ, lệch hai lần liên tiếp → cách ly + đánh dấu job nghi ngờ, tự trở lại. Policy **`pl1_rerun`** (= `pl1_rejudge` ở mục 6).
- **[đã có] Triển khai:** PostgreSQL tùy chọn (`OJ_DB=postgresql://...`, `FOR UPDATE SKIP LOCKED`, pool), mã nguồn bài nộp lưu trong DB cho worker nhiều máy, Docker Compose (Postgres + web + Caddy), unit systemd cho worker (isolate không chạy trong container), `scripts/loadtest.py`. 75 test, chạy được trên cả SQLite và PostgreSQL.
- **[đã có, 04/12 sau khi hợp nhất tài liệu]** `node_id` trong mỗi lần chạy (+ TL đã dùng); bảng **`lang_limits`** và `oj limits compute|show|set|clear` (TL theo (bài, ngôn ngữ) từ `problems/<id>/refs/<lang>/{pass,tle}/*`, mục 7 và tầng 2 của định nghĩa công bằng); kỳ thi không có `lang_limits` thì dùng TL × `tl_mult` (trước đó `cpu_fixed` dùng cùng TL cho mọi ngôn ngữ); `oj contest whatif` (bảng xếp hạng theo chính sách khác từ lần chạy đã ghi, mục 15 bước 3); `PYTHONHASHSEED=0`, JVM `-Xms=-Xmx` + SerialGC (mục 5, chưa bật chỉ-C1).
- **Vẫn chưa làm:** `tnorm` (dừng ở nghiên cứu), `bytecode_py`, `node_env`, `cgroup`, `lang_calibrated` theo loại tải, `adaptive_sprt` (*[11/12]* chấm lại trên node khác đã có, xem ghi chú đầu tệp), hệ số node theo loại tải và `node_normalized` (*[11/12]* hệ số theo loại tải bị bác, xem ghi chú đầu tệp), mô phỏng node (`nodes.yaml`), oracle `abs` quy đổi giữa cấu hình, `adversarial/`, phiên bản hoá test.

## 1. Mục tiêu thiết kế
Hệ thống vừa là **OJ tối thiểu cho contest online** (luật ICPC) vừa là **nền tảng thí nghiệm** cho câu hỏi "verdict có công bằng không" — giữa các lần chạy, giữa các node và giữa các ngôn ngữ. Sáu nguyên tắc:

1. **Tách thực thi, đo đạc và quyết định.** Sandbox chỉ chạy; collector chỉ đo; chính sách verdict chỉ quyết định.
2. **Lưu phép đo thô của mọi lần chạy**, kèm node và môi trường.
3. **Verdict là hàm thuần của phép đo thô** → **replay offline** với chính sách khác mà không chạy lại bài nộp.
4. **Mọi lựa chọn chưa chốt là cấu hình:** thước đo theo ngôn ngữ, giới hạn theo (bài, ngôn ngữ), chấm lại, hồ sơ node.
5. **Node là công dân hạng nhất:** mỗi worker thuộc một node có hồ sơ, hệ số hiệu chỉnh và trạng thái sức khỏe; hệ thống chấp nhận node không đồng nhất.
6. **Đơn giản:** Python, SQLite, isolate trên máy thật. Không Docker/Redis/microservice trong MVP; "nhiều node" ban đầu là nhiều worker với hồ sơ khác nhau trên cùng một máy (mô phỏng). *[nhánh oj-contest]* Vẫn chạy được chỉ với SQLite trên một máy; PostgreSQL và Compose là tùy chọn khi triển khai nhiều máy/cloud.

## 2. Tổng quan

```
 CLI / API ─▶ Submission & Problem store ─▶ Job queue (SQLite)
                                                │
                    ┌───────────────────────────┼────────────────────────────┐
                    ▼                           ▼                            ▼
             ┌────────────┐              ┌────────────┐               ┌────────────┐
             │ Worker@N1  │              │ Worker@N2  │      ...      │ Worker@Nk  │
             │ (P-core,   │              │ (E-core,   │               │ (P-core +  │
             │  turbo on) │              │  turbo off)│               │  noisy nbr)│
             └─────┬──────┘              └─────┬──────┘               └─────┬──────┘
                   │  RunSpec                  │                            │
                   ▼                           ▼                            ▼
          Sandbox backend (isolate | direct) + Collectors theo ngôn ngữ
          (isolate meta, perf, cgroup, hwstate, bytecode Python, node env)
                   │ RunRecord (thô, có node_id)
                   ▼
   ┌────────────────────────┐   ┌──────────────────────┐   ┌───────────────────────┐
   │ Raw run store (bất biến)│◀─▶│ Verdict engine +     │──▶│ Kết quả ICPC (AC/WA/  │
   └──────────┬─────────────┘   │ Policy (theo ngôn ngữ│   │ TLE/...), scoreboard  │
              │                 │ và node)             │   └───────────────────────┘
              │                 └──────────┬───────────┘
              │                    cần chạy thêm? → chọn node khác / node tham chiếu
              ▼
   ┌────────────────────────┐   ┌──────────────────────┐
   │ Node calibration &     │   │ Experiment harness   │
   │ health (known-answer,  │   │ (kế hoạch, xáo trộn,  │
   │ canary, hệ số, CV)     │   │ replay, chỉ số)      │
   └────────────────────────┘   └──────────────────────┘
```

Ba luồng dùng chung lõi:
- **Chấm:** bài nộp → biên dịch → chạy từng test trên một node → bản ghi thô → chính sách → verdict (có thể xin chạy thêm trên node khác).
- **Hiệu chỉnh node:** khi node khởi động và định kỳ → chạy bộ known-answer / canary → cập nhật hệ số tốc độ, CV, trạng thái (healthy / degraded / quarantined).
- **Thí nghiệm:** kế hoạch (bài nộp × node × yếu tố × số lần) → xáo trộn → chạy → replay nhiều chính sách → chỉ số công bằng.

## 3. Các module

| Module | Trách nhiệm | Ghi chú |
|---|---|---|
| `core/models` | Problem, TestCase, Language, Submission, Node, RunSpec, RunRecord, Decision | dataclass |
| `lang/` | Đăng ký ngôn ngữ: biên dịch, chạy, cờ runtime tất định (JVM C1/SerialGC, `GOMAXPROCS=1`, `GOGC`, `PYTHONHASHSEED`), **thước đo mặc định** | YAML |
| `sandbox/` | `Backend.run(RunSpec) -> RawRun`; `IsolateBackend`, `DirectBackend` | `direct` chỉ để đo |
| `measure/` | **[đã có]** `isolate_meta`, `perf` trong box (cycles, instructions, "% running", `stalls_l3`/`stalls_l2`), `hwstate` (nhiệt, xung nhịp, turbo trước/trong/sau; thermal_throttle; MSR 0x64F lý do giới hạn; RAPL nếu đọc được). **[mới]** `cgroup` (`cpu.stat` gồm throttling), `node_env` (steal time từ `/proc/stat`, model CPU, số bài chạy song song), `bytecode_py` (`sys.monitoring`), `bytecode_java` (agent, tùy chọn), load/store cho thước đo lai | lỗi collector không làm hỏng lần chạy |
| `nodes/` | **[mới; một phần đã có trong `worker/health.py`]** Hồ sơ node, đăng ký worker, hiệu chỉnh (known-answer → hệ số tốc độ, CV), canary xen kẽ, trạng thái sức khỏe, phát hiện node lệch | |
| `worker/` | Nhận job, áp hồ sơ node, biên dịch một lần, chạy test theo yêu cầu engine, chèn canary | |
| `store/` | SQLite: bài toán, bài nộp, job, nodes, calibrations, **runs (bất biến)**, evaluations | append-only cho `runs` |
| `verdict/` | Giao diện Policy; engine điều phối, chọn node cho lần chạy thêm | thuần |
| `contest/` | **[đã có, nhánh oj-contest]** Luật ICPC: verdict bài → bảng xếp hạng (số bài, phạt 20 phút, đồng hạng) | đơn giản, không đổi theo chính sách |
| `experiments/` | Kế hoạch YAML, xáo trộn có seed, mô phỏng node (P/E-core, turbo, tải nền, `cpu.max`), replay | thay `runner.py` |
| `adversarial/` | **[mới]** Bộ chương trình đối kháng cho virtual time theo ngôn ngữ (phá cache, đẩy việc vào kernel, dồn việc vào builtin, SIMD) | cho đóng góp (A) |
| `analysis/` | ρ, ρ₀, đảo verdict giữa node, tỉ lệ phán sai theo ngôn ngữ, bootstrap CI, Pareto tất định–trung thực | |
| `cli/`, `web/` **[đã có, nhánh oj-contest]** | `oj submit`, `oj judge`, `oj replay`, `oj node calibrate`, `oj experiment run`, `oj scoreboard` | web chỉ làm cuối |

## 4. Giao diện chính (phác thảo Python)

```python
@dataclass(frozen=True)
class Node:
    node_id: str
    profile: str                 # vd "pcore_turbo", "ecore", "pcore_noisy", "container_quota"
    cpus: list[int]
    cpu_model: str
    has_pmu: bool                # perf dùng được không

@dataclass(frozen=True)
class RunSpec:
    submission_id: str; test_id: str; rep: int
    node_id: str
    cmd: list[str]; files: dict[str, bytes]
    limits: Limits               # giới hạn sandbox, RỘNG hơn ngưỡng verdict (vd 3×)
    metrics: list[str]           # collector cần bật, theo ngôn ngữ
    backend: str                 # "isolate" | "direct"

@dataclass(frozen=True)
class RunRecord:                 # một dòng bất biến
    run_id: str; spec: RunSpec; started_at: float; order_idx: int; seed: int
    wall_s: float | None; cpu_user_s: float | None; cpu_sys_s: float | None
    cycles: float | None; instructions: float | None; pct_running: float | None
    loads: float | None; stores: float | None          # tùy chọn, cho thước đo lai
    bytecodes: int | None                               # Python / Java
    stalls_l3: float | None      # [đã có] chu kỳ chờ L3 miss, dùng cho T_norm
    limit_frac: dict | None      # [đã có, trong hw during] tỉ lệ mẫu có từng lý do giới hạn (PL1, Thermal...)
    mem_peak_kb: int | None; cpu_throttled_us: int | None
    exit_code: int | None; signal: int | None; sandbox_status: str | None
    output_sha1: str
    node_factor: float | None    # hệ số hiệu chỉnh node tại thời điểm chạy
    steal_ms: float | None; concurrent_runs: int | None
    hw_before: dict; hw_after: dict

class Policy(Protocol):
    name: str
    def decide(self, runs: list[RunRecord], test: TestCase, lang: Language,
               limits: "LangLimits") -> "Decision": ...

@dataclass
class Decision:
    verdict: str | None          # AC/WA/TLE/MLE/RE, None nếu chưa đủ chắc
    need_more_runs: int = 0
    prefer_other_node: bool = False
    confidence: float | None = None
```

- `LangLimits`: giới hạn cho cặp (bài, ngôn ngữ) theo **đơn vị của thước đo ngôn ngữ đó** (lệnh máy, bytecode, giây quy đổi…), sinh ra từ lời giải tham chiếu (`oj calibrate-limits`), kèm giới hạn wall bảo vệ.
- Engine gọi `decide`; nếu cần chạy thêm, ưu tiên node khác hoặc node tham chiếu. Replay lấy dần các lần chạy đã lưu theo đúng thứ tự.

## 5. Thước đo theo ngôn ngữ

| Ngôn ngữ | Thước đo chính | Thước đo phụ / để so sánh | Điểm mù cần bù |
|---|---|---|---|
| C/C++ | lệnh máy (perf, user mode) | CPU time, cycles, thước đo lai | cache, kernel, SIMD |
| Python | **số bytecode** (`sys.monitoring`) | lệnh máy (perf), CPU time | builtin viết bằng C → tính phí theo kích thước hoặc thước đo lai |
| Java | lệnh máy với JVM tất định (C1, SerialGC, heap cố định) | đếm bytecode (agent, tùy chọn), CPU time | native/intrinsic, chi phí JIT/GC |
| Go (tùy chọn) | lệnh máy với `GOMAXPROCS=1`, `GOGC` cố định | CPU time | GC, luồng runtime |

Không quy đổi đơn vị giữa các ngôn ngữ. Khi node không có PMU, thước đo bytecode vẫn dùng được; ngôn ngữ dựa vào perf rơi về CPU time có hiệu chỉnh node + chấm lại thích ứng.

## 6. Các chính sách verdict để so sánh

| Chính sách | Quy tắc | Vai trò |
|---|---|---|
| `wall_fixed` | wall ≤ TL, 1 lần | baseline **[đã có]** |
| `cpu_fixed` | user+sys ≤ TL, 1 lần | baseline (isolate mặc định) **[đã có]** |
| `cpu_lang_mult` | CPU ≤ TL × `tl_mult` của ngôn ngữ | baseline đa ngôn ngữ **[đã có]** |
| `virtual_time` (= `virtual_time_poi`) | instructions (hoặc cycles) ≤ TL × `rate`, một tỉ lệ chung | baseline theo POI **[đã có]** |
| `best_of_k` / `median_of_k` | chạy k lần | chấm lại theo kinh nghiệm **[đã có]** |
| `adaptive` | sát ngưỡng (±margin) thì chạy thêm, dừng khi P(median ≤ ngưỡng) ≥ 1−eps (kiểm định dấu); `discard_dirty` bỏ lần có PL1 > `pl1_max` hoặc "% running" < 99 | **[đã có]** phiên bản đầu của (C) |
| `pl1_rejudge` | lần đầu TLE và MSR báo PL1 ≥ 50% trong lúc chạy thì chạy lại (sau khi nguội) | **[đã có, nhánh oj-contest: `pl1_rerun`]** đề xuất (C); mô phỏng pilot: TLE oan 83% → 5.6% ở r = 1.05, 1.81 lần chạy; lặp lại ở đánh giá và hai đợt xác nhận (còn 2.9–8.4%) |
| `tnorm` | T_norm = (C_u − S)/f_ref + s·T_user + (T_cpu − T_user) ≤ TL | **[mới]** đề xuất (B); xem `oj_context.md` 15.3 |
| `node_normalized` | thời gian × hệ số node ≤ TL | **đề xuất (D)** |
| `lang_metric` | thước đo theo ngôn ngữ (mục 5) với giới hạn theo (bài, ngôn ngữ) | **đề xuất (B)** |
| `hybrid_counter` | a·lệnh + b·load/store + c·kernel ≤ giới hạn, hệ số fit từ bộ hiệu chỉnh | **đề xuất (B)** |
| `lang_calibrated` | giới hạn theo (bài, ngôn ngữ, **loại tải**) tối đa hóa khoảng cách nhóm nên qua / nên trượt, có tính nhiễu (pilot H4: hệ số theo ngôn ngữ không đủ) | **[mới]** đề xuất (C) |
| `adaptive_sprt` | như `adaptive` nhưng chạy thêm trên node khác; δ ước lượng theo CV gộp từng ngôn ngữ | **[mới]** đề xuất (C) |

Chính sách có thể ghép (vd `lang_metric` + `adaptive_sprt`). Ngoài chính sách, cấu hình chạy cũng là biến so sánh: turbo bật (B), tắt turbo (N), turbo bật + giãn cách (P, `--pace`). Pilot: N + 1 lần cho tỉ lệ sai 0.008 so với B + median 5 là 0.024, với chi phí 41%.

## 7. Lược đồ lưu trữ (SQLite)

**[đã có]** `problems`, `testcases`, `languages`, `submissions` (có `created_at`), `builds` (kết quả biên dịch), `jobs` (có `verdict`, `error`, `policy_params_json`), `runs` (append-only bằng trigger; có `profile`, `cpu_s`, `oom_killed`, `checker_ok`, `extra_json` chứa các trường mở rộng như `stalls_l3`, `during`), `evaluations` (có `profile`, `trial`, `run_ids_json`, `tl_s`), `experiments`. **[mới]** dưới đây: `nodes`, `calibrations`, `lang_limits`, cột `node_id` (hoặc dùng `profile` làm node id), `team_id`/`submitted_at` cho contest. *[nhánh oj-contest]* Đã thêm: cột lease/ưu tiên/suspect của `jobs`, `users`, `contests`, `contest_problems`, `contest_participants`, `contest_submissions`, `sessions`, `sources`, `worker_calibration`, `canary_runs`, `worker_events`; cùng schema chạy trên PostgreSQL. Lược đồ đích:

```
problems(id, name, tl_ms, ml_kb, checker)
testcases(id, problem_id, idx, input_path, answer_path)
languages(id, name, version, compile_cmd, run_cmd, runtime_flags, default_metric)
lang_limits(problem_id, language_id, metric, limit_value, wall_guard_ms,
            method, margin, computed_at)                 -- giới hạn theo (bài, ngôn ngữ)
submissions(id, problem_id, language_id, source_sha1, source_path,
            team_id, submitted_at, label, expected_class)  -- expected_class: should_pass / should_tle / borderline
nodes(node_id, profile, cpus, cpu_model, has_pmu, status, created_at)
calibrations(id, node_id, at, speed_factor, cv, suite_version, details_json)
jobs(id, submission_id, policy, status, created_at)
runs(run_id PK, submission_id, test_id, rep, node_id, backend, experiment_id,
     order_idx, seed, started_at, wall_s, cpu_user_s, cpu_sys_s, task_clock_ms,
     cycles, instructions, pct_running, loads, stores, bytecodes,
     mem_peak_kb, cpu_throttled_us, exit_code, signal, sandbox_status, output_sha1,
     node_factor, steal_ms, concurrent_runs, hw_before_json, hw_after_json)  -- append-only
evaluations(id, policy, policy_params_json, submission_id, test_id,
            verdict, runs_used, nodes_used, confidence, created_at)
experiments(id, plan_yaml, seed, started_at, machine_info_json, notes)
```

## 8. Hiệu chỉnh và sức khỏe node
- **Bộ hiệu chỉnh:** các chương trình known-answer (tính toán thuần, nặng bộ nhớ, tạo nhiều object; C++/Java/Python). Chạy khi node khởi động và mỗi T phút.
- **Hệ số tốc độ:** tỉ số giữa thời gian trên node và trên node tham chiếu, tính riêng cho từng loại tải (tính toán / bộ nhớ) vì hai loại không co giãn như nhau. *[11/12: bị bác]* Giữa nhân P và nhân E, không hệ số nào, kể cả theo loại tải, chuyển TL đủ chính xác (node-pe-1, HN5); thay bằng định tuyến về node tham chiếu, xem ghi chú đầu tệp.
- **Canary:** chèn một chương trình known-answer sau mỗi m bài nộp; nếu lệch quá ngưỡng thì node chuyển `degraded` (chỉ nhận bài không sát ngưỡng) hoặc `quarantined`.
- *[nhánh oj-contest]* Đã có: canary compute/memory sau mỗi 25 job hoặc 300 s, ngưỡng max(5%, 5 × rMAD mốc), lệch hai lần liên tiếp → cách ly (chưa có trạng thái `degraded`); hệ số tốc độ một con số (trung bình nhân hai canary), báo khi hai canary lệch nhau > 10%. Đo thật: tải nền trên core khác ×1.63, máy chạy pin/balanced ×1.98 → đều bị cách ly.
- **Phát hiện node lệch:** so tỉ lệ TLE theo node trên cùng bài nộp (từ dữ liệu chấm lại) bằng kiểm định thống kê.
- **Cấu hình khuyến nghị cho cloud (ghi trong báo cáo):** tránh máy burstable; mỗi bài trọn một lõi vật lý; cpuset thay vì CFS quota (Kubernetes CPU manager static); giới hạn số bài song song trên node.

## 9. Mô phỏng node không đồng nhất trên một máy

```yaml
nodes:
  N1_pcore_turbo:   { cpus: [2],  turbo: on,  background: none }
  N2_ecore:         { cpus: [8],  turbo: on,  background: none }          # vi kiến trúc khác
  N3_pcore_noturbo: { cpus: [4],  turbo: off, background: none }          # xung nhịp khác (cần đổi toàn máy → chạy theo khối, ghi rõ)
  N4_pcore_noisy:   { cpus: [6],  turbo: on,  background: {cpu: 7, kind: cache_thrash} }  # hàng xóm ồn trên SMT sibling
  N5_quota:         { cpus: [0,1], turbo: on, cgroup_cpu_max: "50000 100000" }           # throttling kiểu container
```
Lưu ý: turbo là thiết lập toàn máy nên N1 và N3 không chạy đồng thời được; xử lý bằng khối thời gian xen kẽ và ghi rõ trong báo cáo. Steal time không mô phỏng được chính xác. Thêm một "node" quan trọng có sẵn dữ liệu: **N6_pl1_loaded** = P-core turbo ngay sau khối tải công suất cao (mô phỏng hàng xóm ồn về công suất; PL1 bật sau ~40 s).

Ánh xạ từ profile hiện có: `turbo`/`default` → N1, `controlled` → N3, `realistic` (box 9, không ghim) → node kiểu cloud không ghim. Mỗi node cần box isolate riêng có `boxN.cpus` tương ứng (box1 = CPU 2, box2 = CPU 4, box3 = CPU 6; E-core cần thêm box mới, ví dụ `box4.cpus=8`).

## 10. "Đáp án đúng" (oracle) để đo phán sai
- Mỗi bài thí nghiệm có lời giải tham chiếu cho từng ngôn ngữ: **nên qua** (đúng độ phức tạp) và **nên trượt** (sai độ phức tạp), cộng nhóm **sát ngưỡng**.
- Chi phí thật của mỗi bài nộp: median của 30–50 lần chạy trên node tham chiếu ở cấu hình kiểm soát (ghim P-core, SMT sibling rảnh, tắt turbo, máy rảnh).
- Hiện thực hiện tại (`analyze`): oracle chế độ `rel` (TL = r × median của chính bài ở profile tham chiếu; r < 0.98 phải TLE, r > 1.02 phải AC, dải ±band bị loại). Chế độ `abs` dùng median CPU của profile tham chiếu, **chưa quy đổi giữa cấu hình**.
- Bài học từ replay pilot: kết quả phụ thuộc mạnh vào định nghĩa oracle (ví dụ `discard_dirty` tệ khi oracle là median turbo, vì median turbo nằm ở trạng thái PL1).
- Tỉ lệ phán sai = tần suất chính sách cho TLE với nhóm nên qua (và AC với nhóm nên trượt), theo từng ngôn ngữ và từng node.
- Đây là lựa chọn phương pháp, phải viết rõ trong báo cáo.

## 11. Cấu trúc thư mục

Hiện có (**[đã có]**) và cần thêm (**[mới]**, đánh dấu `+`):

```
DACN/
  oj-lab/known/  pilot/  eval/        # dữ liệu đo, runner.py, phân tích pilot, bộ đánh giá
  oj/
  pyproject.toml  README.md
  config/ languages.yaml  profiles.yaml  + nodes.yaml  + calibration_suite.yaml
  problems/<id>/ problem.yaml  tests/  checker  + refs/<lang>/{pass,tle}/*
  scripts/register_pilot.sh
  oj/
    config.py  cli.py  __main__.py
    core/models.py  problems.py
    lang/registry.py
    sandbox/base.py  isolate.py  direct.py
    measure/perf.py  hwstate.py  isolate_meta.py  + cgroup.py  + node_env.py  + bytecode_py.py
    + nodes/registry.py  calibrate.py  health.py
    worker/worker.py  queue.py
    store/db.py  schema.sql
    verdict/base.py  engine.py  policies/fixed.py  adaptive.py  + tnorm.py  + pl1_rejudge.py  + lang_calibrated.py
    + contest/icpc.py
    experiments/plan.py  run.py  replay.py  importer.py  + simulate_nodes.py
    + adversarial/<lang>/*
    analysis/metrics.py  report.py
  experiments/plans/*.yaml
  tests/test_core.py   # unittest (18 test); thêm test cho luật ICPC, node, policy mới
  data/oj.sqlite
```
*[nhánh oj-contest]* Thực tế thêm: `oj/contest/` (service, scoreboard, auth; không phải `icpc.py`), `oj/web/` (app, security, cache, templates, static), `oj/worker/health.py` + `canary_src/`, `oj/measure/hwd.py`, `oj/store/pg.py`, `oj/verdict/policies/pl1.py`, `deploy/`, `scripts/loadtest.py`, `scripts/oj-hwd.service`, `tests/` 6 file (75 test).

## 12. Lựa chọn công nghệ
- **Python 3, SQLite, isolate v2** như trước. Nhiều node = nhiều tiến trình worker, mỗi worker một hồ sơ; chuyển sang nhiều máy thật chỉ cần worker kết nối tới store chung (sau MVP).
- **perf** bên trong sandbox nếu được; nếu không, verdict dùng meta isolate và thước đo bytecode; perf ở backend `direct` để giải thích.
- **Đếm bytecode Python:** `sys.monitoring` (Python 3.12+), chạy trong sandbox như một wrapper của chương trình thí sinh. Chậm ~5 lần, nên nới giới hạn wall tương ứng.
- **Giao diện:** CLI trước; web nhỏ (FastAPI + một trang scoreboard) chỉ khi còn thời gian. *[nhánh oj-contest]* Đã làm FastAPI (trong `oj/.venv`); PostgreSQL qua psycopg 3 (tùy chọn).

## 13. Lộ trình gợi ý

| Giai đoạn | Nội dung | Ước lượng |
|---|---|---|
| P0 | Sửa backend isolate (perf trong sandbox, Java chạy được) | **xong 02/12** |
| P1 | `core`, `lang`, `sandbox`, `measure`, `store`; `oj judge` một bài | **xong 03/12** (còn `bytecode_py`, `node_env`) |
| P2 | `verdict` + baseline; `oj replay` | **xong 03/12** (còn `contest/icpc`) |
| P3 | `experiments` | **xong 03/12** (còn `nodes`, mô phỏng node) |
| P3' | `nodes` (hồ sơ, hiệu chỉnh theo loại tải, canary) + `contest/icpc` + `bytecode_py` | 3–4 ngày; *[nhánh oj-contest 04/12: contest, canary/hiệu chỉnh theo worker, web, triển khai xong; còn hồ sơ node theo loại tải, `bytecode_py`]* |
| P4 | Pilot **xong 03/12**; đợt đánh giá **xong 03/12** + hai đợt xác nhận T_norm (*[nhánh oj-contest]*, `oj_context.md` 15.5–15.7); (bộ `eval`, BNPPNB, giả thuyết H1–H9 đã đăng ký); đảo verdict giữa node; ref nên qua / nên trượt mỗi ngôn ngữ | 1 tuần |
| P5 | Đề xuất: `lang_metric`, `node_normalized`, `lang_calibrated`, `adaptive_sprt` (+ `hybrid_counter`, bộ `adversarial` nếu chọn (A)/(B)); so sánh bằng replay | 1–1.5 tuần |
| P6 | Demo, báo cáo, slide | 1 tuần |

P0–P3 làm song song với việc đo hiện tại. Chọn 2–3 trong các đóng góp (A)–(D) trước P5 để không phình phạm vi.

## 14. Rủi ro và cách giảm
- **perf trong isolate** → đã giải quyết (perf chạy bên trong box, `--dir=/sys`, `-p` cộng thêm 2).
- **Nhánh cần sudo** (đổi turbo, MSR) từng có lỗi rò fd → luôn chạy thử ngắn trước đợt dài; runner tự khôi phục no_turbo.
- **Bytecode bỏ qua builtin** → tính phí builtin theo kích thước hoặc thước đo lai; đưa vào bộ đối kháng.
- **JVM trong sandbox** → giới hạn riêng; đo bộ nhớ bằng `cg-mem`.
- **Giới hạn sandbox giết chương trình sớm** → giới hạn sandbox rộng hơn ngưỡng verdict.
- **Mô phỏng node không giống cloud thật** → nêu rõ giới hạn; nếu có thể, thử một VM miễn phí để đối chiếu vài con số.
- **Phạm vi phình to** (web, tài khoản, AI) → không làm cho tới P6; AI không tham gia verdict. *[nhánh oj-contest]* Web và tài khoản đã làm sớm (theo yêu cầu của người dùng, làm phương án dự phòng nếu phần nghiên cứu không đạt).

## 15. Kịch bản demo
1. Contest giả lập kiểu ICPC với vài đội, bài nộp C++/Java/Python, có bài sát ngưỡng, chấm trên 3–5 "node" khác nhau.
2. Baseline: cùng bài nộp lúc AC lúc TLE tùy node; tỉ lệ phán sai khác nhau giữa ngôn ngữ; bảng xếp hạng thay đổi khi chấm lại.
3. Replay cùng dữ liệu với `lang_metric` + `node_normalized` + `adaptive_sprt`: đảo verdict giữa node và chênh lệch giữa ngôn ngữ giảm, với số lần chạy thêm có giới hạn; bảng xếp hạng ổn định.
4. Bảng độ nhạy và biểu đồ Pareto (tất định vs trung thực) của các thước đo; nếu làm (A), cho thấy chương trình đối kháng lách được virtual time kiểu POI và thước đo lai chặn được bao nhiêu.
