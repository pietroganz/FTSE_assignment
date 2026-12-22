"""One weekly extension: AR(1)-GJR-GARCH(1,1) with standardized Student t.

Retain all 751 training returns by conditioning on the fixed presample r_0=0.
The saved constant-mean model is the exact phi=0 nested reference. Original
data and all previous outputs are read-only; the daily selection is unchanged.
"""

import importlib.metadata
import json
import os
import platform
import sys
import tempfile
import warnings
from pathlib import Path

os.environ.setdefault("MPLCONFIGDIR", str(Path(tempfile.gettempdir()) / "ftse-part2-matplotlib"))
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from arch.univariate import ARX, GARCH, StudentsT
from scipy import stats
from statsmodels.tsa.stattools import acf

try:
    from .compare_part2_models import (ROOT, compare_nic, engle_ng, path_statistics,
                                      preliminary_tests, residual_distribution,
                                      sha256, simulate_paths, write_json)
    from .finalize_part2_models import distribution_fit, robust_lag_one
    from .part2_student_models import innovation_distribution, student_properties
    from .part2_volatility_models import OPTIONS, recursive_path, fixed_nic
except ImportError:
    from compare_part2_models import (ROOT, compare_nic, engle_ng, path_statistics,
                                     preliminary_tests, residual_distribution,
                                     sha256, simulate_paths, write_json)
    from finalize_part2_models import distribution_fit, robust_lag_one
    from part2_student_models import innovation_distribution, student_properties
    from part2_volatility_models import OPTIONS, recursive_path, fixed_nic


NAME = "AR1-GJR-t"
BASE = ROOT / "results" / "part2"
OUTPUT = BASE / "weekly_ar_comparison"
FIGURES = ROOT / "figures" / "part2" / "weekly_ar_comparison"
PRESAMPLE_RETURN = 0.
SEED, SIMULATIONS, BURN = 20261222, 500, 3000
REFERENCES = {
    "arch ARX regression and hold-back": "https://arch.readthedocs.io/en/stable/univariate/generated/arch.univariate.ARX.html",
    "arch target-aligned mean regressors": "https://arch.readthedocs.io/en/stable/univariate/univariate_forecasting_with_exogenous_variables.html",
    "Corsi (2010), causal AR representation and AR-ARCH variance": "https://homepage.sns.it/marmi/lezioni/corsi-arma-garch-2010.pdf",
}


def lagged_returns(returns, initial=PRESAMPLE_RETURN):
    r = np.asarray(returns)
    return np.r_[initial, r[:-1]]


def build_ar_model(returns):
    # A supplied, target-aligned lag avoids arch's automatic first-row deletion.
    # This regressor IS the return lag, not an additional external predictor.
    return ARX(100*returns, x=pd.DataFrame({"r_lag": 100*lagged_returns(returns)}),
               lags=None, constant=True, hold_back=0, volatility=GARCH(p=1,o=1,q=1),
               distribution=StudentsT(), rescale=False)


def fit_ar_model(returns, benchmark, backcast):
    starts = [("nested_constant_mean", 0.), ("negative_phi", -.1), ("positive_phi", .1), ("default", None)]
    best, attempts = None, []
    for label, phi in starts:
        start = None if phi is None else [100*benchmark["mu"]*(1-phi), phi,
                 benchmark["omega"]*10000, benchmark["alpha[1]"], benchmark["gamma[1]"], benchmark["beta[1]"], benchmark["nu"]]
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            fit = build_ar_model(returns).fit(starting_values=start, backcast=backcast*10000,
                     cov_type="robust", update_freq=0, disp="off", options=OPTIONS.copy())
        opt = fit.optimization_result
        attempts.append({"start":label,"starting_parameters_scaled":start,"success":bool(opt.success),
                         "status":int(opt.status),"convergence_flag":int(fit.convergence_flag),
                         "message":str(opt.message),"iterations":int(opt.nit),
                         "log_likelihood_scaled":float(fit.loglikelihood),"parameters_scaled":fit.params.to_dict(),
                         "warnings":[f"{w.category.__name__}: {w.message}" for w in caught]})
        if opt.success and fit.convergence_flag == 0 and np.isfinite(fit.loglikelihood):
            if best is None or fit.loglikelihood > best.loglikelihood:
                best = fit
    if best is None:
        raise RuntimeError("No converged finite AR-GJR-t fit")
    return best, attempts


def transform_parameters(fit):
    if list(fit.params.index[:2]) != ["Const", "r_lag"]:
        raise RuntimeError("Unexpected ARX mean parameter ordering")
    names = ["c","phi",*fit.params.index[2:]]
    values = fit.params.to_numpy().copy()
    jacobian = np.diag([.01,1.,.0001,1.,1.,1.,1.])
    values = jacobian @ values
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        scaled_covariance = fit.param_cov.to_numpy()
    covariance = jacobian @ scaled_covariance @ jacobian.T
    se = np.sqrt(np.diag(covariance))
    if not np.isfinite(covariance).all() or not (se>0).all():
        raise RuntimeError("Invalid robust AR-model covariance")
    z = values/se
    table = pd.DataFrame({"model":NAME,"parameter":names,"estimate":values,"robust_std_error":se,
                          "wald_z":z,"p_value_two_sided_normal":2*stats.norm.sf(abs(z)),
                          "log_p_value_two_sided_normal":np.log(2)+stats.norm.logsf(abs(z)),
                          "derived_parameter":False})
    table.loc[table.parameter=="nu",["wald_z","p_value_two_sided_normal","log_p_value_two_sided_normal"]]=np.nan
    table["unit"]=["decimal_return" if n=="c" else "decimal_return_squared" if n=="omega" else "dimensionless" for n in names]
    table["test_note"]="Conventional zero-null Wald approximation; density/regularity/boundary caveats apply"
    table.loc[table.parameter=="nu","test_note"]="No zero-null Wald test: nu=0 inadmissible; Gaussian limit is nu=infinity"
    parameters = dict(zip(names,map(float,values)))
    info = {"free_parameter_names":names,"free_covariance_decimal":covariance.tolist(),
            "covariance_condition_scaled":float(np.linalg.cond(scaled_covariance)),
            "covariance_min_eigenvalue_scaled":float(np.linalg.eigvalsh(scaled_covariance).min()),
            "warnings":[f"{w.category.__name__}: {w.message}" for w in caught]}
    if abs(parameters["phi"])<1:
        gradient=np.zeros(7);gradient[0]=1/(1-parameters["phi"])
        gradient[1]=parameters["c"]/(1-parameters["phi"])**2
        info["long_run_mean"]=parameters["c"]/(1-parameters["phi"])
        info["long_run_mean_robust_se"]=float(np.sqrt(gradient@covariance@gradient))
    return parameters, table, info


def ar_path(returns, parameters, backcast, initial=PRESAMPLE_RETURN):
    lag=lagged_returns(returns,initial)
    mean=parameters["c"]+parameters["phi"]*lag
    # Reuse the identical GJR engine equation with its correct AR innovations.
    epsilon,h=recursive_path("GJR",np.asarray(returns)-parameters["phi"]*lag,
                             {**parameters,"mu":parameters["c"]},backcast)
    return mean,epsilon,h


def ar_properties(parameters):
    phi=parameters["phi"]
    innovation=student_properties("GJR-t",parameters)
    stable=abs(phi)<1
    second=bool(stable and innovation["covariance_stationarity"])
    fourth=bool(stable and innovation["fourth_moment_exists"])
    variance=innovation["unconditional_variance"]/(1-phi*phi) if second else None
    return {"innovation_process":innovation,"ar_stable":stable,
            "ar_stationarity_condition":"|phi|<1 for the causal AR filter",
            "strict_stationarity":bool(stable and innovation["strict_stationarity"]),
            "strict_stationarity_note":"Stable causal AR filter plus strictly stationary GJR innovations and a suitable log moment; fitted finite innovation variance supplies this moment",
            "covariance_stationarity":second,"fourth_return_moment_exists":fourth,
            "return_unconditional_mean":parameters["c"]/(1-phi) if second else None,
            "return_unconditional_variance":variance,
            "return_unconditional_kurtosis_exact":None,
            "return_kurtosis_note":"Fourth moment existence is checked, but dependent GJR innovations prevent use of the iid AR kurtosis formula; finite-sample simulation kurtosis is reported separately",
            "fourth_moment_argument":"For |phi|<1, Minkowski gives ||sum phi^j epsilon_(t-j)||_4 <= ||epsilon||_4/(1-|phi|); conversely epsilon_t=X_t-phi X_(t-1). Thus finite fourth moments of returns and innovations are equivalent for the stable stationary AR model",
            "return_population_acf_1":phi if second else None}


def nic_with_mean(name, parameters, h, mean, baseline_mu, pairs, bins, reference_h):
    proxy={**parameters,"mu":parameters.get("mu",parameters.get("c",0.))}
    table,distances=compare_nic("GJR",proxy,h,baseline_mu,pairs,bins,reference_h)
    table["model"]=name;distances["model"]=name
    table=table.rename(columns={"mean_shift_squared":"bin_average_mean_shift_squared"})
    x=pairs.epsilon_lag.to_numpy();shift=(np.asarray(mean)[1:]-baseline_mu)**2
    for width,gb in bins.groupby("bin_width",sort=False):
        for row in gb.itertuples():
            mask=(x>=row.bin_left)&((x<=row.bin_right) if row.right_endpoint_inclusive else (x<row.bin_right))
            value=float(shift[mask].mean()) if mask.any() else np.nan
            select=np.isclose(table.bin_width,width)&(table.bin_id==row.bin_id)
            table.loc[select,"bin_average_mean_shift_squared"]=value
            table.loc[select,"common_center_second_moment_bin_average"]=table.loc[select,"model_bin_average"]+value
        occupied=table[np.isclose(table.bin_width,width)&(table.n_obs>0)]
        errors=occupied.empirical_mean-occupied.common_center_second_moment_bin_average
        select=np.isclose(distances.bin_width,width)
        distances.loc[select,"common_center_weighted_mse"]=np.average(errors**2,weights=occupied.n_obs)
        distances.loc[select,"common_center_unweighted_mse"]=np.mean(errors**2)
    return table,distances


def ar_returns_from_innovations(innovations, c, phi, initial):
    output=np.empty_like(innovations)
    previous=np.full(innovations.shape[1],initial)
    for t,epsilon in enumerate(innovations):
        previous=c+phi*previous+epsilon
        if not np.isfinite(previous).all():
            raise RuntimeError("Non-finite simulated AR return: never drop or truncate a path")
        output[t]=previous
    return output


def ar_simulations(parameters, returns, h_star):
    rng=np.random.default_rng(SEED)
    uniforms=stats.norm.cdf(rng.standard_normal((len(returns)+BURN,SIMULATIONS)))
    if not ((uniforms>0).all() and (uniforms<1).all()):
        raise RuntimeError("Inverse-CDF endpoint: do not silently truncate innovations")
    shocks=innovation_distribution(parameters["nu"]).ppf(uniforms)
    epsilon=simulate_paths("GJR",parameters,shocks,h_star,burn=0)
    properties=ar_properties(parameters)
    if not properties["ar_stable"]:
        raise RuntimeError("A stationary stylized-fact simulation requires a stable fitted AR filter")
    initial=parameters["c"]/(1-parameters["phi"])
    paths=ar_returns_from_innovations(epsilon,parameters["c"],parameters["phi"],initial)[BURN:]
    values=path_statistics(paths,12)
    if not all(np.isfinite(v).all() for v in values.values()):
        raise RuntimeError("Non-finite simulation statistic: no path deletion allowed")
    empirical={k:float(v[0]) for k,v in path_statistics(returns,12).items()}
    detail=pd.DataFrame(values);detail.insert(0,"replicate",np.arange(1,SIMULATIONS+1));detail.insert(0,"model",NAME)
    summary=[]
    for metric,sample in values.items():
        needs_fourth=metric.startswith("squared_") or metric in ("sample_pearson_kurtosis","leverage_correlation_1")
        defined=properties["fourth_return_moment_exists"] if needs_fourth else properties["covariance_stationarity"]
        q=np.quantile(sample,[.025,.5,.975])
        summary.append({"model":NAME,"metric":metric,"empirical_training_statistic":empirical[metric],
                        "simulation_q025":q[0],"simulation_median":q[1],"simulation_q975":q[2],
                        "empirical_inside_reference_range":bool(q[0]<=empirical[metric]<=q[2]),
                        "population_target_defined_fitted_law":bool(defined),
                        "simulation_interpretation":"joint_AR_and_GJR_after_warmup; fixed parameters"})
    return detail,pd.DataFrame(summary)


def save_figures(results,bins,nic_summary,dates):
    FIGURES.mkdir(parents=True,exist_ok=True)
    colors={"GJR-t":"#ba401c",NAME:"#245d92"}
    plt.rcParams.update({"font.size":9,"pdf.fonttype":42,"savefig.dpi":180,
                         "axes.spines.top":False,"axes.spines.right":False})
    def save(fig,name):
        for extension in ("pdf","png"):
            fig.savefig(FIGURES/f"{name}.{extension}",bbox_inches="tight",
                        metadata={"CreationDate":None,"ModDate":None} if extension=="pdf" else None)
        plt.close(fig)
    fig,axes=plt.subplots(2,1,figsize=(11,6),sharex=True,layout="constrained")
    for name,r in results.items():
        axes[0].plot(dates,r["mean"],label=name,color=colors[name],linewidth=.8)
        axes[1].plot(dates,np.sqrt(r["h"]),label=name,color=colors[name],linewidth=.8)
    axes[0].set(title="Safran weekly: fitted conditional mean and volatility",ylabel="Mean (decimal return)")
    axes[1].set(ylabel="Conditional standard deviation (decimal)",xlabel="Return end date")
    axes[0].legend(frameon=False,ncol=2)
    for ax in axes:ax.grid(alpha=.2)
    save(fig,"mean_volatility_comparison")

    fig,axes=plt.subplots(3,2,figsize=(9,8),sharex=True)
    band=1.96/np.sqrt(len(dates))
    for row,(series,label) in enumerate((("z_t",r"$z_t$"),("z_t_squared",r"$z_t^2$"),("abs_z_t",r"$|z_t|$"))):
        limit=max(1.6*band,1.2*max(abs(r["acf"].loc[(r["acf"].series==series)&(r["acf"].lag>0),"acf"]).max() for r in results.values()))
        for col,(name,r) in enumerate(results.items()):
            ax=axes[row,col];t=r["acf"][(r["acf"].series==series)&(r["acf"].lag>0)]
            ax.vlines(t.lag,0,t.acf,color=colors[name]);ax.axhline(0,color=".5",linewidth=.5)
            ax.axhspan(-band,band,color=".5",alpha=.13)
            ax.set(ylim=(-limit,limit),title=f"{name}: {label}",xlabel="Lag" if row==2 else "")
    fig.suptitle("Safran weekly: standardized residual ACFs\nShading: pointwise iid reference, ignoring fitted-filter uncertainty")
    fig.tight_layout();save(fig,"residual_acf_comparison")

    fig,axes=plt.subplots(1,2,figsize=(10,4.7))
    for ax,(name,r) in zip(axes,results.items()):
        n=len(r["z"]);nu=r["parameters"]["nu"];q=innovation_distribution(nu).ppf((np.arange(1,n+1)-.375)/(n+.25))
        ax.scatter(q,np.sort(r["z"]),s=7,color=colors[name],alpha=.6)
        extent=[min(q.min(),r["z"].min()),max(q.max(),r["z"].max())]
        ax.plot(extent,extent,color=".4",linewidth=.7)
        ax.set(title=f"{name}: nu={nu:.3f}",xlabel="Fitted standardized-t quantile",ylabel="Standardized residual")
        ax.grid(alpha=.2)
    fig.suptitle("Safran weekly: distribution-specific Q-Q comparison")
    fig.tight_layout();save(fig,"distribution_qq_comparison")

    primary=bins[np.isclose(bins.bin_width,.02)&(bins.n_obs>0)]
    full=float(max(abs(bins.bin_left.min()),abs(bins.bin_right.max())))
    fig,axes=plt.subplots(3,2,figsize=(12,12))
    for row in range(3):
        for col,extent in enumerate((full,nic_summary["central_plot_limit"])):
            ax=axes[row,col];x=np.linspace(-extent,extent,501)
            for name,r in results.items():
                if row==0:
                    ax.plot(x,fixed_nic("GJR",r["parameters"],x,nic_summary["reference_h_median"]),color=colors[name],label=name)
                else:
                    t=r["nic_bins"];t=t[np.isclose(t.bin_width,.02)&(t.n_obs>0)&(abs(t.bin_midpoint)<=extent+1e-12)]
                    values=t.model_bin_average if row==1 else t.common_center_second_moment_bin_average
                    ax.plot(t.bin_midpoint,values,linestyle="none",marker="^",color=colors[name],markersize=4,label=name)
            for sparse,face in ((False,"black"),(True,"white")):
                t=primary[(abs(primary.bin_midpoint)<=extent+1e-12)&((primary.n_obs<20)==sparse)]
                bars=t[t.conventional_se.notna()]
                ax.errorbar(bars.bin_midpoint,bars.empirical_mean_epsilon_t_squared,yerr=2*bars.conventional_se,fmt="o",color="black",mfc=face,markersize=3.5,capsize=2,elinewidth=.7,label="Empirical +/-2 SE" if not sparse else "Sparse (n<20)")
                s=t[t.conventional_se.isna()];ax.plot(s.bin_midpoint,s.empirical_mean_epsilon_t_squared,"o",color="black",mfc=face,markersize=3.5)
            title=("Fixed innovation response","Varying-state variance bin averages","Varying-state second moment about baseline mean")[row]
            ax.set(title=title+(": full range" if col==0 else ": central view"),
                   xlabel="Hypothetical innovation x (decimal return)" if row==0 else r"Baseline reference innovation $\epsilon_{t-1}$ (decimal)",
                   ylabel="Squared return / variance (decimal squared)",xlim=(-extent*1.04,extent*1.04))
            ax.axvline(0,color=".6",linewidth=.5);ax.grid(alpha=.2)
    handles,labels=axes[0,0].get_legend_handles_labels()
    fig.legend(handles,labels,ncol=4,loc="upper center",bbox_to_anchor=(.5,.96),frameon=False)
    fig.suptitle("Safran weekly: AR mean extension and common-reference NIC\nOriginal empirical bins/points and h* unchanged",y=.997)
    fig.tight_layout(rect=(0,.02,1,.91))
    fig.text(.5,.005,"Fixed curves, fitted variances and conditional second moments are distinct objects. No empirical smoothing.",ha="center")
    save(fig,"news_impact_comparison")


def write_comparison_table(comparison, parameters, simulated, covariance, benchmark):
    names=["GJR-t",NAME];c=comparison.set_index("model")
    lines=["# Weekly AR extension: numerical comparison", "",
           "751 training returns, 2005-05-20 to 2019-10-04; fixed presample return r_0=0. Parameter parentheses are robust SEs. All dimensional quantities use decimal returns. Diagnostic p-values are preliminary; simulation cells are median [2.5%,97.5%] with parameters fixed.", "",
           "| Quantity / criterion | Constant-mean GJR-t | AR(1)-GJR-t |", "| --- | ---: | ---: |"]
    for parameter in ("c","phi","omega","alpha[1]","gamma[1]","beta[1]","nu"):
        cells=[]
        for name in names:
            key="mu" if name=="GJR-t" and parameter=="c" else parameter
            t=parameters[parameters.model==name].set_index("parameter")
            cells.append("0 (imposed)" if name=="GJR-t" and parameter=="phi" else f"{t.loc[key,'estimate']:.7g} ({t.loc[key,'robust_std_error']:.3g})")
        lines.append("| "+parameter+" | "+" | ".join(cells)+" |")
    mean0=benchmark["parameters_decimal"]["mu"]
    lines.append(f"| Long-run mean | {mean0:.7g} | {covariance['long_run_mean']:.7g} (SE {covariance['long_run_mean_robust_se']:.3g}) |")
    fields=[("Log likelihood","log_likelihood",".7f"),("1. AIC","aic",".6f"),("2. BIC","bic",".6f"),
            ("AR robust normal p-value","phi_normal_p",".5g"),("GJR persistence","variance_persistence",".7f"),
            ("Unconditional RETURN variance","return_unconditional_variance",".7g"),("Finite fourth RETURN moment","fourth_return_moment_exists",""),
            ("3. LB standardized residual p at 12","lb_z_p_12",".5g"),("3. LB squared residual p at 12","lb_squared_z_p_12",".5g"),
            ("3. ARCH-LM p at 12","arch_lm_p_12",".5g"),("3. Engle-Ng joint p","engle_ng_joint_p",".5g"),
            ("3. Standardized residual ACF(1)","standardized_residual_acf_1",".6f"),("3. Residual lag-one HAC p","standardized_residual_hac_p",".5g"),
            ("3. Fitted-t PIT KS distance","distribution_pit_ks",".6f"),("4. Original NIC weighted MSE","nic_weighted_mse",".7g"),
            ("4. Original NIC unweighted MSE","nic_unweighted_mse",".7g"),("4. Mean-adjusted second-moment weighted MSE","nic_mean_adjusted_weighted_mse",".7g"),
            ("4. Mean-adjusted second-moment unweighted MSE","nic_mean_adjusted_unweighted_mse",".7g"),("Optimizer converged","converged","")]
    for label,key,fmt in fields:
        cells=["--" if pd.isna(c.loc[name,key]) else format(c.loc[name,key],fmt) for name in names]
        lines.append("| "+label+" | "+" | ".join(cells)+" |")
    for metric in ("return_acf_1","max_abs_return_acf","abs_return_acf_1","sample_pearson_kurtosis","leverage_correlation_1","abs_return_acf_horizon"):
        s=simulated[simulated.metric==metric].set_index("model")
        cells=[f"{s.loc[name,'simulation_median']:.5g} [{s.loc[name,'simulation_q025']:.5g},{s.loc[name,'simulation_q975']:.5g}]" for name in names]
        lines.append(f"| 5. {metric}; observed {s.empirical_training_statistic.iloc[0]:.5g} | "+" | ".join(cells)+" |")
    lines += ["", "The AR intercept c is not the long-run mean c/(1-phi). Innovation variance/kurtosis are stored separately from return moments; return kurtosis is not calculated using an iid AR formula. Conventional nu=0 Wald tests are omitted. Fixed-state NIC curves are not used in either loss. Mean-adjusted bin values average h_t+(m_t-mu_reference)^2 over the unchanged original bins.", ""]
    (OUTPUT/"comparison.md").write_text("\n".join(lines))


def main():
    weekly=BASE/"weekly";old=BASE/"final_comparison"/"weekly"
    sources=[p for p in (BASE/"final_comparison").rglob("*") if p.is_file()]
    sources += [weekly/p for p in ("training_fitted.csv","model_summary.json","nic/bins.csv","nic/pairs.csv","nic/summary.json")]
    before={str(p.relative_to(ROOT)):sha256(p) for p in sources}
    guard={"active":True}
    def audit(event,args):
        if event!="open" or not guard["active"] or not isinstance(args[0],(str,bytes,os.PathLike)):return
        p=Path(os.fsdecode(args[0])).resolve();mode,flags=args[1:3]
        if p==ROOT/"data" or ROOT/"data" in p.parents:raise RuntimeError("Original data/holdout access prohibited")
        writing=(isinstance(mode,str) and any(c in mode for c in "wax+")) or (isinstance(flags,int) and flags&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND))
        if writing and ((BASE in p.parents and OUTPUT not in p.parents) or (ROOT/"figures"/"part2" in p.parents and FIGURES not in p.parents)):
            raise RuntimeError("Previous result/figure modification prohibited")
    sys.addaudithook(audit)
    try:
        saved=pd.read_csv(weekly/"training_fitted.csv",float_precision="round_trip")
        metadata=json.loads((weekly/"model_summary.json").read_text());returns=saved[metadata["return_column"]].to_numpy()
        if len(returns)!=751 or saved[metadata["date_column"]].iloc[[0,-1]].tolist()!=["2005-05-20","2019-10-04"]:
            raise RuntimeError("Saved weekly training sample changed")
        benchmark=json.loads((old/"models.json").read_text())["GJR-t"];p0=benchmark["parameters_decimal"]
        oldpaths=pd.read_csv(old/"student_fitted_paths.csv",float_precision="round_trip");oldpath=oldpaths[oldpaths.model=="GJR-t"]
        backcast=metadata["backcast_variance_decimal"]
        _,epsilon0,h0=ar_path(returns,{**p0,"c":p0["mu"],"phi":0.},backcast)
        restricted_ll=float(np.sum(innovation_distribution(p0["nu"]).logpdf(epsilon0/np.sqrt(h0))-.5*np.log(h0)))
        np.testing.assert_allclose(h0,oldpath.h_t,atol=1e-14,rtol=1e-10)
        np.testing.assert_allclose(restricted_ll,benchmark["log_likelihood_decimal"],atol=1e-8,rtol=0)
        fit,attempts=fit_ar_model(returns,p0,backcast);p,table,covariance=transform_parameters(fit)
        mean,epsilon,h=ar_path(returns,p,backcast);z=epsilon/np.sqrt(h)
        np.testing.assert_allclose(h,np.asarray(fit.conditional_volatility)**2/10000,atol=1e-14,rtol=1e-9)
        np.testing.assert_allclose(epsilon,np.asarray(fit.resid)/100,atol=1e-14,rtol=1e-9)
        ll=float(fit.loglikelihood+len(returns)*np.log(100));independent=float(np.sum(innovation_distribution(p["nu"]).logpdf(z)-.5*np.log(h)))
        np.testing.assert_allclose(ll,independent,atol=1e-8,rtol=0)
        if ll<restricted_ll-1e-6:raise RuntimeError("AR likelihood below its nested constant-mean optimum")
        if fit.nobs!=751 or fit.num_params!=7:raise RuntimeError("Incorrect common sample or parameter count")
        properties=ar_properties(p);opt=fit.optimization_result
        ar_summary={"model":NAME,"parameters_decimal":p,"nobs":751,"n_free_parameters":7,"log_likelihood_decimal":ll,
                    "aic":-2*ll+14,"bic":-2*ll+7*np.log(751),"covariance":covariance,"properties":properties,
                    "optimizer":{"success":bool(opt.success),"status":int(opt.status),"message":str(opt.message)},
                    "variance_recursion_max_abs_error":float(np.max(abs(h-np.asarray(fit.conditional_volatility)**2/10000))),
                    "independent_log_likelihood_abs_error":abs(ll-independent)}
        results={"GJR-t":{"parameters":p0,"h":h0,"mean":np.full(751,p0["mu"]),"epsilon":epsilon0,"z":epsilon0/np.sqrt(h0),"summary":benchmark},
                 NAME:{"parameters":p,"h":h,"mean":mean,"epsilon":epsilon,"z":z,"summary":ar_summary}}
        bins=pd.read_csv(weekly/"nic/bins.csv",float_precision="round_trip");pairs=pd.read_csv(weekly/"nic/pairs.csv",float_precision="round_trip")
        nic_summary=json.loads((weekly/"nic/summary.json").read_text());baseline_mu=float(saved.conditional_mean_mu.iloc[0])
        distributions=[];quantiles=[];tests=[];engle=[];engle_coeff=[];acf_tables=[];hac=[]
        for name,r in results.items():
            r["nic_bins"],r["nic_distances"]=nic_with_mean(name,r["parameters"],r["h"],r["mean"],baseline_mu,pairs,bins,nic_summary["reference_h_median"])
            r["residual_tests"]=preliminary_tests(r["z"],"weekly");tests.append(r["residual_tests"].assign(model=name))
            en,ec=engle_ng(r["epsilon"],r["z"]);engle.append(en.assign(model=name));engle_coeff.append(ec.assign(model=name))
            r["distribution_fit"],q=distribution_fit(r["z"],r["parameters"]["nu"]);distributions.append({"model":name,**r["distribution_fit"],**residual_distribution(r["z"])});quantiles.append(q.assign(model=name))
            r["acf"]=pd.DataFrame([{"model":name,"series":label,"lag":lag,"acf":v} for label,values in (("z_t",r["z"]),("z_t_squared",r["z"]**2),("abs_z_t",abs(r["z"]))) for lag,v in enumerate(acf(values,nlags=26,fft=True))]);acf_tables.append(r["acf"])
            hac.append(robust_lag_one(r["z"],name))
        detail,sim=ar_simulations(p,returns,nic_summary["reference_h_median"])
        oldsim=pd.read_csv(old/"stylized_facts.csv",float_precision="round_trip");oldsim=oldsim[oldsim.model=="GJR-t"]
        simulated=pd.concat([oldsim,sim],ignore_index=True)
        comparison=[]
        for name,r in results.items():
            summary=r["summary"];t=r["residual_tests"];d=r["nic_distances"];d=d[np.isclose(d.bin_width,.02)].iloc[0]
            def pv(test,series):return float(t[(t.test==test)&(t.series==series)&(t.lag==12)].p_value_approx.iloc[0])
            hp=hac[list(results).index(name)];hp=hp[hp.primary_automatic_bandwidth].iloc[0]
            en=engle[list(results).index(name)]
            prop=properties if name==NAME else None
            comparison.append({"model":name,"nobs":751,"n_free_parameters":7 if name==NAME else 6,
                "log_likelihood":summary["log_likelihood_decimal"],"aic":summary["aic"],"bic":summary["bic"],
                "phi":p["phi"] if name==NAME else 0.,"phi_robust_se":float(table.loc[table.parameter=="phi","robust_std_error"].iloc[0]) if name==NAME else np.nan,
                "phi_normal_p":float(table.loc[table.parameter=="phi","p_value_two_sided_normal"].iloc[0]) if name==NAME else np.nan,
                "nu":r["parameters"]["nu"],"variance_persistence":properties["innovation_process"]["persistence_measure"] if prop else benchmark["properties"]["persistence_measure"],
                "return_unconditional_variance":properties["return_unconditional_variance"] if prop else benchmark["properties"]["unconditional_variance"],
                "fourth_return_moment_exists":properties["fourth_return_moment_exists"] if prop else benchmark["properties"]["fourth_moment_exists"],
                "lb_z_p_12":pv("Ljung-Box","z_t"),"lb_squared_z_p_12":pv("Ljung-Box","z_t_squared"),"arch_lm_p_12":pv("ARCH-LM","z_t"),
                "engle_ng_joint_p":float(en.loc[en.test=="joint_sign_size_bias","p_value_approx"].iloc[0]),
                "standardized_residual_acf_1":hp.sample_acf_1,"standardized_residual_hac_p":hp.p_value_approx,
                "nic_weighted_mse":d.weighted_mse,"nic_unweighted_mse":d.unweighted_mse,
                "nic_mean_adjusted_weighted_mse":d.common_center_weighted_mse,"nic_mean_adjusted_unweighted_mse":d.common_center_unweighted_mse,
                "distribution_pit_ks":r["distribution_fit"]["pit_ks_distance_descriptive"],"converged":summary["optimizer"]["success"]})
            for metric in ("return_acf_1","max_abs_return_acf","abs_return_acf_1","sample_pearson_kurtosis","leverage_correlation_1","abs_return_acf_horizon"):
                cell=simulated[(simulated.model==name)&(simulated.metric==metric)].iloc[0]
                for quantile in ("q025","median","q975"):
                    comparison[-1][f"simulation_{metric}_{quantile}"]=float(cell[f"simulation_{quantile}"])
        comparison=pd.DataFrame(comparison)
        OUTPUT.mkdir(parents=True,exist_ok=True)
        oldparams=pd.read_csv(old/"parameters.csv",float_precision="round_trip");oldparams=oldparams[oldparams.model=="GJR-t"]
        tables={"model_comparison":comparison,"parameters":pd.concat([oldparams,table],ignore_index=True),
                "ar_fitted_paths":pd.DataFrame({"date":saved[metadata["date_column"]],"return":returns,"r_lag":lagged_returns(returns),"conditional_mean":mean,"epsilon_t":epsilon,"h_t":h,"sigma_t":np.sqrt(h),"z_t":z}),
                "residual_tests":pd.concat(tests),"engle_ng_tests":pd.concat(engle),"engle_ng_coefficients":pd.concat(engle_coeff),
                "acf":pd.concat(acf_tables),"distribution_fit":pd.DataFrame(distributions),"distribution_quantiles":pd.concat(quantiles),
                "lag_one_robust_tests":pd.concat(hac),"nic_bins":pd.concat([r["nic_bins"] for r in results.values()]),
                "nic_distances":pd.concat([r["nic_distances"] for r in results.values()]),"ar_simulation_statistics":detail,"stylized_facts":simulated}
        for filename,t in tables.items():t.to_csv(OUTPUT/f"{filename}.csv",index=False,float_format="%.17g")
        write_comparison_table(comparison,tables["parameters"],simulated,covariance,benchmark)
        write_json(OUTPUT/"models.json",{"GJR-t":benchmark,NAME:ar_summary})
        write_json(OUTPUT/"optimizer_attempts.json",attempts)
        write_json(OUTPUT/"verification.json",{"n_train":751,"start":"2005-05-20","end":"2019-10-04","n_nic_pairs":750,
                   "presample_return":PRESAMPLE_RETURN,"common_backcast":backcast,"constant_restriction_loglikelihood":restricted_ll,
                   "saved_constant_loglikelihood":benchmark["log_likelihood_decimal"],"unrestricted_minus_restricted":ll-restricted_ll})
        save_figures(results,bins,nic_summary,pd.to_datetime(saved[metadata["date_column"]]))
        if before!={str(q.relative_to(ROOT)):sha256(q) for q in sources}:raise RuntimeError("An input or daily/previous output changed")
        write_json(OUTPUT/"manifest.json",{"python":platform.python_version(),"packages":{n:importlib.metadata.version(n) for n in ("arch","numpy","pandas","scipy","statsmodels","matplotlib")},
                   "source_sha256":before,"code_sha256":{str(q.relative_to(ROOT)):sha256(q) for q in (Path(__file__),ROOT/"scripts/part2_student_models.py",ROOT/"scripts/part2_volatility_models.py",ROOT/"scripts/finalize_part2_models.py",ROOT/"scripts/compare_part2_models.py",ROOT/"scripts/fit_part2_garch.py",ROOT/"scripts/part2_news_impact.py")},
                   "new_models_estimated":1,"daily_selection":"constant-mean GJR-t unchanged","holdout_read_or_used":False,
                   "runtime_data_open_and_previous_output_write_guard":True,"presample_return":PRESAMPLE_RETURN,
                   "simulation_seed":SEED,"simulations":SIMULATIONS,"warmup":BURN,"references":REFERENCES})
        print(comparison.to_string(index=False),flush=True)
        print("Weekly AR comparison complete:",OUTPUT,flush=True)
    finally:guard["active"]=False


if __name__=="__main__":
    main()
