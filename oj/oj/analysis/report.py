"""Text tables for the CLI."""
from __future__ import annotations

from .metrics import lang_gap


def fmt_ci(ci) -> str:
    return "" if not ci or ci[0] != ci[0] else f"[{ci[0]:.3f},{ci[1]:.3f}]"


def print_summary(summary: list[dict], out=print) -> None:
    out(f"{'policy':44s} {'r':>5s} {'profile':10s} {'lang':5s} {'cases':>5s} {'subs':>4s} {'rho':>6s} "
        f"{'rho 95% CI':>15s} {'mis':>6s} {'mis 95% CI':>15s} {'runs':>5s}")
    for s in summary:
        r = "" if s["r"] is None else f"{s['r']:.2f}"
        mis = "" if s["mis"] is None else f"{s['mis']:.3f}"
        out(f"{s['policy'][:44]:44s} {r:>5s} {s['profile']:10s} {s['lang']:5s} {s['cases']:5d} {s['subs']:4d} "
            f"{s['rho']:6.3f} {fmt_ci(s['rho_ci_sub']):>15s} {mis:>6s} {fmt_ci(s['mis_ci_sub']):>15s} {s['runs']:5.2f}")
    out("95% CI: bootstrap over submissions (all tests of a submission resampled together); empty with one submission.")
    gaps = lang_gap(summary)
    if gaps:
        out("\nLanguage gap in misjudgement rate (max - min over languages):")
        for (pol, r, prof), v in sorted(gaps.items(), key=lambda kv: tuple(str(k) for k in kv[0])):
            out(f"  {pol[:44]:44s} r={'' if r is None else f'{r:.2f}':5s} {prof:10s} {v:.3f}")
