"""Analyse an ordered prescription in seconds and percentage points of FTP."""

from dataclasses import dataclass
from math import fsum, isfinite, sqrt
from statistics import median, pstdev


@dataclass(frozen=True)
class Segment:
    """A linear segment with a half-open time span and a left-limit end value."""

    start_s: float
    end_s: float
    start_power: float
    end_power: float

    @property
    def duration_s(self):
        return self.end_s - self.start_s

    def clipped(self, start, end):
        """Clip the segment without smoothing a jump at either end."""
        lo, hi = max(self.start_s, start), min(self.end_s, end)
        if hi <= lo:
            return None
        slope = (self.end_power - self.start_power) / self.duration_s
        return Segment(lo, hi, self.start_power + slope * (lo - self.start_s),
                       self.start_power + slope * (hi - self.start_s))


def segments(points):
    """Require a finite, nonnegative prescription starting at zero.

    Consecutive equal timestamps encode ordered instantaneous transitions. The
    first point at a timestamp ends the incoming segment and the last starts
    the outgoing segment. Zero-duration intermediate values carry no load.
    """
    pts = [tuple(map(float, point)) for point in points]
    if (not pts or any(len(p) != 2 or any(not isfinite(v) or v < 0 for v in p) for p in pts)
            or pts[0][0] != 0):
        raise ValueError("Expected finite nonnegative time and power points starting at zero.")
    if any(b[0] < a[0] for a, b in zip(pts, pts[1:])) or pts[-1][0] == 0:
        raise ValueError("Expected ordered points and a positive duration.")
    return [Segment(a[0], b[0], a[1], b[1]) for a, b in zip(pts, pts[1:]) if a[0] < b[0]]


def band_time(segment, low, high):
    """Integrate duration in a lower-inclusive and upper-exclusive FTP band."""
    a, b = sorted((segment.start_power, segment.end_power))
    if a == b:
        return segment.duration_s if low <= a < high else 0.0
    return segment.duration_s * max(0.0, min(b, high) - max(a, low)) / (b - a)


def summary(parts, bands):
    """Integrate duration, first and second power moments, and named bands."""
    duration = fsum(p.duration_s for p in parts)
    if not duration:
        return {"duration_s": 0.0, "mean_pct_ftp": None, "min_pct_ftp": None,
                "max_pct_ftp": None, "sd_pct_ftp": None, "ftp_seconds": 0.0,
                "band_seconds": {name: 0.0 for name in bands}}
    work = fsum(p.duration_s * (p.start_power + p.end_power) / 2 for p in parts)
    mean = work / duration
    # Integrate central moments directly to avoid cancellation near a plateau.
    variance = fsum(p.duration_s * ((p.start_power-mean)**2 +
                                   (p.start_power-mean)*(p.end_power-mean) +
                                   (p.end_power-mean)**2) / 3 for p in parts) / duration
    return {"duration_s": duration, "mean_pct_ftp": mean,
            "min_pct_ftp": min(min(p.start_power, p.end_power) for p in parts),
            "max_pct_ftp": max(max(p.start_power, p.end_power) for p in parts),
            "sd_pct_ftp": sqrt(max(0, variance)), "ftp_seconds": work / 100,
            "band_seconds": {name: fsum(band_time(p, *bounds) for p in parts)
                             for name, bounds in bands.items()}}


def _clip(parts, start, end):
    return [piece for p in parts if (piece := p.clipped(start, end)) is not None]


def _mean(parts):
    return summary(parts, {})["mean_pct_ftp"]


def _crossings(parts, threshold):
    """Return exact runs at or above the threshold, including transitions on ramps."""
    runs = []
    for p in parts:
        x, y = p.start_power, p.end_power
        start, end = p.start_s, p.end_s
        if max(x, y) < threshold:
            continue
        if min(x, y) < threshold:
            cross = start + p.duration_s * (threshold-x)/(y-x)
            start, end = (cross, end) if y > x else (start, cross)
        if end <= start:
            continue
        if runs and abs(runs[-1][1] - start) < 1e-8:
            runs[-1] = (runs[-1][0], end)
        else:
            runs.append((start, end))
    return runs


def _quantile(parts, fraction):
    low, high = min(min(p.start_power,p.end_power) for p in parts), max(
        max(p.start_power,p.end_power) for p in parts)
    total = fsum(p.duration_s for p in parts)
    for _ in range(34):
        midpoint = (low+high)/2
        if fsum(band_time(p, 0, midpoint) for p in parts) < fraction*total:
            low = midpoint
        else:
            high = midpoint
    return (low+high)/2


def _marked_edges(parts, run, markers, cutoff):
    """Use a nearby marker only when the intervening power still looks like work."""
    start, end = run
    for side in (0, 1):
        edge = (start, end)[side]
        near = [m[side] for m in markers if abs(m[side]-edge) <= min(12, (end-start)/5)]
        if not near:
            continue
        mark = min(near, key=lambda t: abs(t-edge))
        gap = _clip(parts, min(edge,mark), max(edge,mark))
        if gap and _mean(gap) >= .90*cutoff:
            start, end = (mark, end) if side == 0 else (start, mark)
    return start, end


def _shape(parts, domain, boundary, micro):
    """Annotate independent shape attributes from ramps, steps and sustained levels."""
    metrics = summary(parts, {"inside": domain} if domain else {})
    span = metrics["max_pct_ftp"] - metrics["min_pct_ftp"]
    duration = metrics["duration_s"]
    ramps = [p for p in parts if p.start_power != p.end_power]
    plateaus = [p.duration_s for p in parts if p.start_power == p.end_power]
    # Accumulate small same-direction changes before checking prominence.
    turns = []
    values = [(parts[0].start_s, parts[0].start_power)]
    for p in parts:
        if values[-1][1] != p.start_power:
            values.append((p.start_s, p.start_power))
        values.append((p.end_s, p.end_power))
    anchor = extreme = values[0]
    direction = 0
    for point in values[1:]:
        if direction == 0:
            delta = point[1] - anchor[1]
            if abs(delta) >= 1:
                direction = 1 if delta > 0 else -1
                extreme = point
        elif (point[1]-extreme[1])*direction >= 0:
            extreme = point
        elif (extreme[1]-point[1])*direction >= 1:
            turns.append(extreme[0])
            direction *= -1
            extreme = point
    jumps = any(abs(a.end_power-b.start_power) >= 1 for a,b in zip(parts,parts[1:]))
    attributes = []
    if span < 1:
        attributes.append("constant")
    else:
        if jumps:
            attributes.append("stepped")
        if ramps and sum(plateaus) >= .10*duration:
            attributes.append("ramp_and_plateau")
        if not turns:
            attributes.append("progressive" if values[-1][1]>values[0][1] else "regressive")
        elif len(turns) == 1 and max(p for _,p in values) > max(values[0][1],values[-1][1])+1:
            attributes.append("pyramidal")
        elif len(turns) >= 2 and duration >= 60:
            attributes.append("undulating_sustained")
        # Require two excursions on each side with at least one percentage
        # point of clearance. Touches and flat stretches at the boundary do not count.
        states = []
        for _, p in values:
            side = 1 if p >= boundary+1 else -1 if p <= boundary-1 else 0
            if side and (not states or states[-1] != side):
                states.append(side)
        if len(states) >= 4:
            attributes.append("over_under")
        start,end=parts[0].start_s,parts[-1].end_s
        edge=duration*.15
        middle=_mean(_clip(parts,start+edge,end-edge))
        if _mean(_clip(parts,start,start+edge)) >= middle+6:
            attributes.append("hard_start")
        if _mean(_clip(parts,end-edge,end)) >= middle+6:
            attributes.append("finishing_burst")
    if micro:
        attributes.append("micro_interval")
    periods = [c-a for a,c in zip(turns,turns[2:]) if c>a]
    return {"attributes": attributes, "amplitude_pct_ftp": span, "direction_changes": len(turns),
            "ramp_seconds": fsum(p.duration_s for p in ramps),
            "ramp_slopes_pct_ftp_per_s": [(p.end_power-p.start_power)/p.duration_s for p in ramps],
            "plateau_seconds": fsum(plateaus),
            "oscillation_hz": 1/median(periods) if periods else None,
            "oscillation_period_cv": pstdev(periods)/(fsum(periods)/len(periods)) if len(periods)>1 else None,
            "outside_domain_s": duration-metrics["band_seconds"]["inside"] if domain else None,
            "inside_domain_s": metrics["band_seconds"].get("inside")}


def _deltas(values):
    return [after - before for before, after in zip(values, values[1:])]


def _work_features(efforts, recoveries, duration):
    """Compute repeat and recovery features for an effort, group or workout."""
    durations = [item["metrics"]["duration_s"] for item in efforts]
    means = [item["metrics"]["mean_pct_ftp"] for item in efforts]
    total = fsum(durations)
    recovery_s = fsum(item["metrics"]["duration_s"] for item in recoveries)
    return {
        "effort_count": len(efforts), "work_s": total, "recovery_s": recovery_s,
        "work_density": total / duration if duration else None,
        "work_to_recovery": total / recovery_s if recovery_s else None,
        "intensity_weighted_work_ftp_seconds": fsum(item["metrics"]["ftp_seconds"] for item in efforts),
        "effort_durations_s": durations, "effort_intensities_pct_ftp": means,
        "repetition_duration_deltas_s": _deltas(durations),
        "repetition_intensity_deltas_pct_ftp": _deltas(means),
    }


def analyse(points, *, bands=None, markers=(), intended_domain=None, over_under_boundary=100):
    """Return JSON-ready prescription features and a reviewable candidate hierarchy.

    Markers are optional (start_s, end_s) hints. Intensity domains and bands
    are supplied in percentage points. Confidence labels describe evidence,
    not probabilities or a validated detector accuracy.
    """
    bands = {} if bands is None else bands
    if any(not 0 <= lo < hi for lo,hi in [*bands.values(), *([intended_domain] if intended_domain else [])]):
        raise ValueError("Bands must have ordered nonnegative bounds.")
    pp=segments(points)
    end=pp[-1].end_s
    markers=[(a,b) for a,b in markers if 0<=a<b<=end]
    low,high=_quantile(pp,.2),_quantile(pp,.85)
    cutoff=low+.52*(high-low)
    raw=_crossings(pp,cutoff) if high-low>=7 else []
    work=[]
    for a,b in raw:
        if work:
            # Brief troughs or near-work oscillations belong inside the effort.
            gap=_clip(pp,work[-1][1],a)
            gap_power=_mean(gap)
            if a-work[-1][1]<=5 or (gap_power is not None and gap_power>=.92*cutoff):
                work[-1]=(work[-1][0],b)
                continue
        work.append((a,b))
    work=[r for r in work if r[1]-r[0]>=7]
    hinted=[_marked_edges(pp,r,markers,cutoff) for r in work]
    if all(a[1]<=b[0] for a,b in zip(hinted,hinted[1:])):
        work=hinted
    # The early short effort is preparatory only with a later comparable sustained pair.
    prep=[]
    if len(work)>=3:
        (a,b),(c,d),(e,f)=work[:3]
        durations=(d-c,f-e)
        if (a<.30*end and b-a<=.45*min(durations) and
                max(durations)<=1.5*min(durations) and c-b>=10 and
                abs(_mean(_clip(pp,c,d))-_mean(_clip(pp,e,f)))<=8):
            prep.append(work.pop(0))
    phases=[]
    alternatives=[]

    def feature(a,b,role,**extra):
        return dict(start_s=a,end_s=b,role=role,metrics=summary(_clip(pp,a,b),bands),**extra)

    def effort(a,b,role,micro=False):
        ps=_clip(pp,a,b)
        item=feature(a,b,role,shape=_shape(ps,intended_domain,over_under_boundary,micro),
                     segments=[vars(p) for p in ps])
        item["work_features"]=_work_features([item], [], b-a)
        return item

    if not work or (len(work)==1 and work[0][1]-work[0][0]<.23*end):
        peak=max(max(p.start_power,p.end_power) for p in pp)
        ambiguous=peak-low>=7
        phases.append(feature(0,end,"ambiguous" if ambiguous else "continuous",sets=[],efforts=[]))
        alternatives.append("Continuous, gradual or weakly separated efforts")
        confidence="low" if ambiguous else "moderate"
        work=[]
    else:
        first,last=work[0][0],work[-1][1]
        if first>0:
            phases.append(feature(0,first,"warm_up",sets=[],efforts=[effort(a,b,"priming") for a,b in prep]))
        gaps=[b[0]-a[1] for a,b in zip(work,work[1:])]
        typical=median(sorted(gaps)[:max(1,(len(gaps)+1)//2)]) if gaps else 0
        splits=[i+1 for i,g in enumerate(gaps) if g>=max(90,1.65*typical) and typical>0]
        groups=[]
        for a,b in zip([0,*splits],[*splits,len(work)]):
            groups.append(work[a:b])
        main_reference=max(groups,key=lambda group:sum(b-a for a,b in group))
        primary=_mean(_clip(pp,*main_reference[0]))
        for i,group in enumerate(groups):
            a,b=group[0][0],group[-1][1]
            different=abs(_mean(_clip(pp,*group[0]))-primary)>=12
            micro=len(group)>=3 and median(b-a for a,b in group)<=40 and typical<=40
            work_list=[effort(x,y,"secondary" if different else "main",micro) for x,y in group]
            rec=[feature(s[1],t[0],"within_set_recovery") for s,t in zip(group,group[1:])]
            # A sustained singleton has no repetition set unless it is one of
            # several clearly separated groups.
            workload=_work_features(work_list,rec,b-a)
            fields=dict(efforts=work_list,recoveries=rec,work_features=workload)
            if len(group)>1 or len(groups)>1:
                fields=dict(sets=[feature(a,b,"set",**fields)],efforts=[],work_features=workload)
            else:
                fields=dict(sets=[],**fields)
            phases.append(feature(a,b,"secondary_block" if different else "main_block",**fields))
            if i+1<len(groups):
                phases.append(feature(b,groups[i+1][0][0],"between_set_recovery",sets=[],efforts=[]))
        if last<end:
            phases.append(feature(last,end,"cooldown",sets=[],efforts=[]))
        confidence="moderate" if len(work)>=2 and high-low>=15 else "low"
        alternatives.append("A short first effort may be priming" if not prep else
                            "Early short effort treated as priming from repeated later work")
        if len(work)==1:
            alternatives.append("A sustained block can also be treated as continuous work")
    sets=[s for p in phases for s in p["sets"]]
    items=[e for s in sets for e in s["efforts"]]+[e for p in phases for e in p["efforts"]]
    items.sort(key=lambda item:item["start_s"])
    main=[e for e in items if e["role"]=="main"]
    main_s=fsum(e["metrics"]["duration_s"] for e in main)
    recovery=[r for s in sets for r in s["recoveries"]]+[p for p in phases if p["role"]=="between_set_recovery"]
    recovery_s=fsum(r["metrics"]["duration_s"] for r in recovery)
    durations=[e["metrics"]["duration_s"] for e in main]
    intensities=[e["metrics"]["mean_pct_ftp"] for e in main]
    set_means=[s["metrics"]["mean_pct_ftp"] for s in sets]
    for phase in phases:
        if "work_features" not in phase:
            recoveries=[phase] if phase["role"]=="between_set_recovery" else []
            phase["work_features"]=_work_features(phase["efforts"],recoveries,phase["metrics"]["duration_s"])
    return {"metrics":summary(pp,bands),"phases":phases,"confidence":confidence,
            "alternatives":alternatives,"main_effort_count":len(main),"set_count":len(sets),
            "main_work_s":main_s,"recovery_s":recovery_s,"work_density":main_s/end,
            "work_to_recovery":main_s/recovery_s if recovery_s else None,
            "main_effort_durations_s":durations,"main_effort_intensities_pct_ftp":intensities,
            "main_effort_start_fractions":[e["start_s"]/end for e in main],
            "repetition_duration_deltas_s":_deltas(durations),
            "repetition_intensity_deltas_pct_ftp":_deltas(intensities),
            "set_intensity_deltas_pct_ftp":_deltas(set_means),
            "work_features":_work_features(main,recovery,end)}
