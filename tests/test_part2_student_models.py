"""Distribution, moment, restricted covariance and HAC checks for the final round."""

import unittest
from types import SimpleNamespace

import numpy as np
import pandas as pd
import statsmodels.api as sm
from arch.univariate import StudentsT
from scipy import integrate

from scripts.finalize_part2_models import robust_lag_one
from scripts.part2_student_models import (
    innovation_distribution, student_abs_mean, student_abs_mean_derivative,
    student_parameters, student_properties,
)
from scripts.part2_volatility_models import NORMAL_ABS_MEAN, recursive_path


class StudentModelTests(unittest.TestCase):
    def test_unit_variance_t_density_matches_library_and_units(self):
        law = innovation_distribution(6.)
        self.assertAlmostEqual(law.var(), 1.)
        x = np.array([-.02, .005, .04]); h = np.array([.0002, .0003, .0004])
        ll = np.sum(law.logpdf(x/np.sqrt(h))-.5*np.log(h))
        self.assertAlmostEqual(ll, StudentsT().loglikelihood([6.],x,h),places=12)
        scaled = StudentsT().loglikelihood([6.],100*x,10000*h)
        self.assertAlmostEqual(ll, scaled+len(x)*np.log(100),places=12)

    def test_absolute_t_moment_and_nu_derivative(self):
        for nu in (3.,5.5,10.):
            law = innovation_distribution(nu)
            quadrature = 2*integrate.quad(lambda z:z*law.pdf(z),0,np.inf,epsabs=1e-12)[0]
            self.assertAlmostEqual(student_abs_mean(nu),quadrature,places=11)
            difference = (student_abs_mean(nu+1e-4)-student_abs_mean(nu-1e-4))/2e-4
            self.assertAlmostEqual(student_abs_mean_derivative(nu),difference,places=8)

    def test_student_centering_preserves_paths_with_presample_adjustment(self):
        p = {"mu":.001,"omega":-.15,"alpha[1]":.15,"gamma[1]":-.04,"beta[1]":.98,"nu":6.}
        returns = np.array([.01,-.02,.005,-.015]); backcast=.0004
        epsilon, expected = recursive_path("EGARCH",returns,p,backcast)
        center = student_abs_mean(p['nu'])
        omega = p['omega']+p['alpha[1]']*(center-NORMAL_ABS_MEAN)
        actual = np.empty(4)
        actual[0] = np.exp(omega+p['beta[1]']*np.log(backcast)+p['alpha[1]']*(NORMAL_ABS_MEAN-center))
        for t in range(1,4):
            z=epsilon[t-1]/np.sqrt(actual[t-1])
            actual[t]=np.exp(omega+p['beta[1]']*np.log(actual[t-1])+p['alpha[1]']*(abs(z)-center)+p['gamma[1]']*z)
        np.testing.assert_allclose(actual,expected,rtol=1e-13)

    def test_full_egarch_intercept_covariance_includes_nu(self):
        names=['mu','omega','alpha[1]','gamma[1]','beta[1]','nu']
        fit=SimpleNamespace(params=pd.Series([.1,.02,.15,-.04,.98,6.],index=names),
                            param_cov=pd.DataFrame(np.diag([.01,.02,.003,.004,.0002,.7])))
        p,table,info=student_parameters('EGARCH-t',fit)
        cov=np.array(info['reported_covariance_decimal'])
        gradient=np.array([0,1,student_abs_mean(6.)-NORMAL_ABS_MEAN,0,0,.15*student_abs_mean_derivative(6.)])
        self.assertAlmostEqual(info['equivalent_Student_centered_omega_robust_se']**2,gradient@cov@gradient,places=14)
        self.assertAlmostEqual(cov[1,4],2*np.log(100)*.0002)
        self.assertTrue(pd.isna(table.loc[table.parameter=='nu','p_value_two_sided_normal'].iloc[0]))

    def test_exact_igarch_t_free_covariance_includes_shape(self):
        fit=SimpleNamespace(params=pd.Series([.1,.02,.08,7.],index=['mu','omega','alpha[1]','nu']),
                            param_cov=pd.DataFrame(np.diag([.01,.02,.003,.4])))
        p,table,info=student_parameters('IGARCH-t',fit)
        self.assertEqual(p['alpha[1]']+p['beta[1]'],1.)
        self.assertEqual(len(info['free_parameter_names']),4)
        cov=np.array(info['reported_covariance_decimal'])
        self.assertAlmostEqual(cov[2,2]+cov[4,4]+2*cov[2,4],0.)
        self.assertAlmostEqual(cov[3,3],.4)

    def test_student_gjr_moment_formula_and_infinite_fourth(self):
        p={'mu':0.,'omega':.00003,'alpha[1]':0.,'gamma[1]':.2,'beta[1]':.6,'nu':6.}
        properties=student_properties('GJR-t',p)
        self.assertAlmostEqual(properties['persistence_measure'],.7)
        self.assertAlmostEqual(properties['fourth_moment_coefficient'],.6)
        self.assertAlmostEqual(properties['unconditional_pearson_kurtosis'],7.65)
        p['nu']=3.
        properties=student_properties('GJR-t',p)
        self.assertTrue(properties['covariance_stationarity'])
        self.assertFalse(properties['fourth_moment_exists'])
        self.assertEqual(properties['kurtosis_status'],'infinite_fourth_moment')

    def test_egarch_t_log_stationarity_is_not_finite_return_variance(self):
        p={'mu':0.,'omega':-.2,'alpha[1]':.1,'gamma[1]':-.03,'beta[1]':.9,'nu':8.}
        props=student_properties('EGARCH-t',p)
        self.assertTrue(props['strict_stationarity'])
        self.assertFalse(props['covariance_stationarity'])
        self.assertFalse(props['fourth_moment_exists'])
        self.assertEqual(props['variance_status'],'infinite')
        p['alpha[1]']=p['gamma[1]']=0.
        props=student_properties('EGARCH-t',p)
        self.assertAlmostEqual(props['unconditional_variance'],np.exp(-2))
        self.assertAlmostEqual(props['unconditional_pearson_kurtosis'],4.5)
        p['alpha[1]']=-.1;p['gamma[1]']=.02;p['beta[1]']=-.3
        self.assertFalse(student_properties('EGARCH-t',p)['covariance_stationarity'])

    def test_hac_moment_test_matches_independent_library_and_scale(self):
        rng=np.random.default_rng(42)
        y=rng.normal(size=160)*np.linspace(.5,2.,160)
        tests=robust_lag_one(y,'weekly_return')
        centered=y-y.mean();products=centered[1:]*centered[:-1]
        for row in tests.itertuples():
            fit=sm.OLS(products,np.ones((len(products),1))).fit(cov_type='HAC',cov_kwds={'maxlags':row.hac_bandwidth,'use_correction':False})
            self.assertAlmostEqual(row.normal_z,fit.params[0]/fit.bse[0],places=12)
        scaled=robust_lag_one(100*y,'weekly_return')
        np.testing.assert_allclose(tests.normal_z,scaled.normal_z,rtol=1e-13)


if __name__=='__main__':
    unittest.main()
