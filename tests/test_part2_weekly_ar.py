"""AR timing, identical sample/nesting, covariance, moments and NIC targets."""

import unittest
from types import SimpleNamespace

import numpy as np
import pandas as pd

from scripts.part2_weekly_ar_gjr import (
    ar_path, ar_properties, ar_returns_from_innovations, build_ar_model,
    lagged_returns, nic_with_mean, transform_parameters,
)
from scripts.part2_volatility_models import recursive_path


class WeeklyARTests(unittest.TestCase):
    def test_lag_preserves_first_observation_and_never_wraps_last_return(self):
        r=np.array([.2,-.3,.4])
        np.testing.assert_array_equal(lagged_returns(r),[0.,.2,-.3])
        model=build_ar_model(r)
        self.assertEqual(model.hold_back,0)
        self.assertEqual(model.regressors.shape,(3,2))
        np.testing.assert_allclose(model.regressors[:,1]/100,[0.,.2,-.3])

    def test_hand_calculated_mean_and_signed_innovation_timing(self):
        p={'c':.1,'phi':.5,'omega':.2,'alpha[1]':.1,'gamma[1]':.2,'beta[1]':.6,'nu':8.}
        mean,epsilon,h=ar_path(np.array([.2,-.3,.4]),p,1.)
        np.testing.assert_allclose(mean,[.1,.2,-.05],atol=1e-15)
        np.testing.assert_allclose(epsilon,[.1,-.5,.45],atol=1e-15)
        np.testing.assert_allclose(h,[1.,.801,.7556],atol=1e-15)

    def test_zero_phi_is_the_same_constant_mean_variance_likelihood_input(self):
        r=np.array([.02,-.03,.01,.005]);p={'c':.001,'phi':0.,'omega':1e-5,'alpha[1]':.03,'gamma[1]':.06,'beta[1]':.9,'nu':8.}
        mean,epsilon,h=ar_path(r,p,.0004)
        expected_e,expected_h=recursive_path('GJR',r,{**p,'mu':p['c']},.0004)
        np.testing.assert_array_equal(epsilon,expected_e)
        np.testing.assert_array_equal(h,expected_h)
        model=build_ar_model(r)
        residuals=model.resids(np.array([100*p['c'],0.]),y=100*r,regressors=model.regressors)
        np.testing.assert_allclose(residuals/100,epsilon,atol=1e-16)

    def test_full_covariance_units_and_long_run_mean_cross_term(self):
        cov=np.diag([.04,.0025,.01,.004,.004,.003,1.]);cov[0,1]=cov[1,0]=.002
        fit=SimpleNamespace(params=pd.Series([.5,-.1,.3,.02,.1,.9,8.],index=['Const','r_lag','omega','alpha[1]','gamma[1]','beta[1]','nu']),param_cov=pd.DataFrame(cov))
        p,table,info=transform_parameters(fit)
        self.assertAlmostEqual(p['c'],.005);self.assertAlmostEqual(p['phi'],-.1);self.assertAlmostEqual(p['omega'],.00003)
        c=np.array(info['free_covariance_decimal'])
        self.assertAlmostEqual(c[0,1],.00002)
        gradient=np.array([1/1.1,.005/1.1**2])
        self.assertAlmostEqual(info['long_run_mean_robust_se']**2,gradient@c[:2,:2]@gradient,places=15)
        self.assertTrue(pd.isna(table.loc[table.parameter=='nu','p_value_two_sided_normal']).iloc[0])

    def test_ar_stationarity_and_return_variance_use_innovation_variance(self):
        p={'c':.002,'phi':.5,'omega':.00004,'alpha[1]':0.,'gamma[1]':0.,'beta[1]':.6,'nu':8.}
        prop=ar_properties(p)
        self.assertTrue(prop['strict_stationarity']);self.assertTrue(prop['fourth_return_moment_exists'])
        self.assertAlmostEqual(prop['innovation_process']['unconditional_variance'],.0001)
        self.assertAlmostEqual(prop['return_unconditional_variance'],.0001/.75)
        self.assertAlmostEqual(prop['return_unconditional_mean'],.004)
        p['nu']=3.
        self.assertTrue(ar_properties(p)['covariance_stationarity'])
        self.assertFalse(ar_properties(p)['fourth_return_moment_exists'])
        p['phi']=1.01
        self.assertFalse(ar_properties(p)['strict_stationarity'])
        self.assertIsNone(ar_properties(p)['return_unconditional_variance'])

    def test_joint_simulation_uses_return_lag_not_innovation_lag(self):
        e=np.array([[1.,-1.],[0.,2.],[.5,0.]])
        np.testing.assert_allclose(ar_returns_from_innovations(e,.1,.5,0.),[[1.1,-.9],[.65,1.65],[.925,.925]],atol=1e-15)

    def test_nic_time_varying_mean_correction_is_averaged_inside_bins(self):
        pairs=pd.DataFrame({'epsilon_lag':[-.2,.2,1.2]})
        bins=pd.DataFrame({'bin_width':[1.,1.],'bin_id':[0,1],'bin_left':[-.5,.5],'bin_right':[.5,1.5],
                           'right_endpoint_inclusive':[False,True],'bin_midpoint':[0.,1.],'n_obs':[2,1],
                           'empirical_mean_epsilon_t_squared':[2.,4.],'conventional_se':[.2,np.nan]})
        p={'c':.1,'phi':-.1,'omega':.01,'alpha[1]':.1,'gamma[1]':.02,'beta[1]':.8}
        table,d=nic_with_mean('AR1-GJR-t',p,np.array([.2,1.,3.,6.]),np.array([.1,.2,.4,.6]),.1,pairs,bins,1.)
        np.testing.assert_allclose(table.bin_average_mean_shift_squared,[.05,.25])
        np.testing.assert_allclose(table.common_center_second_moment_bin_average,[2.05,6.25])
        self.assertAlmostEqual(d.weighted_mse.iloc[0],4/3)
        self.assertAlmostEqual(d.common_center_weighted_mse.iloc[0],(2*.05**2+2.25**2)/3)


if __name__=='__main__':
    unittest.main()
