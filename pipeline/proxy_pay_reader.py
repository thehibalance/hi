"""Reads the pay ratio disclosure (Reg S-K Item 402(u)) out of the text of a proxy statement.

read(passages) returns (status, ratio, median pay, CEO pay), or None when nothing is found:
  verified  the CEO's pay divided by the median employee's equals the ratio the company states (within its rounding, or
            1.7% where both amounts are labelled in dollars), and one pair is the clear winner
  close     a second median fits nearly as well (fifth value); not used until reviewed
  stated    a median and a ratio in words, but no CEO figure beside them to check with; not used
The median must have the word "median" beside it. Figures SEC does not require (US staff only, full-time only, a
cost-of-living adjustment) rank below the required one.

Measured 2026-12-22 on 950 proxy statements: 888 verified; 40 verified ones drawn at random were all read correctly.
"""
import html
import re

N=r"(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
RATIO = [re.compile(N+r"\s*(?:\(\d\)\s*)?(?:[:\u2236]|-?\s?to\s?-?|[-\u2013])\s*(?:1(?:\.0+)?\b(?!,?\d|\.\d)|one\b)",re.I),
 re.compile(r"(?<![\d,.$])1(?:\.0+)?\s*(?:[:\u2236]|-?\s?to\s?-?)\s*"+N,re.I),
 re.compile(N+r"\s*(?:times|x\b)",re.I),
 re.compile(r"\bratio\b[^.$\d]{0,220}?(?:\b(?:20[12]\d)\b[^.$\d]{0,60})?(?:\bis|\bwas|\bof|:|approximately|estimated at|compensation|\n)\s*"+N+r"(?!\s?%|,?\d)",re.I)]
AMT=re.compile(r"(\$\s?)?(\d{1,3}(?:,\d{3})+)(?:\.\d\d)?(?!,?\d|\s?%)|\$\s?(\d+(?:\.\d+)?)\s*(million|thousand)",re.I)
CEO=r"\bCEO|chief executive|\bPEO\b|principal executive|\b(?:Mr|Ms|Mrs|Dr)\.?\s"


def amounts(p):
    for m in AMT.finditer(p):
        if m.group(3): v=float(m.group(3))*(1e6 if m.group(4).lower()=="million" else 1e3); d=True
        else: v=float(m.group(2).replace(",","")); d=bool(m.group(1))
        yield m.start(),m.end(),v,d


def dist(rx,p,a,b,pre=450,post=90):
    """Characters to the nearest label before (or just after) the number; None if there is none."""
    d=[]
    w=re.sub(r"(?:other than|excluding|except(?: for)?)[^$.;]{0,60}",lambda k:" "*len(k.group(0)),p[max(0,a-pre):a],flags=re.I) if rx is CEO else p[max(0,a-pre):a]
    ms=[m.end() for m in re.finditer(rx,w,re.I)]
    if ms: d.append(len(w)-ms[-1])
    m=re.search(rx,p[b:b+post],re.I)
    if m: d.append(m.start()+60)
    return min(d) if d else None


# A company may add figures SEC does not require: US staff only, full-time only, a cost-of-living adjustment.
SUPP=r"supplement|cost[- ]of[- ]living|\bCOLA\b|\bU\.?S\.?(?!\s*(?:dollar|\$|GAAP))|United States employees|located in the United States|full[- ]time|salaried|if we exclude|\(excluding (?!our|the|Mr|Ms|Dr|CEO)|base salary|non-manufacturing|temporary and contract employees from|not annualized"
PLAIN=r"SEC-required|global|worldwide|without the cost|all (?:of )?(?:our|the company.s|company) (?:employees|associates)"


def read(passages):
    """(status, ratio, median, CEO). verified: clear winner. close: another median fits nearly as well. stated: no CEO figure."""
    C={}
    for p in passages:
        A=[(a,b,v,d) for a,b,v,d in amounts(p) if 1500<=v<=3e9]
        lab={}
        for a,b,v,d in A: lab[a]=(dist(CEO,p,a,b),dist(r"median",p,a,b))
        for ki,rx in enumerate(RATIO):
            for m in rx.finditer(p):
                r=float(m.group(1).replace(",",""))
                if not 0.05<=r<=30000 or (ki==3 and "," not in m.group(1) and 1990<=r<=2035): continue
                if ki!=3 and not re.search(r"ratio|median|times",p[max(0,m.start()-700):m.end()+300],re.I): continue
                if ki in (2,3) and r<1.5: continue
                dec=len(m.group(1).split(".")[1]) if "." in m.group(1) else 0
                tol0=max(0.0035,0.6*10**-dec/r); tol=max(tol0,0.017)
                near=[x for x in A if abs(x[0]-m.start())<2500]
                for x in near:
                    if x[2]>1.5e6: continue
                    for y in near:
                        if y[0]==x[0] or y[2]==x[2]: continue
                        q=y[2]/x[2]
                        if q<1.5 and not (lab[x[0]][1] is not None and lab[y[0]][0] is not None and lab[x[0]][1]<150 and lab[y[0]][0]<150): continue
                        if not (abs(q/r-1)<=tol or (ki==1 and r<1.5 and abs(1/q/r-1)<=max(.0035,.6*10**-dec/r))): continue
                        md=lab[x[0]][1]; c=lab[y[0]][0]
                        if md is None: continue
                        if q<1.5 and (c is None or md>=(lab[x[0]][0] or 9e9) or c>=(lab[y[0]][1] or 9e9)): continue
                        strong=c is not None and md<200 and c<200 and x[3] and y[3]
                        if abs(q/r-1)>tol0 and not strong: continue
                        s=0
                        s+= 5-min(md,450)/110
                        s+= 3-min(c,450)/200 if c is not None else -1
                        s+= x[3]*1+y[3]*1
                        s-= (abs(x[0]-m.start())+abs(y[0]-m.start()))/900
                        s+= {0:1.5,1:1,2:.5,3:0}[ki]
                        s+= 1 if re.search("ratio",p[max(0,m.start()-300):m.end()+100],re.I) else 0
                        s-= 3 if y[2]<2.5e5 and q>=1.5 else 0
                        s-= 1.5 if abs(q/r-1)>tol0 else 0
                        w=p[max(0,x[0]-190):x[0]]; w=w[max(w.rfind(". "),w.rfind("\n"),0):]
                        s-= 2.5 if re.search(SUPP,w,re.I) else 0
                        s+= 1.5 if re.search(PLAIN,w,re.I) else 0
                        if x[2] not in C or C[x[2]][0]<s: C[x[2]]=(s,q,x[2],y[2])
    if C:
        t=sorted(C.values(),reverse=True); 
        if t[0][0]>=1:
            st="verified" if len(t)<2 or t[0][0]-t[1][0]>=1.0 or abs(t[0][2]/t[1][2]-1)<.03 else "close"
            return (st,round(t[0][1],2),t[0][2],t[0][3])+((t[1][2],) if st=="close" else ())
    for p in passages:
        med=[]
        for m in re.finditer(r"median[^$.\n]{0,40}(?:employee|associate|compensated|team member|crew member|worker)[^$\n;]{0,200}?\$\s?(\d{1,3}(?:,\d{3})+)|\$\s?(\d{1,3}(?:,\d{3})+)[^$.\n]{0,90}median",p,re.I):
            med.append(float((m.group(1) or m.group(2)).replace(",","")))
        med=[v for v in med if 1500<=v<=6e5]
        r=[float(x.group(1).replace(",","")) for x in RATIO[0].finditer(p) if re.search("ratio",p[max(0,x.start()-500):x.end()+200],re.I)]
        r=[x for x in r if x>1.5]
        if med and r: return ("stated",r[0],med[0],None)
    return None


def to_text(raw):
    raw = re.sub(r"(?is)<(script|style|ix:header)\b.*?</\1>", " ", raw)
    raw = re.sub(r"(?i)</?(p|div|tr|br|h\d|li|table)\b[^>]*>", "\n", raw)
    s = html.unescape(re.sub(r"<[^>]+>", " ", raw)).replace("\u200b", "")
    s = re.sub(r"[ \t\r\f\v\u00a0\u2002-\u200a]+", " ", s)
    s = re.sub(r"\$\s*\n\s*(?=\d)", "$", s)
    return re.sub(r"\s*\n\s*", "\n", s)


def pay_passages(text, before=500, after=1300, limit=24000):
    """The parts of a proxy statement around "pay ratio" and "median employee"."""
    rx = (r"pay[\s-]+ratio|median[\s-]+(?:compensated\s+|paid\s+)?(?:employee|associate|team member|worker|colleague|"
          r"teammate|partner)|402\(u\)")
    spans = []
    for m in re.finditer(rx, text, re.I):
        a, b = max(0, m.start() - before), min(len(text), m.end() + after)
        if spans and a <= spans[-1][1]:
            spans[-1][1] = b
        else:
            spans.append([a, b])
    out, used = [], 0
    for a, b in spans:
        if used >= limit:
            break
        out.append(text[a:min(b, a + limit - used)])
        used += b - a
    return out
