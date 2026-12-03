"""Six ways to grade a coin, behind one interface: fit(train) -> self, score(day) -> frame.

Panel shape (R12a): one frame keyed slug, date with the PART_NAMES rank columns,
`excluded`, raw `momentum` and `risk_adjusted_return` (-100..100), and the label
columns. `score` never reads labels.

score returns slug, date, grade (0..100), confidence and contributions (a dict per row).
Every method grades the same coin set (R13): excluded coins and coins failing the
core-parts rule (grade.CORE_RULE) get a NaN grade and empty contributions. For M4/M5
the per-day percentile is taken only among the rows that pass. M0 applies the same
filter when the panel has the `excluded` / part-rank columns (a bare frame with only
the two raw columns is graded on the formula alone).

Leakage guard (R12e): a fitted method refuses a training frame in which any row has
date + 180 days >= train.attrs["cutoff"], because its label window would reach the cutoff.

M3 to M5 fit on one row per coin per 7 days (R12d), on rows with a known target.
Target for M3/M4: crash OR death_180, where both are known (R12b).
Missing parts are imputed inside the model with that day's median rank (50 if the
whole day is missing) plus a 0/1 flag per part. The reported confidence still comes
from what was missing, with equal weights.
"""
from typing import Protocol

import numpy as np
import pandas as pd
from lifelines import CoxPHFitter
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression

from prism.grade import PART_NAMES, core_met, grade

LABEL_DAYS = 180
SAMPLE_EVERY_DAYS = 7
_EPOCH = pd.Timestamp("1970-01-01")
_FLAGS = [f"{p} missing" for p in PART_NAMES]
_EQUAL = {p: 1.0 for p in PART_NAMES}


class Method(Protocol):
    name: str

    def fit(self, train: pd.DataFrame) -> "Method": ...

    def score(self, day: pd.DataFrame) -> pd.DataFrame: ...


# ---- shared helpers ----

def _check_cutoff(train: pd.DataFrame) -> None:
    cutoff = train.attrs.get("cutoff")
    if cutoff is None:
        raise ValueError("train.attrs['cutoff'] is required")
    if (train["date"] + pd.Timedelta(days=LABEL_DAYS) >= pd.Timestamp(cutoff)).any():
        raise ValueError("rows after cutoff")


def _sample_weekly(df: pd.DataFrame) -> pd.DataFrame:
    return df[((df["date"] - _EPOCH).dt.days % SAMPLE_EVERY_DAYS) == 0]


def _day_pct(values: pd.Series, date: pd.Series) -> pd.Series:
    """Per-day percentile 0..100 (average ties); a lone value gets 50."""
    g = values.groupby(date)
    rank, n = g.rank(method="average"), g.transform("count")
    return ((rank - 1) / (n - 1).where(n > 1) * 100).where(n != 1, 50.0).where(values.notna())


def _confidence(df: pd.DataFrame) -> pd.Series:
    """Share of equal-weight parts present, as grade() reports it; NaN when pegged."""
    conf = df[PART_NAMES].notna().mean(axis=1)
    return conf.where(~df["excluded"].astype(bool))


def _design(df: pd.DataFrame) -> pd.DataFrame:
    """Part ranks with each day's median filling the gaps, plus a 0/1 missing flag per part."""
    ranks = df[PART_NAMES]
    median = ranks.groupby(df["date"]).transform("median").fillna(50.0)
    X = ranks.fillna(median).astype(float)
    flags = ranks.isna().astype(float)
    flags.columns = _FLAGS
    return pd.concat([X, flags], axis=1)


def _target(df: pd.DataFrame) -> pd.DataFrame:
    """Sampled, non-excluded rows with both crash and death_180 known."""
    s = _sample_weekly(df)
    s = s[~s["excluded"].astype(bool) & s["crash"].notna() & s["death_180"].notna()]
    return s.reset_index(drop=True)


def _survival_target(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    """(duration, event) on rows where death_180 is known."""
    known = df[df["death_180"].notna()]
    event = known["death_180"].astype(bool)
    duration = known["last_row_days_180"].where(event, float(LABEL_DAYS)).astype(float)
    return duration.clip(lower=1.0), event.astype(int)


def _gradable(df: pd.DataFrame) -> pd.Series:
    """Not excluded and the core rule met. Missing `excluded` / rank columns count as passing."""
    ok = pd.Series(True, index=df.index)
    if "excluded" in df:
        ok &= ~df["excluded"].astype(bool)
    if set(PART_NAMES) <= set(df.columns):
        ok &= core_met(df[PART_NAMES].notna())
    return ok


def _out(df: pd.DataFrame, grades, contributions, confidence) -> pd.DataFrame:
    out = df[["slug", "date"]].reset_index(drop=True)
    out["grade"] = np.asarray(grades, dtype=float)
    out["confidence"] = np.asarray(confidence, dtype=float)
    out["contributions"] = list(contributions)
    return out


def _weighted_rank_contributions(day: pd.DataFrame, weights: dict) -> list[dict]:
    """Each part's weighted share of the (pre re-rank) weighted mean of ranks."""
    w = pd.Series({p: float(weights[p]) for p in PART_NAMES if p in weights})
    r = day[list(w.index)]
    present_w = r.notna().mul(w, axis=1).sum(axis=1).where(lambda s: s > 0)
    share = r.mul(w, axis=1).div(present_w, axis=0)
    return [{p: float(v) for p, v in row.items() if pd.notna(v)} for _, row in share.iterrows()]


def _graded_through_grade(day: pd.DataFrame, weights: dict) -> pd.DataFrame:
    day = day.reset_index(drop=True)
    g = grade(day, weights)
    contribs = [c if pd.notna(v) else {} for c, v in zip(_weighted_rank_contributions(day, weights), g["grade"])]
    return _out(day, g["grade"], contribs, g["confidence"])


# ---- M0, M1, M2: not fitted ----

class M0Baseline:
    """Today's formula from the raw DMV scores: 50 + (valuation + momentum) / 4. No re-rank."""
    name = "M0"
    needs_training = False

    def fit(self, train: pd.DataFrame) -> "M0Baseline":
        return self

    def score(self, day: pd.DataFrame) -> pd.DataFrame:
        day = day.reset_index(drop=True)
        val, mom = day["risk_adjusted_return"], day["momentum"]
        ok = _gradable(day)
        g = (50 + (val + mom) / 4).where(ok)
        contribs = [{"valuation": float(v) / 4, "momentum": float(m) / 4} if pd.notna(g_) else {}
                    for v, m, g_ in zip(val, mom, g)]
        conf = ((val.notna().astype(float) + mom.notna().astype(float)) / 2).where(ok)
        return _out(day, g, contribs, conf)


class M1Equal:
    name = "M1"
    needs_training = False

    def fit(self, train: pd.DataFrame) -> "M1Equal":
        return self

    def score(self, day: pd.DataFrame) -> pd.DataFrame:
        return _graded_through_grade(day, _EQUAL)


class M2Fixed:
    name = "M2"
    needs_training = False

    def __init__(self, weights: dict[str, float]):
        self.weights = dict(weights)

    def fit(self, train: pd.DataFrame) -> "M2Fixed":
        return self

    def score(self, day: pd.DataFrame) -> pd.DataFrame:
        return _graded_through_grade(day, self.weights)


# ---- M3 to M5: fitted ----

class M3Logistic:
    """L2 logistic regression on part ranks; weight = -coefficient, clipped at 0, normalised."""
    name = "M3"

    def __init__(self, C: float = 1.0):
        self.C = C
        self.weights = None
        self.fallback_equal = False

    def fit(self, train: pd.DataFrame) -> "M3Logistic":
        _check_cutoff(train)
        t = _target(train)
        y = (t["crash"].astype(bool) | t["death_180"].astype(bool)).astype(int)
        X = _design(t)
        model = LogisticRegression(C=self.C, max_iter=2000).fit(X, y)
        coef = pd.Series(model.coef_[0], index=X.columns)[PART_NAMES]
        w = (-coef).clip(lower=0)
        self.fallback_equal = bool(w.sum() <= 0)
        w = pd.Series(1.0, index=PART_NAMES) if self.fallback_equal else w
        self.weights = (w / w.sum()).to_dict()
        return self

    def score(self, day: pd.DataFrame) -> pd.DataFrame:
        out = _graded_through_grade(day, self.weights)
        out["confidence"] = _confidence(day).to_numpy()
        return out


class M4Boosted:
    """Gradient-boosted classifier (sklearn HistGradientBoosting). Grade = 100 - day percentile of risk.

    Contribution of a part = risk with that part at the day's median rank minus the actual risk
    (positive = the part lowers risk for this coin). Units are probability, not grade points.
    """
    name = "M4"

    def __init__(self, seed: int = 0):
        self.seed = seed
        self.model = None

    def fit(self, train: pd.DataFrame) -> "M4Boosted":
        _check_cutoff(train)
        t = _target(train)
        y = (t["crash"].astype(bool) | t["death_180"].astype(bool)).astype(int)
        self.model = HistGradientBoostingClassifier(
            max_iter=100, learning_rate=0.1, max_depth=3, early_stopping=False, random_state=self.seed,
        ).fit(_design(t), y)
        return self

    def _risk(self, X: pd.DataFrame) -> np.ndarray:
        return self.model.predict_proba(X)[:, 1]

    def score(self, day: pd.DataFrame) -> pd.DataFrame:
        day = day.reset_index(drop=True)
        X = _design(day)
        risk = self._risk(X)
        median = day[PART_NAMES].groupby(day["date"]).transform("median").fillna(50.0)
        shift = {}
        for p in PART_NAMES:
            Xa = X.copy()
            Xa[p] = median[p]
            shift[p] = self._risk(Xa) - risk
        ok = _gradable(day)
        contribs = [{p: float(shift[p][i]) for p in PART_NAMES} if ok.iloc[i] else {} for i in range(len(day))]
        risk_s = pd.Series(risk, index=day.index).where(ok)
        g = 100 - _day_pct(risk_s, day["date"])
        return _out(day, g, contribs, _confidence(day))


class M5Survival:
    """Cox proportional hazards on time to death_180. Grade = 100 - day percentile of partial hazard.

    Contribution of a part = coefficient x rank, plus coefficient x missing-flag for that part.
    """
    name = "M5"

    def __init__(self, penalizer: float = 0.1):
        self.penalizer = penalizer
        self.cph = None
        self.columns = None

    def fit(self, train: pd.DataFrame) -> "M5Survival":
        _check_cutoff(train)
        s = _sample_weekly(train)
        s = s[~s["excluded"].astype(bool) & s["death_180"].notna()].reset_index(drop=True)
        duration, event = _survival_target(s)
        X = _design(s)
        X = X.loc[:, X.std() > 0]  # a constant column (e.g. a never-missing part's flag) cannot be fitted
        self.columns = list(X.columns)
        data = X.assign(duration=duration, event=event)
        self.cph = CoxPHFitter(penalizer=self.penalizer).fit(data, duration_col="duration", event_col="event")
        return self

    def score(self, day: pd.DataFrame) -> pd.DataFrame:
        day = day.reset_index(drop=True)
        X = _design(day)[self.columns]
        hazard = self.cph.predict_partial_hazard(X).reset_index(drop=True)
        ok = _gradable(day)
        g = 100 - _day_pct(hazard.where(ok), day["date"])
        coef = self.cph.params_
        terms = X.mul(coef, axis=1)
        contribs = []
        for i, (_, row) in enumerate(terms.iterrows()):
            contribs.append({p: float(row.get(p, 0.0) + row.get(f"{p} missing", 0.0)) for p in PART_NAMES}
                            if ok.iloc[i] else {})
        return _out(day, g, contribs, _confidence(day))
