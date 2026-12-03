"""Test repeated gauntlet crossing-speed variation beyond conventional testing.

Research question: Does gauntlet crossing speed help predict how receivers carry
speed through NFL catches, beyond their 40 and body size?

This script addresses the Combine-only distinctive-measurement prerequisite.
It does not load NFL outcomes or answer the transfer research question.
"""

import argparse
from dataclasses import dataclass
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.stats import spearmanr

from combine_drill_repeatability import centered_by_year
from wr_go_speed_benchmark import icc_absolute
from wr_variance_diagnostic import VarianceModel


ROOT = Path(__file__).resolve().parents[1]
DATA, FIGURES = ROOT / 'data', ROOT / 'figures'
PREFIX = 'wr_gauntlet_distinctive'
BASE = ['forty', 'combine_height', 'combine_weight']
TRACKED = 'tracked_forty_course_speed_mps'
SEED = 20261203
QUESTION = ('Does gauntlet crossing speed help predict how receivers carry speed '
            'through NFL catches, beyond their 40 and body size?')


@dataclass
class Specification:
    name: str
    label: str
    frame: pd.DataFrame
    columns: list
    ridge: float = 1.


def load_data():
    pairs = pd.read_csv(DATA / 'combine_drill_repeatability_pairs.csv')
    pairs = pairs.loc[pairs.position.eq('WR') & pairs.drill.eq('GAUNTLET_DRILL')
                      & pairs.metric.eq('central_course_speed_mps')].copy()
    roster = pd.read_csv(ROOT / 'nfl-big-data-bowl-2027' / 'combine_results.csv')
    pairs = pairs.merge(roster[['nfl_id','draft_year',*BASE]], on=['nfl_id','draft_year'], validate='one_to_one')
    pairs['complete_baseline'] = pairs[BASE].gt(0).all(axis=1)
    primary = pairs.loc[pairs.complete_baseline].copy().reset_index(drop=True)
    attempts = pd.read_csv(DATA / 'combine_drill_repeatability_attempts.csv')
    forty = attempts.loc[attempts.combine_position.eq('WR') & attempts.drill_name.eq('FORTY_YARD_DASH')
                         & attempts.course_status.eq('observed')].groupby('nfl_id').agg(
        tracked_forty_course_speed_mps=('central_course_speed_mps','mean'),
        tracked_forty_reps=('central_course_speed_mps','size'))
    primary = primary.merge(forty,on='nfl_id',how='left',validate='one_to_one')
    primary['gauntlet_mean_mps'] = (primary.a + primary.b) / 2
    common = primary.dropna(subset=[TRACKED]).copy().reset_index(drop=True)
    specs = [Specification('primary', '40 + height + weight', primary, BASE),
             Specification('ols', 'Same controls, unpenalized fit', primary, BASE, 0.),
             Specification('tracked_common_baseline', '40 + size on tracked-40 subset', common, BASE),
             Specification('tracked40', '40 + size + tracked-40 course speed', common, BASE + [TRACKED])]
    return specs, pairs


def predict_baseline(train, test, columns, ridge):
    """Equal receiver weight; training-only numerical preprocessing, fixed penalty."""
    x = train[columns].to_numpy(float)
    mean, scale = x.mean(axis=0), x.std(axis=0)
    scale = np.where(scale == 0, 1., scale)
    design = np.column_stack([np.ones(len(train)), (x - mean) / scale])
    penalty = np.diag([0., *([ridge] * len(columns))])
    target = train.gauntlet_mean_mps.to_numpy(float)
    if ridge == 0:
        coef = np.linalg.lstsq(design, target, rcond=None)[0]
    else:
        coef = np.linalg.solve(design.T @ design + penalty, design.T @ target)
    test_x = np.column_stack([np.ones(len(test)), (test[columns].to_numpy(float) - mean) / scale])
    return test_x @ coef, coef, mean, scale


def residualize(frame, columns, ridge=1.):
    """Both test repetitions subtract one expectation trained on other draft classes."""
    predictions = np.full(len(frame), np.nan)
    means = np.full(len(frame), np.nan)
    fold_rows, coefficients = [], []
    years = frame.draft_year.to_numpy()
    for year in sorted(np.unique(years)):
        train = frame.iloc[np.flatnonzero(years != year)]
        ix = np.flatnonzero(years == year)
        test = frame.iloc[ix]
        if set(train.nfl_id).intersection(test.nfl_id):
            raise AssertionError('A held-out receiver entered baseline training')
        predicted, coef, center, scale = predict_baseline(train,test,columns,ridge)
        predictions[ix], means[ix] = predicted, train.gauntlet_mean_mps.mean()
        a, b = test.a.to_numpy()-predicted, test.b.to_numpy()-predicted
        fold_rows.append(dict(held_out_class=year,players=len(test),train_players=len(train),
            raw_icc=icc_absolute(test.a,test.b),residual_icc=icc_absolute(a,b),
            expectation_mae_mps=np.mean(abs(test.gauntlet_mean_mps-predicted)),
            expectation_rmse_mps=np.sqrt(np.mean((test.gauntlet_mean_mps-predicted)**2)),
            mean_expected_mps=np.mean(predicted),mean_observed_mps=test.gauntlet_mean_mps.mean(),
            mean_residual_mps=np.mean((a+b)/2)))
        for i, (name, coefficient) in enumerate(zip(['Intercept',*columns],coef)):
            coefficients.append(dict(held_out_class=year,term=name,coefficient=coefficient,
                train_center=np.nan if i==0 else center[i-1],train_scale=np.nan if i==0 else scale[i-1]))
    result = frame.copy()
    result['expected_gauntlet_mps'] = predictions
    result['fold_mean_expectation_mps'] = means
    result['residual_a_mps'] = result.a - predictions
    result['residual_b_mps'] = result.b - predictions
    result['mean_residual_mps'] = (result.residual_a_mps + result.residual_b_mps) / 2
    if not np.isfinite(predictions).all():
        raise RuntimeError('Missing held-out predictions')
    return result,pd.DataFrame(fold_rows),pd.DataFrame(coefficients)


def summarize(frame):
    a,b = frame.a.to_numpy(),frame.b.to_numpy()
    ra,rb = frame.residual_a_mps.to_numpy(),frame.residual_b_mps.to_numpy()
    ac,bc = centered_by_year(ra,rb,frame.draft_year.to_numpy())
    raw_ac,raw_bc = centered_by_year(a,b,frame.draft_year.to_numpy())
    target,pred = frame.gauntlet_mean_mps.to_numpy(),frame.expected_gauntlet_mps.to_numpy()
    error = target-pred
    return dict(players=len(frame),raw_icc=icc_absolute(a,b),
        residual_icc=icc_absolute(ra,rb),raw_class_centered_icc=icc_absolute(raw_ac,raw_bc),
        residual_class_centered_icc=icc_absolute(ac,bc),
        residual_rho=spearmanr(ra,rb).statistic,
        residual_sd_a_mps=np.std(ra,ddof=1),residual_sd_b_mps=np.std(rb,ddof=1),
        median_absolute_rep_difference_mps=np.median(abs(rb-ra)),
        expectation_mae_mps=np.mean(abs(error)),expectation_rmse_mps=np.sqrt(np.mean(error**2)),
        fold_mean_rmse_mps=np.sqrt(np.mean((target-frame.fold_mean_expectation_mps)**2)),
        oof_r2=1-np.sum(error**2)/np.sum((target-target.mean())**2),
        skill_vs_fold_mean=1-np.sum(error**2)/np.sum((target-frame.fold_mean_expectation_mps)**2))


def conditional_variance(frame, columns):
    """Complementary all-sample REML conditional player ICC, class fixed effects.

    This estimates variance after the same linear covariates, avoiding interpreting
    common errors in a held-out expectation as new biological/football skill.
    """
    x = frame[columns].to_numpy(float)
    scale = x.std(axis=0)
    x = (x-x.mean(axis=0))/np.where(scale==0,1.,scale)
    year_terms = pd.get_dummies(frame.draft_year,drop_first=True).to_numpy(float)
    design = np.column_stack([np.ones(len(frame)),x,year_terms])
    # Each bootstrap copy is a distinct receiver cluster even if source IDs repeat.
    player = np.repeat(np.arange(len(frame)),2)
    y = frame[['a','b']].to_numpy(float).ravel()
    fit = VarianceModel(y,np.repeat(design,2,axis=0),player,np.tile([0,1],len(frame)),False).fit()
    return dict(conditional_icc=fit['conditional_player_icc'],
                conditional_player_sd_mps=fit['player_sd'],rep_residual_sd_mps=fit['residual_sd'])


def bootstrap_analysis(spec, repetitions):
    frame = spec.frame.reset_index(drop=True)
    strata = [np.flatnonzero(frame.draft_year.to_numpy()==year) for year in sorted(frame.draft_year.unique())]
    rng = np.random.default_rng(SEED)
    rows,failures = [],[]
    for rep in range(repetitions):
        ix=np.concatenate([rng.choice(indices,len(indices),replace=True) for indices in strata])
        sampled=frame.iloc[ix].reset_index(drop=True)
        try:
            residuals,_,_=residualize(sampled,spec.columns,spec.ridge)
            rows.append(dict(replicate=rep,**summarize(residuals),**conditional_variance(sampled,spec.columns)))
        except (ValueError,RuntimeError,np.linalg.LinAlgError) as error:
            failures.append(dict(specification=spec.name,replicate=rep,reason=str(error)))
        if (rep+1)%500==0:
            print(f'  {spec.name}: {rep+1}/{repetitions} receiver bootstraps',flush=True)
    return pd.DataFrame(rows),failures


def influence(spec):
    rows=[]
    for player in spec.frame.nfl_id:
        subset=spec.frame.loc[spec.frame.nfl_id.ne(player)].reset_index(drop=True)
        residuals,_,_=residualize(subset,spec.columns,spec.ridge)
        rows.append(dict(removed_nfl_id=player,**summarize(residuals),**conditional_variance(subset,spec.columns)))
    return pd.DataFrame(rows)


def plot_results(summary,primary):
    fig,axes=plt.subplots(1,3,figsize=(14,5),layout='constrained')
    p=summary.loc[summary.specification.eq('primary')].iloc[0]
    metrics=[('raw_icc','Raw gauntlet'),('residual_icc','Held-out residual'),
             ('residual_class_centered_icc','Residual, class centered'),('conditional_icc','Conditional mixed model')]
    for i,(metric,label) in enumerate(metrics):
        axes[0].plot([p[f'{metric}_low'],p[f'{metric}_high']],[i,i],color='#527b9a',lw=2)
        axes[0].plot(p[metric],i,'o',color='#234b6a')
    axes[0].set(yticks=range(len(metrics)),yticklabels=[m[1] for m in metrics],xlim=(0,1),
                xlabel='Agreement ICC / conditional player ICC',title=f'Same {p.players} paired receivers')
    axes[0].invert_yaxis()
    for year,color in zip(sorted(primary.draft_year.unique()),['#440154','#21918c','#d1b900']):
        part=primary.loc[primary.draft_year.eq(year)]
        axes[1].scatter(part.residual_a_mps,part.residual_b_mps,color=color,s=24,alpha=.8,label=str(year))
    axes[1].legend(title='Draft class',fontsize=7,title_fontsize=8,frameon=False,loc='upper left')
    limits=[min(primary.residual_a_mps.min(),primary.residual_b_mps.min())-.05,
            max(primary.residual_a_mps.max(),primary.residual_b_mps.max())+.05]
    axes[1].plot(limits,limits,'--',color='gray')
    axes[1].set(xlim=limits,ylim=limits,xlabel='First-run residual speed (m/s)',
                ylabel='Second-run residual speed (m/s)',title='Expectation trained on other classes')
    axes[2].scatter(primary.expected_gauntlet_mps,primary.gauntlet_mean_mps,s=24,color='#527b9a',alpha=.8)
    limits=[min(primary.expected_gauntlet_mps.min(),primary.gauntlet_mean_mps.min())-.05,
            max(primary.expected_gauntlet_mps.max(),primary.gauntlet_mean_mps.max())+.05]
    axes[2].plot(limits,limits,'--',color='gray')
    axes[2].set(xlim=limits,ylim=limits,xlabel='Expected gauntlet speed (m/s)',
                ylabel='Observed two-run mean speed (m/s)',title=f'Baseline calibration: held-out R²={p.oof_r2:.2f}')
    fig.suptitle('Distinctive gauntlet measurement: Combine-only; NFL research question remains open',fontsize=13)
    fig.savefig(FIGURES/f'{PREFIX}.png',dpi=160)
    plt.close(fig)


def report(summary,folds,primary,coverage,influence_table,failures,bootstrap):
    p=summary.loc[summary.specification.eq('primary')].iloc[0]
    strong=summary.loc[summary.specification.eq('tracked40')].iloc[0]
    lines=['DISTINCTIVE GAUNTLET SIGNAL: COMBINE-ONLY CHECK','',
        'RESEARCH QUESTION',QUESTION,'',
        'READOUT',
        'Repeatable gauntlet variation remains after the specified 40/body-size controls.',
        f'Primary sample: {p.players} paired receivers ({2*int(p.players)} gauntlet runs), versus 93 raw paired receivers.',
        f'Raw same-sample ICC: {p.raw_icc:.3f} [{p.raw_icc_low:.3f}, {p.raw_icc_high:.3f}].',
        f'Held-out residual ICC: {p.residual_icc:.3f} [{p.residual_icc_low:.3f}, {p.residual_icc_high:.3f}].',
        f'Class-centered residual ICC: {p.residual_class_centered_icc:.3f} [{p.residual_class_centered_icc_low:.3f}, {p.residual_class_centered_icc_high:.3f}].',
        f'Conditional mixed-model ICC: {p.conditional_icc:.3f} [{p.conditional_icc_low:.3f}, {p.conditional_icc_high:.3f}].',
        f'Conditional receiver SD: {p.conditional_player_sd_mps:.3f} m/s; rep residual SD: {p.rep_residual_sd_mps:.3f} m/s.',
        f'Stronger tracked-40 control, common {strong.players}-receiver subset: conditional ICC {strong.conditional_icc:.3f} [{strong.conditional_icc_low:.3f}, {strong.conditional_icc_high:.3f}].',
        'Recommendation: advance the measurement to NFL catch-window feasibility, while',
        'keeping the expectation score provisional. Do not label residuals catching skill.', '',
        'IMPORTANT CALIBRATION LIMIT',
        f'40 + body size expectation model held-out R²={p.oof_r2:.3f}; skill vs fold-training-mean={p.skill_vs_fold_mean:.3f}.',
        f'Expected-speed RMSE={p.expectation_rmse_mps:.3f} m/s versus fold-mean RMSE={p.fold_mean_rmse_mps:.3f} m/s.',
        'The baseline does not accurately predict gauntlet speed across classes. Subtracting',
        'an imperfect expectation can add stable prediction errors to both residual reps.',
        'Class-centering and the separate conditional variance model address different parts',
        'of this concern; none proves an intrinsic skill or full removal of athletic ability.',
        'Do not interpret raw-minus-adjusted ICC changes as a causal variance decomposition.',
        'Do not present the above-expectation residual as a calibrated scouting ranking.', '',
        'METHODS',
        'WR GAUNTLET_DRILL central course y=10->40 or 40->10 source yards, unchanged from',
        'the drill audit. First two valid chronological runs; all pairs are mirrored.',
        'Primary requires finite positive official 40, height and weight for both-run receivers.',
        'Seven raw repeat receivers lack official 40 and are excluded; no missing-value imputation.',
        'Unadjusted and adjusted primary comparisons use the same complete-case pairs.',
        'Expected two-run mean is fit on other draft classes only, equal receiver weight.',
        'Predictors: official 40, height and weight; training-only standardization; fixed',
        'ridge penalty 1, unpenalized intercept. No penalty/feature/outcome selection.',
        'Both held-out repetitions subtract the same expectation. Neither repetition from',
        'a held-out receiver enters training. Raw and residual ICC(A,1) penalize disagreement.',
        'Residual class-centering removes each class paired grand mean from both runs.',
        'Complementary Gaussian REML: each raw run ~ linear controls + class fixed effects',
        '+ receiver random intercept. Conditional ICC=receiver/(receiver+rep residual variance).',
        'This is an all-sample variance diagnostic, not held-out accuracy or an absolute-',
        'agreement ICC between the residual pairs; differences in estimands are explicit.',
        'Sensitivity: unpenalized expected-speed regression on same primary sample; stronger',
        'controls adding mean tracked-40 central-course speed on its available subset. An',
        'official-40/body-size-only comparison is refit on that identical subset.',
        f'{bootstrap} full-refit paired-receiver bootstraps per specification, within draft',
        'class, seed 20261203. Each resampled receiver retains both gauntlet runs; duplicate',
        'draws are distinct clusters in REML. Refit class holdouts, scaling, expectations,',
        'residuals and conditional variance models every time. Percentile 95% intervals.',
        'Leave one receiver out, refit the entire primary analysis, and export influence.', '',
        'SUMMARY',summary.round(4).to_string(index=False),'',
        'PRIMARY CLASS HOLDOUTS',folds.loc[folds.specification.eq('primary')].round(4).to_string(index=False),'',
        'INFLUENCE RANGES',
        influence_table[['residual_icc','residual_class_centered_icc','conditional_icc']].agg(['min','max']).round(4).to_string(),'',
        'EXCLUDED RAW PAIRS',coverage.loc[~coverage.complete_baseline,['nfl_id','display_name',*BASE]].to_string(index=False),'',
        f'BOOTSTRAP FAILURES: {len(failures)}','',
        'INTERPRETATION',
        'This supports a repeatable movement difference under the specified linear controls.',
        'It does not establish independence from every physical trait, catching skill, cause,',
        'day-to-day stability, NFL transfer or incremental predictive benefit. Stable pacing,',
        'coaching, protocol, tag/course offsets and measurement structure can also contribute.',
        'The official 40 and tracked-40 controls are measured with error; they do not perfectly',
        'represent sprint capacity. Mirrored repetitions come from the same Combine session.',
        'All three classes were already inspected; this is exploratory measurement evidence.',
        'The broad NFL catch research question remains untested in this script.', '',
        'REPRODUCE',
        f'MPLCONFIGDIR=/tmp/wr-gauntlet-mpl .venv/bin/python exploratory_scripts/{Path(__file__).name} --bootstrap {bootstrap}']
    (FIGURES/f'{PREFIX}_summary.txt').write_text('\n'.join(lines)+'\n')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bootstrap',type=int,default=2000)
    args=parser.parse_args()
    if args.bootstrap<1:
        parser.error('--bootstrap must be positive')
    specs,coverage=load_data()
    summaries,predictions,folds,coefs,samples,failures=[],[],[],[],[],[]
    for spec in specs:
        residuals,f,c=residualize(spec.frame,spec.columns,spec.ridge)
        result=dict(specification=spec.name,label=spec.label,**summarize(residuals),
                    **conditional_variance(spec.frame,spec.columns))
        boot,failed=bootstrap_analysis(spec,args.bootstrap)
        if len(boot)<.95*args.bootstrap:
            raise RuntimeError('Too many bootstrap failures')
        for key in ['raw_icc','residual_icc','raw_class_centered_icc','residual_class_centered_icc',
                    'conditional_icc','conditional_player_sd_mps','rep_residual_sd_mps','expectation_rmse_mps','oof_r2']:
            result[f'{key}_low'],result[f'{key}_high']=np.quantile(boot[key],[.025,.975])
        result['bootstrap_successful'],result['bootstrap_failed']=len(boot),len(failed)
        for data in [residuals,f,c,boot]:
            data['specification']=spec.name
        summaries.append(result);predictions.append(residuals);folds.append(f);coefs.append(c);samples.append(boot);failures.extend(failed)
        print(pd.DataFrame([result])[['specification','players','raw_icc','residual_icc','residual_class_centered_icc','conditional_icc','oof_r2']].round(4).to_string(index=False),flush=True)
    summary=pd.DataFrame(summaries)
    prediction,fold=pd.concat(predictions,ignore_index=True),pd.concat(folds,ignore_index=True)
    inf=influence(specs[0])
    for suffix,data in [('summary',summary),('predictions',prediction),('folds',fold),
                        ('coefficients',pd.concat(coefs)),('bootstrap',pd.concat(samples)),
                        ('coverage',coverage),('influence',inf),
                        ('bootstrap_failures',pd.DataFrame(failures,columns=['specification','replicate','reason']))]:
        data.to_csv(DATA/f'{PREFIX}_{suffix}.csv',index=False)
    primary=prediction.loc[prediction.specification.eq('primary')]
    plot_results(summary,primary)
    report(summary,fold,primary,coverage,inf,failures,args.bootstrap)


if __name__=='__main__':
    main()
