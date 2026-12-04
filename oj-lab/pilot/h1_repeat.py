import sqlite3, json, statistics as st, collections, random, sys
db=sqlite3.connect(sys.argv[1]); db.row_factory=sqlite3.Row
cols=[r[1] for r in db.execute("PRAGMA table_info(runs)")]
print("cols:", [c for c in cols if c in("profile","cpu_s","wall_s","cycles","instructions")])
R=(0.95,1.05,1.10)
def q(xs,a):
    xs=sorted(xs); i=a*(len(xs)-1); f=int(i); return xs[f]+(xs[min(f+1,len(xs)-1)]-xs[f])*(i-f)
def w90(xs):
    return (q(xs,.95)-q(xs,.05))/st.median(xs)
def _old(xs):
    m=st.median(xs)
    # range of r where 0.01<p<0.99, p=P(x>r*m): instability band width in r units
    rs=[i/1000 for i in range(500,2001)]
    band=[r for r in rs if 0.01< sum(x>r*m for x in xs)/len(xs) <0.99]
    return (max(band)-min(band)) if band else 0.0
for e,mapn in (("pilot-20261203",{"B":"turbo","N":"controlled"}),("pilot-repeat-1",{})):
    g=collections.defaultdict(list); pl1=collections.Counter(); tot=collections.Counter()
    for r in db.execute("SELECT * FROM runs WHERE experiment_id=?",(e,)):
        x=json.loads(r["extra_json"] or "{}"); prof=mapn.get(r["profile"],r["profile"])
        lang=r["submission_id"].split("_")[1]
        g[(r["submission_id"],r["test_id"],prof)].append(r["cpu_s"])
        lf=(json.loads(r["hw_after_json"] or "{}").get("limit_frac") or {}).get("PL1")
        tot[prof]+=1; pl1[prof]+= bool(lf)
    print(f"== {e}: runs {sum(tot.values())}, PL1 share", {p: round(pl1[p]/tot[p],3) for p in tot})
    for prof in ("turbo","controlled"):
        ks=[k for k in g if k[2]==prof]
        W=[w90(g[k]) for k in ks]
        rho={r: st.mean(2*p*(1-p) for p in (sum(x>r*st.median(g[k]) for x in g[k])/len(g[k]) for k in ks)) for r in R}
        bylang=collections.defaultdict(list)
        for k,w in zip(ks,W): bylang[k[0].split("_")[1]].append(w)
        print(f"  {prof:10s} cells {len(ks)} W90 mean {100*st.mean(W):5.1f}%  ", "  ".join(f"rho@{r}={rho[r]:.3f}" for r in R),
              " by lang:", {l: round(100*st.mean(v),1) for l,v in bylang.items()})
    ks=[k for k in g if k[2]=="turbo"]
    d=[w90(g[k])-w90(g[(k[0],k[1],"controlled")]) for k in ks]
    random.seed(1); bs=sorted(st.mean(random.choices(d,k=len(d))) for _ in range(2000))
    print(f"  turbo-controlled W90: wider in {sum(x>0 for x in d)}/{len(d)}, mean +{100*st.mean(d):.1f} pts, 95% CI [{100*bs[50]:.1f},{100*bs[1949]:.1f}]")
    # turbo/controlled median ratio
    ratio=[st.median(g[k])/st.median(g[(k[0],k[1],"controlled")]) for k in ks]
    print(f"  median turbo/controlled cpu ratio: min {min(ratio):.2f} med {st.median(ratio):.2f} max {max(ratio):.2f}")
