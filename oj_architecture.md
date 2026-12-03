# Kiến trúc đề xuất: OJ nghiên cứu chấm điểm công bằng

(Bản đề xuất ngày 03/12/2026. Đi kèm `claude/oj_context.md`.)

## 1. Mục tiêu thiết kế
Hệ thống vừa là **OJ tối thiểu chạy được** vừa là **nền tảng thí nghiệm** cho câu hỏi "verdict có công bằng không". Năm nguyên tắc:

1. **Tách thực thi, đo đạc và quyết định.** Sandbox chỉ chạy chương trình; bộ thu thập chỉ đo; chính sách verdict chỉ quyết định.
2. **Lưu phép đo thô của mọi lần chạy.** Không lưu riêng verdict mà không lưu dữ liệu sinh ra nó.
3. **Verdict là hàm thuần của phép đo thô.** Cùng dữ liệu, cùng chính sách thì cùng kết quả. Nhờ vậy có thể **chạy lại verdict offline (replay)** với chính sách khác mà không chạy lại bài nộp.
4. **Mọi lựa chọn chưa chốt là cấu hình.** Thước đo thời gian, giới hạn theo ngôn ngữ, quy tắc chấm lại, ghim CPU, turbo, cờ JVM.
5. **Một máy, đơn giản.** Python, SQLite, isolate. Không dùng Docker, Redis hay microservice trong MVP.

## 2. Tổng quan

```
             ┌──────────────┐
 CLI / API ─▶│ Submission & │──▶ Job queue (SQLite)
             │ Problem store│            │
             └──────────────┘            ▼
                                ┌──────────────────┐   hồ sơ worker (profile):
                                │ Worker           │◀─ CPU, turbo, cooldown,
                                │  compile → run   │   cờ runtime, số lần lặp
                                └───────┬──────────┘
                                        │ RunSpec
                                        ▼
                     ┌───────────────────────────────────┐
                     │ Sandbox backend                   │
                     │  isolate (chấm thật) | direct (đo) │
                     │ + Collectors: isolate meta, perf,  │
                     │   cgroup, trạng thái phần cứng     │
                     └───────┬───────────────────────────┘
                             │ RunRecord (thô)
                             ▼
                     ┌──────────────────┐      ┌───────────────────┐
                     │ Raw run store    │─────▶│ Verdict engine    │
                     │ (SQLite, bất biến)│◀────│  + các Policy      │
                     └──────┬───────────┘ cần  └─────────┬─────────┘
                            │          chạy thêm?        │ Verdict
                            ▼                            ▼
                 ┌────────────────────┐      ┌────────────────────┐
                 │ Experiment harness │      │ Kết quả cho người  │
                 │ (kế hoạch, xáo trộn,│      │ dùng (CLI/web nhỏ) │
                 │  replay, chỉ số)   │      └────────────────────┘
                 └────────────────────┘
```

Hai luồng dùng chung lõi:
- **Luồng chấm:** bài nộp → biên dịch → chạy từng test → bản ghi thô → chính sách → verdict.
- **Luồng thí nghiệm:** kế hoạch (chương trình × yếu tố × mức × số lần) → xáo trộn → chạy qua cùng lõi → replay nhiều chính sách → chỉ số công bằng.

## 3. Các module

| Module | Trách nhiệm | Ghi chú |
|---|---|---|
| `core/models` | Kiểu dữ liệu: Problem, TestCase, Language, Submission, RunSpec, RunRecord, TestVerdict, SubmissionVerdict | dataclass, không có logic |
| `lang/` | Đăng ký ngôn ngữ: lệnh biên dịch, lệnh chạy, file cần copy, cờ runtime, giới hạn tiến trình/bộ nhớ riêng | cấu hình YAML; Java cần `-p` lớn hơn và bộ nhớ ảo lớn |
| `sandbox/` | Giao diện `Backend.run(RunSpec) -> RawRun`; cài đặt `IsolateBackend` và `DirectBackend` | `direct` chỉ để đo, không an toàn |
| `measure/` | Collectors: meta isolate (`time`, `time-wall`, `cg-mem`, `exitcode`, `status`), perf (cycles, instructions, "% running"), cgroup (`memory.peak`, `cpu.stat`), phần cứng (nhiệt, xung nhịp, no_turbo) trước/sau | mỗi collector tùy chọn, lỗi không làm hỏng lần chạy |
| `worker/` | Nhận job, áp hồ sơ (ghim CPU, cooldown, kiểm tra turbo), biên dịch một lần, chạy test theo yêu cầu của engine | biên dịch đo riêng, không tính vào thời gian |
| `store/` | SQLite: bài toán, bài nộp, job, **runs (bất biến)**, evaluations | append-only cho `runs` |
| `verdict/` | Giao diện Policy và các cài đặt; engine điều phối, kể cả chấm lại thích ứng | thuần, kiểm thử đơn vị dễ |
| `experiments/` | Kế hoạch YAML, xáo trộn có seed, chạy, replay, xuất dữ liệu | thay thế `runner.py` hiện tại |
| `analysis/` | ρ, ρ₀, CV, tỉ lệ phán sai theo ngôn ngữ, bootstrap CI, bảng độ nhạy | script/notebook |
| `cli/` (và `api/` tùy chọn) | `oj submit`, `oj judge`, `oj replay`, `oj experiment run` | web chỉ làm cuối nếu dư thời gian |

## 4. Giao diện chính (phác thảo Python)

```python
@dataclass(frozen=True)
class RunSpec:
    submission_id: str; test_id: str; rep: int
    cmd: list[str]; files: dict[str, bytes]
    limits: Limits              # TL/WL/mem/procs của sandbox (rộng hơn ngưỡng verdict)
    profile: str                # tên hồ sơ worker
    backend: str                # "isolate" | "direct"

@dataclass(frozen=True)
class RunRecord:                # một dòng bất biến trong store
    run_id: str; spec: RunSpec; started_at: float; order_idx: int; seed: int
    wall_s: float | None; cpu_user_s: float | None; cpu_sys_s: float | None
    cycles: float | None; instructions: float | None; pct_running: float | None
    mem_peak_kb: int | None; exit_code: int | None; signal: int | None
    sandbox_status: str | None; output_sha1: str
    hw_before: dict; hw_after: dict

class Policy(Protocol):
    name: str
    def decide(self, runs: list[RunRecord], test: TestCase, lang: Language) -> "Decision": ...

@dataclass
class Decision:
    verdict: str | None         # AC/WA/TLE/MLE/RE, hoặc None nếu chưa đủ chắc
    need_more_runs: int = 0     # chấm lại thích ứng: xin thêm k lần
    confidence: float | None = None
```

Engine gọi `decide`; nếu `need_more_runs > 0` thì yêu cầu worker chạy thêm (trong ngân sách tối đa). Replay offline chỉ gọi `decide` trên các bản ghi đã lưu (với chính sách thích ứng, replay lấy dần các lần chạy theo thứ tự đã lưu).

**Lưu ý quan trọng:** giới hạn của sandbox (`Limits`) phải **rộng hơn** ngưỡng verdict (ví dụ gấp 3 lần) để chương trình chạy hết và ta đo được thời gian thật. Ngưỡng TLE được chính sách áp dụng sau. Nếu không, chương trình bị giết sớm và dữ liệu replay mất giá trị.

## 5. Các chính sách verdict dự kiến (để so sánh)

| Chính sách | Quy tắc | Vai trò |
|---|---|---|
| `wall_fixed` | wall ≤ TL, chạy 1 lần | baseline phổ biến |
| `cpu_fixed` | user+sys ≤ TL, 1 lần | baseline phổ biến (isolate mặc định) |
| `cpu_lang_mult` | CPU ≤ TL × hệ số ngôn ngữ đặt tay | baseline đa ngôn ngữ |
| `virtual_time` | instructions (hoặc cycles) quy đổi ≤ ngưỡng, hiệu chỉnh từ lời giải tham chiếu | baseline theo tiền lệ |
| `best_of_k` / `median_of_k` | chạy k lần, lấy min/median | chấm lại kiểu kinh nghiệm |
| `adaptive` | chỉ chạy thêm khi gần ngưỡng; dừng khi kiểm định tuần tự đủ chắc (xác suất phán sai ≤ ε) | **đề xuất chính** |
| `lang_calibrated` | hệ số ngôn ngữ chọn từ dữ liệu để cân bằng tỉ lệ phán sai | **đề xuất chính** |

## 6. Lược đồ lưu trữ (SQLite)

```
problems(id, name, tl_ms, ml_kb, checker)
testcases(id, problem_id, idx, input_path, answer_path)
languages(id, name, version, compile_cmd, run_cmd, runtime_flags)
submissions(id, problem_id, language_id, source_sha1, source_path,
            label, expected_class, note)          -- label/expected_class cho dữ liệu thí nghiệm
jobs(id, submission_id, profile, policy, status, created_at)
runs(run_id PK, submission_id, test_id, rep, profile, backend, experiment_id,
     order_idx, seed, started_at, wall_s, cpu_user_s, cpu_sys_s, task_clock_ms,
     cycles, instructions, pct_running, mem_peak_kb, exit_code, signal,
     sandbox_status, output_sha1, hw_before_json, hw_after_json)   -- append-only
evaluations(id, policy, policy_params_json, submission_id, test_id,
            verdict, runs_used, confidence, created_at)
experiments(id, plan_yaml, seed, started_at, machine_info_json, notes)
```

## 7. "Đáp án đúng" để đo phán sai
Để nói một verdict là sai, cần một **tham chiếu (oracle)** cho từng bài nộp. Đề xuất:
- Chạy mỗi bài nộp nhiều lần (ví dụ 30–50) trong **cấu hình kiểm soát** (ghim P-core, SMT sibling rảnh, tắt turbo, máy rảnh, cooldown), lấy median làm "chi phí thật".
- Quy đổi về thang của cấu hình chuẩn (turbo bật) bằng tỉ lệ đo trên lời giải tham chiếu, rồi xếp mỗi bài vào `should_pass`, `should_tle` hoặc `borderline` (trong ±x% ngưỡng).
- Tỉ lệ phán sai = tần suất chính sách cho TLE với `should_pass` (và ngược lại) dưới các điều kiện nhiễu.

Đây là một lựa chọn phương pháp cần viết rõ trong báo cáo, vì kết luận phụ thuộc vào nó.

## 8. Hồ sơ worker (ví dụ)

```yaml
profiles:
  controlled:  { cpus: [2], smt_sibling_idle: true, expect_no_turbo: 1, cooldown_s: 2, max_concurrency: 1 }
  default:     { cpus: [2], expect_no_turbo: 0, cooldown_s: 0, max_concurrency: 1 }
  realistic:   { cpus: [0-7], expect_no_turbo: 0, cooldown_s: 0, max_concurrency: 4 }
```
Worker **ghi lại** trạng thái thực tế (không tự đổi turbo); nếu khác kỳ vọng thì gắn cờ lần chạy. Số worker chạy song song cũng là một yếu tố nhiễu cần đo, nên MVP bắt đầu với một worker.

## 9. Cấu trúc thư mục

```
oj/
  pyproject.toml
  config/ languages.yaml  profiles.yaml
  problems/<id>/ problem.yaml  tests/  checker (tùy chọn)
  oj/
    core/models.py
    lang/registry.py
    sandbox/base.py  isolate.py  direct.py
    measure/perf.py  cgroup.py  hwstate.py  isolate_meta.py
    worker/worker.py  queue.py
    store/db.py  schema.sql
    verdict/base.py  engine.py  policies/*.py
    experiments/plan.py  run.py  replay.py
    analysis/metrics.py  report.py
    cli.py
  experiments/plans/*.yaml
  submissions/<bộ dữ liệu thí nghiệm>/
  tests/            # pytest: policy, parser perf/meta, replay
  data/oj.sqlite
```

## 10. Lựa chọn công nghệ
- **Python 3**: nhanh để viết, khớp với `runner.py` hiện có. Phần đo nhạy thời gian nằm trong isolate/perf, không phụ thuộc tốc độ Python.
- **SQLite**: một file, đủ cho một máy, dễ chuyển sang pandas để phân tích.
- **isolate v2 (cgroup v2)**: sandbox thật cho luồng chấm. `direct` chỉ dùng cho thí nghiệm đo.
- **perf** chạy bên trong sandbox nếu được phép; nếu không, dùng meta của isolate cho verdict và perf ở backend `direct` để giải thích.
- **Hàng đợi**: bảng `jobs` trong SQLite + một tiến trình worker. Không cần Redis.
- **Giao diện**: CLI trước. Web (FastAPI + một trang) chỉ khi còn thời gian, dùng cho demo.

## 11. Lộ trình gợi ý
| Giai đoạn | Nội dung | Ước lượng |
|---|---|---|
| P0 | Sửa backend isolate (perf trong sandbox, Java chạy được) | 1–2 ngày |
| P1 | `core`, `lang`, `sandbox`, `measure`, `store`; lệnh `oj judge` cho một bài | 3–4 ngày |
| P2 | `verdict` + `wall_fixed`, `cpu_fixed`, `median_of_k`; `oj replay` | 2–3 ngày |
| P3 | `experiments` (chuyển `runner.py` vào), kế hoạch YAML, xáo trộn | 2 ngày |
| P4 | Bộ bài nộp thí nghiệm (~20, có nhóm sát ngưỡng), oracle, pilot ρ₀, bảng độ nhạy | 1–2 tuần |
| P5 | `adaptive` và `lang_calibrated`; so sánh tất cả chính sách bằng replay | 1 tuần |
| P6 | Demo (CLI hoặc web nhỏ), báo cáo, slide | 1 tuần |

P0–P3 có thể chạy song song với việc đo hiện tại; P4 trở đi cần lõi đã xong.

## 12. Rủi ro và cách giảm
- **perf không đếm được bên trong isolate** → dùng meta isolate cho verdict; giữ backend `direct` cho phần giải thích.
- **Java/JVM trong sandbox** (nhiều luồng, bộ nhớ ảo lớn) → giới hạn riêng trong `languages.yaml`; đo bộ nhớ bằng `cg-mem` thay vì giới hạn địa chỉ.
- **Giới hạn sandbox giết chương trình trước khi đo xong** → giới hạn sandbox rộng hơn ngưỡng verdict.
- **Nhiễu do chính hệ thống** (nhiều worker, logging) → bắt đầu một worker; đo tác động khi tăng số worker như một yếu tố.
- **Phạm vi phình to** (web, tài khoản, contest) → không làm cho tới P6.

## 13. Kịch bản demo
1. Nộp cùng một bộ bài (C++, Java, Python; có bài sát ngưỡng) dưới cấu hình `default`.
2. Cho thấy cùng một bài lúc AC lúc TLE (tỉ lệ đảo verdict), và tỉ lệ phán sai khác nhau giữa ngôn ngữ.
3. Replay cùng dữ liệu với `adaptive` và `lang_calibrated`: tỉ lệ đảo và chênh lệch giữa ngôn ngữ giảm, với số lần chạy thêm có giới hạn.
4. Bảng độ nhạy: yếu tố nào gây bao nhiêu nhiễu, biện pháp nào giảm được.
