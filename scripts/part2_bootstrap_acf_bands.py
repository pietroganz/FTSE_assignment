"""Replay archived bootstrap fits to replace four selected-model ACF shadings.

No new draw IDs, conditional-model optimization, holdout access or p-value changes.
Only pure draw/simulation/diagnostic functions are loaded from the archived source.
The original comparison layouts, observed bars, axis scales and Q-Q files survive.
"""

import argparse
import ast
import gzip
import hashlib
import importlib.metadata
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from unittest.mock import patch

for _key in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
    os.environ[_key] = "1"
os.environ.setdefault("MPLCONFIGDIR", str(Path(tempfile.gettempdir()) / "ftse-part2-matplotlib"))
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import statsmodels.api as sm
from arch.univariate.base import ARCHModel
from scipy import stats
from statsmodels.stats.diagnostic import acorr_ljungbox
from statsmodels.tsa.stattools import acf

try:
    from .compare_part2_models import ROOT, sha256, write_json
    from .finalize_part2_models import ALL_COLORS
    from .fit_part2_garch import ACF_LAGS
    from .part2_volatility_models import NORMAL_ABS_MEAN, recursive_path
    from .part2_weekly_ar_gjr import ar_path
except ImportError:
    from compare_part2_models import ROOT, sha256, write_json
    from finalize_part2_models import ALL_COLORS
    from fit_part2_garch import ACF_LAGS
    from part2_volatility_models import NORMAL_ABS_MEAN, recursive_path
    from part2_weekly_ar_gjr import ar_path


SOURCE_REF = "1845006711ff04a3118e58a0ada70e50fe879e74"
ARCHIVE = "results/part2/bootstrap_diagnostics"
OUTPUT = ROOT / "results" / "part2" / "bootstrap_acf_bands"
SELECTED = {"daily": "GJR-t", "weekly": "AR1-GJR-t"}
SERIES = ("z_t", "z_t_squared", "abs_z_t")
FIGURE_FILES = {f: ROOT/"figures"/"part2"/
                ("final_comparison/daily" if f == "daily" else "weekly_ar_comparison")/
                "residual_acf_comparison" for f in SELECTED}
QQ_FILES = [ROOT/"figures"/"part2"/p/"distribution_qq_comparison.pdf"
            for p in ("final_comparison/daily", "weekly_ar_comparison")]
LABEL = "95% pointwise parametric bootstrap reference bands with model re-estimation"


def git_blob(reference, path, digests):
    if path.startswith("data/"):
        raise RuntimeError("Original-data access prohibited")
    data = subprocess.check_output(["git", "show", f"{reference}:{path}"], cwd=ROOT)
    digests[path] = hashlib.sha256(data).hexdigest()
    return data


def archived_functions(source):
    """Compile just three audited pure functions, never module imports or refit()."""
    names = {"simulate_returns", "replication_draws", "diagnostics"}
    definitions = [node for node in ast.parse(source).body
                   if isinstance(node, ast.FunctionDef) and node.name in names]
    if {node.name for node in definitions} != names:
        raise RuntimeError("Archived pure-function definitions changed")
    namespace = {"np": np, "sm": sm, "stats": stats, "acorr_ljungbox": acorr_ljungbox,
                 "NORMAL_ABS_MEAN": NORMAL_ABS_MEAN}
    exec(compile(ast.Module(body=definitions, type_ignores=[]), "<archived-pure-bootstrap-functions>", "exec"), namespace)
    return {name: namespace[name] for name in names}


def reconstructed_residuals(case, record, returns):
    p = record["parameters_decimal"]
    if case["model"] == "AR1-GJR-t":
        _, epsilon, variance = ar_path(returns, p, case["backcast"])
    else:
        epsilon, variance = recursive_path("GJR", returns, p, case["backcast"])
    if not (np.isfinite(variance).all() and (variance > 0).all()):
        raise RuntimeError("Invalid reconstructed fitted variance")
    return epsilon, epsilon/np.sqrt(variance)


def replay_case(case, records, seed, functions):
    """Verify ALL assigned hashes, including failed fits, and all valid statistics."""
    if [r["replication"] for r in records] != list(range(1, 1000)):
        raise RuntimeError("Expected the original 999 sequential IDs, without replacement")
    horizon = ACF_LAGS[case["frequency"]]
    ids, z_acfs, z2_acfs, checks = [], [], [], []
    for record in records:
        index = record["replication"]
        entropy = [seed, case["id"], index]
        if record["seed_entropy"] != entropy:
            raise RuntimeError("Seed identity changed")
        z = functions["replication_draws"](seed, case["id"], index, case["nobs"], case["parameters"]["nu"])
        returns, _, _ = functions["simulate_returns"](case["model"], case["parameters"], case["backcast"], z)
        digest = hashlib.sha256(returns.astype("<f8").tobytes()).hexdigest()
        if digest != record["simulated_return_sha256"]:
            raise RuntimeError(f"Return hash mismatch in {case['model']} replication {index}")
        row = {"replication": index, "archived_status": record["status"],
               "return_sha256": digest, "return_hash_verified": True,
               "used_for_quantiles": False, "diagnostic_max_abs_error": np.nan}
        if record["status"] != "ok":
            if record["statistics"] is not None:
                raise RuntimeError("Unexpected diagnostic for a failed fit")
            row["exclusion_reason"] = record.get("error", record["status"])
            checks.append(row)
            continue
        epsilon, residuals = reconstructed_residuals(case, record, returns)
        diagnostics = functions["diagnostics"](epsilon, residuals, case["lags"])
        computed = {d["key"]: d["statistic"] for d in diagnostics}
        if computed.keys() != record["statistics"].keys():
            raise RuntimeError("Diagnostic definitions changed")
        errors = [abs(computed[k]-record["statistics"][k]) for k in computed]
        if max(errors) > 1e-8:
            raise RuntimeError(f"Diagnostic mismatch in replication {index}: {max(errors)}")
        ids.append(index)
        z_acfs.append(acf(residuals, nlags=horizon, fft=True)[1:])
        z2_acfs.append(acf(residuals**2, nlags=horizon, fft=True)[1:])
        row.update(used_for_quantiles=True, diagnostic_max_abs_error=max(errors), exclusion_reason="")
        checks.append(row)
    expected = 998 if case["frequency"] == "daily" else 999
    if len(ids) != expected or (case["frequency"] == "daily" and 510 in ids):
        raise RuntimeError("Valid/failed replication set changed")
    samples = {"replication_id": np.array(ids), "z_t": np.asarray(z_acfs), "z_t_squared": np.asarray(z2_acfs)}
    return samples, pd.DataFrame(checks)


def quantile_table(case, samples, observed):
    rows = []
    for series in ("z_t", "z_t_squared"):
        low, high = np.quantile(samples[series], [.025, .975], axis=0, method="linear")
        saved = observed[(observed.model == case["model"]) & (observed.series == series) & (observed.lag > 0)]
        if saved.lag.tolist() != list(range(1, ACF_LAGS[case["frequency"]]+1)):
            raise RuntimeError("Observed ACF horizons/order changed")
        for i, row in enumerate(saved.itertuples()):
            rows.append({"frequency": case["frequency"], "model": case["model"], "series": series,
                "lag": int(row.lag), "observed_acf": float(row.acf),
                "bootstrap_q025": float(low[i]), "bootstrap_q975": float(high[i]),
                "n_assigned": 999, "n_valid": len(samples["replication_id"]),
                "n_failed": 999-len(samples["replication_id"]), "quantile_method": "linear"})
    return pd.DataFrame(rows)


def make_figure(frequency, observed, bands, nobs, replace=True):
    """Recreate original geometry first, then replace only four selected shadings."""
    daily = frequency == "daily"
    plt.rcParams.update({"font.size": 8 if daily else 9, "axes.spines.top": False,
                         "axes.spines.right": False, "savefig.dpi": 180, "pdf.fonttype": 42})
    names = list(dict.fromkeys(observed.model))
    expected = ["GARCH", "IGARCH", "GJR", "EGARCH", "GJR-t", "EGARCH-t"] if daily else ["GJR-t", "AR1-GJR-t"]
    if names != expected:
        raise RuntimeError("Comparison panel order changed")
    colors = ALL_COLORS if daily else {"GJR-t": "#ba401c", "AR1-GJR-t": "#245d92"}
    fig, axes = plt.subplots(3, len(names), figsize=(2.25*len(names), 7.5) if daily else (9, 8), sharex=True)
    original_band = 1.96/np.sqrt(nobs)
    selected_spans = []
    for row, (series, label) in enumerate(zip(SERIES, (r"$z_t$", r"$z_t^2$", r"$|z_t|$"))):
        limit = max(1.6*original_band, 1.2*max(
            abs(observed.loc[(observed.model == name) & (observed.series == series) & (observed.lag > 0), "acf"]).max()
            for name in names))
        for col, name in enumerate(names):
            ax = axes[row, col]
            values = observed[(observed.model == name) & (observed.series == series) & (observed.lag > 0)]
            if daily:
                ax.vlines(values.lag, 0, values.acf, color=colors[name], linewidth=.85)
                ax.axhline(0, color=".4", linewidth=.5)
            else:
                ax.vlines(values.lag, 0, values.acf, color=colors[name])
                ax.axhline(0, color=".5", linewidth=.5)
            span = ax.axhspan(-original_band, original_band, color=".5", alpha=.13)
            ax.set(ylim=(-limit, limit), title=f"{name}: {label}", xlabel="Lag" if row == 2 else "")
            if name == SELECTED[frequency] and row < 2:
                selected_spans.append((ax, span, series))
    original_title = f"Safran {frequency}: standardized residual ACFs\nShading: pointwise iid reference, ignoring fitted-filter uncertainty"
    fig.suptitle(original_title)
    fig.tight_layout()
    geometry = [{"model": names[c], "series": SERIES[r], "bounds": ax.get_position().bounds,
                 "xlim": ax.get_xlim(), "ylim": ax.get_ylim()}
                for (r, c), ax in np.ndenumerate(axes)]
    if replace:
        for ax, span, series in selected_spans:
            xlim, ylim = ax.get_xlim(), ax.get_ylim()
            table = bands[bands.series == series]
            span.remove()
            ax.fill_between(table.lag, table.bootstrap_q025, table.bootstrap_q975, color=".5", alpha=.13)
            ax.set_xlim(xlim)
            ax.set_ylim(ylim)
        # Do not recompute tight_layout: retain every original panel position.
        fig._suptitle.set_text(f"Safran {frequency}: standardized residual ACFs\n"
                              f"{SELECTED[frequency]} z/z2: parametric bootstrap; other panels: iid references")
    for g, ax in zip(geometry, axes.flat):
        np.testing.assert_array_equal(g["bounds"], ax.get_position().bounds)
        np.testing.assert_array_equal(g["xlim"], ax.get_xlim())
        np.testing.assert_array_equal(g["ylim"], ax.get_ylim())
    return fig, geometry


def pdf_box(data):
    match = re.search(rb"/MediaBox\s*\[([^]]+)\]", data)
    if not match:
        raise RuntimeError("Missing Matplotlib PDF media box")
    return np.array([float(v) for v in match.group(1).split()])


def install_guard():
    state = {"active": True}
    figure_outputs = {p.with_suffix(s).resolve() for p in FIGURE_FILES.values() for s in (".pdf", ".png")}
    def audit(event, args):
        if event != "open" or not state["active"] or not isinstance(args[0], (str, bytes, os.PathLike)):
            return
        p = Path(os.fsdecode(args[0])).resolve()
        if p == ROOT/"data" or ROOT/"data" in p.parents:
            raise RuntimeError("Original-data/holdout access prohibited")
        mode, flags = args[1:3]
        writing = ((isinstance(mode, str) and any(c in mode for c in "wax+")) or
                   (isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)))
        if writing and ROOT/"results" in p.parents and OUTPUT not in p.parents:
            raise RuntimeError("Previous numerical-result modification prohibited")
        if writing and ROOT/"figures" in p.parents and p not in figure_outputs:
            raise RuntimeError("Unrequested figure/Q-Q modification prohibited")
    sys.addaudithook(audit)
    return state


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-ref", default=SOURCE_REF)
    args = parser.parse_args()
    source = subprocess.check_output(["git", "rev-parse", "--verify", args.source_ref+"^{commit}"], cwd=ROOT).decode().strip()
    state = install_guard()
    digests, local_inputs = {}, {}
    try:
        settings = json.loads(git_blob(source, f"{ARCHIVE}/run_settings.json", digests))
        revision = json.loads(git_blob(source, f"{ARCHIVE}/postprocessing_revision.json", digests))
        archived = gzip.decompress(git_blob(source, f"{ARCHIVE}/execution_source.py.gz", digests))
        if hashlib.sha256(archived).hexdigest() != revision["execution_source_sha256"]:
            raise RuntimeError("Execution source snapshot changed")
        for path, digest in settings["code_sha256"].items():
            if path != "scripts/part2_bootstrap_diagnostics.py":
                if sha256(ROOT/path) != digest:
                    raise RuntimeError(f"Original reconstruction helper changed: {path}")
                local_inputs[path] = digest
        functions = archived_functions(archived)
        qq_before = {str(p.relative_to(ROOT)): sha256(p) for p in QQ_FILES}
        local_inputs.update(qq_before)
        outputs, figures = {}, {}
        with patch.object(ARCHModel, "fit", side_effect=RuntimeError("Conditional-model optimization forbidden")) as fit_block, \
             patch("scipy.optimize.minimize", side_effect=RuntimeError("Optimization forbidden")) as minimize_block:
            for frequency, name in SELECTED.items():
                case = next(c for c in settings["cases"] if c["frequency"] == frequency and c["model"] == name)
                record_data = git_blob(source, f"{ARCHIVE}/{frequency}/{name}/replications.jsonl.gz", digests)
                records = [json.loads(line) for line in gzip.decompress(record_data).decode().splitlines()]
                samples, checks = replay_case(case, records, settings["seed"], functions)
                observed_file = ROOT/"results"/"part2"/("final_comparison/daily" if frequency == "daily" else "weekly_ar_comparison")/"acf.csv"
                observed = pd.read_csv(observed_file, float_precision="round_trip")
                local_inputs[str(observed_file.relative_to(ROOT))] = sha256(observed_file)
                bands = quantile_table(case, samples, observed)
                out = OUTPUT/frequency
                out.mkdir(parents=True, exist_ok=True)
                np.savez_compressed(out/"acf_samples.npz", **samples)
                bands.to_csv(out/"bands.csv", index=False, float_format="%.17g")
                checks.to_csv(out/"reconstruction_checks.csv", index=False, float_format="%.17g")
                fig, geometry = make_figure(frequency, observed, bands, case["nobs"])
                pdf, png = io.BytesIO(), io.BytesIO()
                fig.savefig(pdf, format="pdf", bbox_inches="tight", metadata={"CreationDate": None, "ModDate": None})
                fig.savefig(png, format="png", bbox_inches="tight")
                plt.close(fig)
                target = FIGURE_FILES[frequency]
                old_pdf = git_blob(source, str(target.with_suffix(".pdf").relative_to(ROOT)), digests)
                np.testing.assert_allclose(pdf_box(old_pdf), pdf_box(pdf.getvalue()), rtol=0, atol=1e-5)
                target.with_suffix(".pdf").write_bytes(pdf.getvalue())
                target.with_suffix(".png").write_bytes(png.getvalue())
                figures[frequency] = {"PDF_media_box_unchanged": True, "axes": geometry,
                    "PDF_sha256": sha256(target.with_suffix(".pdf")), "PNG_sha256": sha256(target.with_suffix(".png"))}
                outputs[frequency] = {"model": name, "n_train": case["nobs"], "n_assigned": 999,
                    "n_valid": len(samples["replication_id"]), "failed_ids": checks.loc[~checks.used_for_quantiles, "replication"].tolist(),
                    "all_return_hashes_verified": bool(checks.return_hash_verified.all()),
                    "diagnostic_statistics_verified": int(checks.used_for_quantiles.sum())*7,
                    "diagnostic_max_abs_error": float(checks.diagnostic_max_abs_error.max()),
                    "displayed_lags": ACF_LAGS[frequency], "series": ["z_t", "z_t_squared"]}
                print(f"{frequency}: verified 999 return hashes, {outputs[frequency]['n_valid']} residual paths, "
                      f"{outputs[frequency]['diagnostic_statistics_verified']} archived diagnostic statistics", flush=True)
            if fit_block.call_count or minimize_block.call_count:
                raise RuntimeError("An optimization call was attempted")
        if qq_before != {str(p.relative_to(ROOT)): sha256(p) for p in QQ_FILES}:
            raise RuntimeError("A Q-Q plot changed")
        for p, digest in local_inputs.items():
            if sha256(ROOT/p) != digest:
                raise RuntimeError(f"Previous input changed: {p}")
        write_json(OUTPUT/"manifest.json", {"source_commit": source, "seed": settings["seed"],
            "label": LABEL, "source_sha256": digests, "local_inputs_sha256": local_inputs,
            "cases": outputs, "figures": figures, "code_sha256": sha256(Path(__file__)),
            "packages": {p: importlib.metadata.version(p) for p in ("numpy", "scipy", "statsmodels", "arch", "matplotlib")},
            "conditional_model_optimization_calls": 0, "scipy_minimize_calls": 0,
            "QQ_plots_unchanged": True, "holdout_used": False,
            "quantiles": [.025, .975], "quantile_method": "linear", "lag_zero_excluded": True,
            "bands_recentered": False, "simultaneous_coverage_claimed": False,
            "failed_refit_policy": "Retain its verified original return hash; exclude absent residual ACF without replacement. Daily quantiles condition on 998 valid refits; failed ID 510 remains explicit.",
            "untouched_panels": "Other candidate columns and the absolute-residual row retain their original iid shading; only the four paper-displayed selected z/z2 panels change."})
    finally:
        state["active"] = False


if __name__ == "__main__":
    main()
