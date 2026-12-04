"""First six Combine score / NFL separation correlations, one row per player.

No NFL movement measures enter the outcome or the inclusion criteria. All
available seasons/types/alignments are primary; regular-season WR/slot is a
prespecified sensitivity. Mechanical-transfer tests are not performed here.
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import rankdata
from statsmodels.stats.multitest import multipletests

from archive_paths import ROOT, ACTIVE_DATA
KEY=['game_id','play_id','nfl_id']
SCORES=['burst_score','route_speed_score','sustained_speed_score',
        'braking_intensity_score','turning_quickness_score','speed_through_cut_score']
LABELS=['Burst','Route speed','Sustained speed','Braking intensity','Turning quickness','Speed through cut']
ROUTES={'IN','SLANT','ANGLE','POST','OUT','CORNER'}
SCOPES=['all_available','regular_nonnullified_wr_slot']


def rank_corr(x,y):
    x,y=rankdata(x),rankdata(y)
    x,y=x-x.mean(),y-y.mean()
    denom=np.linalg.norm(x)*np.linalg.norm(y)
    return float(np.dot(x,y)/denom) if denom>0 else np.nan


def paired_bootstrap(x,y,rng,n_resamples,batch=500):
    """Resample whole player pairs, re-ranking ties within every resample."""
    x,y=np.asarray(x),np.asarray(y)
    values=[]
    for start in range(0,n_resamples,batch):
        indices=rng.integers(0,len(x),size=(min(batch,n_resamples-start),len(x)))
        a,b=rankdata(x[indices],axis=1),rankdata(y[indices],axis=1)
        a-=a.mean(axis=1,keepdims=True);b-=b.mean(axis=1,keepdims=True)
        denom=np.linalg.norm(a,axis=1)*np.linalg.norm(b,axis=1)
        rho=np.divide(np.sum(a*b,axis=1),denom,out=np.full(len(a),np.nan),where=denom>0)
        values.extend(rho)
    values=np.asarray(values)
    good=values[np.isfinite(values)]
    low,high=np.quantile(good,[.025,.975]) if len(good) else (np.nan,np.nan)
    return float(low),float(high),len(good)


def permutation_p(x,y,rng,n_resamples,batch=1000):
    """Two-sided random pairing test on ranks, with Monte Carlo +1 correction."""
    a,b=rankdata(x),rankdata(y)
    a,b=a-a.mean(),b-b.mean()
    denom=np.linalg.norm(a)*np.linalg.norm(b)
    if denom<=0:
        return np.nan
    observed=abs(float(np.dot(a,b)/denom))
    extreme=0
    for start in range(0,n_resamples,batch):
        n=min(batch,n_resamples-start)
        permuted=rng.permuted(np.broadcast_to(b,(n,len(b))),axis=1)
        stats=np.sum(permuted*a,axis=1)/denom
        extreme+=int((np.abs(stats)>=observed-1e-12).sum())
    return (extreme+1)/(n_resamples+1)


def fdr_adjust(pvalues,reserved=0):
    """Pad unrun planned tests with p=1 for conservative fixed-family BH."""
    pvalues=np.asarray(pvalues,dtype=float)
    if not np.isfinite(pvalues).all():
        raise ValueError('FDR requires a finite p-value for each planned score')
    full=np.r_[pvalues,np.ones(reserved)]
    return multipletests(full,method='fdr_bh')[1][:len(pvalues)]


def aggregate_players(combine,routes,scope):
    if combine.nfl_id.duplicated().any():
        raise ValueError('Combine file must contain one row per receiver')
    if routes.duplicated(KEY).any():
        raise ValueError('Duplicate NFL player-play records')
    if not set(routes.route_ran).issubset(ROUTES):
        raise ValueError('Unexpected route label in pooled input')
    if scope=='all_available':
        selected=routes.copy()
    elif scope=='regular_nonnullified_wr_slot':
        selected=routes.loc[routes.season_type.eq('REG') &
            routes.play_nullified_by_penalty.eq('N') &
            routes.lined_up_position.isin(['WR','SLOT_WR'])].copy()
    else:
        raise ValueError('Unknown analysis scope')
    observed=selected.loc[np.isfinite(selected.separation_at_pass_forward) &
                          selected.separation_at_pass_forward.ge(0)].copy()
    nfl=selected.groupby(['nfl_id','draft_year'],as_index=False).agg(
        nfl_display_name=('display_name','first'),n_selected_routes=('route_ran','size'))
    summary=observed.groupby(['nfl_id','draft_year'],as_index=False).agg(
        n_separation_routes=('separation_at_pass_forward','size'),
        median_nfl_separation=('separation_at_pass_forward','median'),
        mean_nfl_separation=('separation_at_pass_forward','mean'),
        n_observed_seasons=('season','nunique'),
        first_observed_season=('season','min'),last_observed_season=('season','max'),
        n_targeted_routes=('target',lambda s:s.eq(True).sum()),
        n_non_targeted_routes=('target',lambda s:s.eq(False).sum()),
        n_reg_routes=('season_type',lambda s:s.eq('REG').sum()),
        n_pre_routes=('season_type',lambda s:s.eq('PRE').sum()),
        n_post_routes=('season_type',lambda s:s.eq('POST').sum()),
        n_missing_cushion=('cushion',lambda s:s.isna().sum()))
    nfl=nfl.merge(summary,on=['nfl_id','draft_year'],how='left',validate='one_to_one')
    joined=combine.merge(nfl,on=['nfl_id','draft_year'],how='outer',validate='one_to_one',indicator='join_status')
    joined['display_name']=joined.display_name.fillna(joined.nfl_display_name)
    for c in [c for c in joined if c.startswith('n_')]:
        joined[c]=joined[c].fillna(0).astype(int)
    joined['analysis_scope']=scope
    joined['all_six_scores_observed']=np.isfinite(joined[SCORES]).all(axis=1)
    for threshold in [10,20]:
        joined[f'eligible_{threshold}']=(joined.join_status.eq('both') &
            joined.n_separation_routes.ge(threshold) & joined.all_six_scores_observed)
    return joined.sort_values(['draft_year','display_name']).reset_index(drop=True),observed


def run_tests(players,args):
    results=[]
    for scope_i,scope in enumerate(SCOPES):
        full=players.loc[players.analysis_scope.eq(scope)]
        for threshold in [10,20]:
            sample=full.loc[full[f'eligible_{threshold}']].copy()
            if len(sample)<3:
                raise ValueError(f'Insufficient player coverage: {scope}, {threshold}')
            y=sample.median_nfl_separation.to_numpy()
            for score_i,score in enumerate(SCORES):
                x=sample[score].to_numpy()
                rho=rank_corr(x,y)
                if not np.isfinite(rho):
                    raise ValueError(f'Constant scores or outcome for {score}')
                boot_rng=np.random.default_rng(np.random.SeedSequence([args.seed,scope_i,threshold,score_i,0]))
                perm_rng=np.random.default_rng(np.random.SeedSequence([args.seed,scope_i,threshold,score_i,1]))
                lo,hi,n_valid=paired_bootstrap(x,y,boot_rng,args.bootstrap)
                p=permutation_p(x,y,perm_rng,args.permutations)
                loo=[rank_corr(np.delete(x,i),np.delete(y,i)) for i in range(len(x))]
                stem=score.removesuffix('_score')
                results.append(dict(analysis_scope=scope,min_routes=threshold,score=score,
                    analysis_role=('primary' if scope=='all_available' and threshold==10 else 'sensitivity'),
                    n_players=len(sample),n_separation_routes=int(sample.n_separation_routes.sum()),
                    spearman_rho=rho,ci95_low=lo,ci95_high=hi,
                    permutation_p_two_sided=p,bootstrap_resamples=args.bootstrap,
                    bootstrap_valid=n_valid,permutation_resamples=args.permutations,seed=args.seed,
                    leave_one_player_out_rho_min=min(loo),leave_one_player_out_rho_max=max(loo),
                    n_combine_one_attempt=int(sample[f'{stem}_attempts'].eq(1).sum()),
                    n_combine_one_drill=int(sample[f'{stem}_drills'].eq(1).sum())))
            print(f'Completed {scope}, >= {threshold} routes: {len(sample)} receivers',flush=True)
    results=pd.DataFrame(results)
    for _,indices in results.groupby(['analysis_scope','min_routes']).groups.items():
        p=results.loc[indices,'permutation_p_two_sided']
        results.loc[indices,'p_fdr_bh_6_separation_tests']=fdr_adjust(p)
        results.loc[indices,'p_fdr_bh_12_planned_tests_conservative']=fdr_adjust(p,reserved=6)
    return results


def figures(players,results):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    sample=players.loc[players.analysis_scope.eq('all_available') & players.eligible_10]
    primary=results.loc[results.analysis_role.eq('primary')].set_index('score')
    colors={2023:'#2563eb',2024:'#d97706',2025:'#059669'}
    markers={2023:'o',2024:'s',2025:'^'}
    fig,axes=plt.subplots(2,3,figsize=(15,9),sharex=True,sharey=True,layout='constrained')
    for ax,score,label in zip(axes.flat,SCORES,LABELS):
        for year,g in sample.groupby('draft_year'):
            ax.scatter(g[score],g.median_nfl_separation,c=colors[int(year)],marker=markers[int(year)],
                       s=30,alpha=.8,label=str(int(year)))
        r=primary.loc[score]
        ax.text(.03,.97,f'rank correlation = {r.spearman_rho:+.3f}\n'
                f'95% CI [{r.ci95_low:+.3f}, {r.ci95_high:+.3f}]\n'
                f'p = {r.permutation_p_two_sided:.3f}; adjusted p (12) = {r.p_fdr_bh_12_planned_tests_conservative:.3f}',
                transform=ax.transAxes,va='top',fontsize=9,
                bbox=dict(facecolor='white',edgecolor='.85',alpha=.9))
        ax.set_title(label,fontsize=12)
        ax.set_xlabel('Combine average percentile score (higher is better)')
        ax.set_xlim(0,100)
        ax.grid(alpha=.15)
    axes[0,0].set_ylabel('Median NFL separation at throw (supplied units)')
    axes[1,0].set_ylabel('Median NFL separation at throw (supplied units)')
    handles,labels=axes[0,0].get_legend_handles_labels()
    fig.legend(handles,labels,title='Draft year',loc='outside lower center',ncol=3)
    fig.suptitle(f'Combine route scores versus NFL separation | {len(sample)} receivers, minimum 10 routes\n'
                 'All supplied 2023-2025 seasons, game types and alignments; one point per receiver',fontsize=14)
    fig.savefig(ROOT/'figures/wr_combine_separation_scatterplots.png',dpi=150)
    plt.close(fig)
    fig,ax=plt.subplots(figsize=(10,6),layout='constrained')
    for threshold,offset,color in [(10,.12,'#2563eb'),(20,-.12,'#d97706')]:
        table=results.loc[results.analysis_scope.eq('all_available') & results.min_routes.eq(threshold)].set_index('score').loc[SCORES]
        y=np.arange(len(SCORES))+offset
        ax.errorbar(table.spearman_rho,y,
            xerr=np.vstack([table.spearman_rho-table.ci95_low,table.ci95_high-table.spearman_rho]),
            fmt='o',capsize=3,color=color,label=f'>= {threshold} routes ({int(table.n_players.iloc[0])} receivers)')
    ax.axvline(0,color='.5',linewidth=1)
    ax.set_yticks(np.arange(len(SCORES)),LABELS)
    ax.invert_yaxis();ax.set_xlim(-1,1)
    ax.set_xlabel('Spearman correlation with receiver median separation (95% player-bootstrap interval)')
    ax.set_title('Combine scores versus separation: route-count sensitivity')
    ax.grid(axis='x',alpha=.15);ax.legend(loc='lower left')
    fig.savefig(ROOT/'figures/wr_combine_separation_correlations.png',dpi=160)
    plt.close(fig)


def write_report(players,results,args):
    primary=results.loc[results.analysis_role.eq('primary')].set_index('score')
    scope=players.loc[players.analysis_scope.eq('all_available')]
    sample=scope.loc[scope.eligible_10]
    lines=['# Initial Combine score / NFL separation correlations','',
        f'Combine input: `{args.combine_scores}`.',
        f'NFL input: `{args.nfl_routes}`. Source files and prior exports are unchanged.','',
        '## Design','',
        'Six score/separation tests only: burst, route speed, sustained speed, braking intensity, turning',
        'quickness and speed through cut. The user confirmed higher scores are better and each score is',
        'an average of route-drill percentiles. Scores are used as supplied, not reweighted or recomputed.',
        'No NFL movement-transfer correlations or context-adjusted models are run in this stage.',
        'Outcome: receiver median of all finite nonnegative separation_at_pass_forward values on the six',
        'source labels IN, SLANT, ANGLE, POST, OUT, CORNER. Separation is retained in supplied units.',
        'All available seasons, PRE/REG/POST, alignments, targets/non-targets are primary. No requirement',
        'for derived NFL speed/cut availability is imposed. The 60-degree OUT rule is not an inclusion filter.',
        'Join on nfl_id and draft_year; one observation per receiver, with equal receiver weight.',
        'Route count is the count with observed separation, not all participation records.',
        'Primary minimum = 10 observed-separation routes; sensitivity minimum = 20.',
        'A further prespecified sensitivity keeps only REG, non-nullified, WR/SLOT_WR alignments.',
        'Each scope/threshold reaggregates separation and recomputes coverage.',
        'All six scores are observed for the actual eligible samples; the exported cohort policy requires',
        'all six scores to preserve a common primary comparison set.','',
        '## Statistical methods','',
        'Two-sided Spearman rank correlations. Ties use average ranks.',
        f'{args.bootstrap:,} paired receiver bootstrap samples, percentile 95% confidence intervals;',
        'ranks are recomputed inside each bootstrap sample. NFL routes are not resampled as independent players.',
        f'{args.permutations:,} independent random permutations of receiver outcomes, with the +1 Monte Carlo',
        f'correction for p-values. Root random seed = {args.seed}; each analysis has separate reproducible streams.',
        'Benjamini-Hochberg corrections are exported across the six separation tests and across the originally',
        'planned 12-test family. Because the six mechanical tests have not been run, the latter conservatively',
        'assigns them p=1. It preserves the planned family size without inventing their results.',
        'Sensitivities are descriptive robustness checks, not extra chances to select a significant result.',
        'Leave-one-player-out correlation ranges diagnose influential receivers. Intervals are pointwise,',
        'not simultaneous 95% bands. Permutations and bootstraps are across receivers without covariate adjustment.','',
        '## Coverage','',
        f'{scope.join_status.eq("both").sum()} matched players; {len(sample)} meet the primary threshold.',
        f'Primary routes contributing to receiver medians: {int(sample.n_separation_routes.sum()):,}.',
        f'Draft-year counts: {sample.draft_year.value_counts().sort_index().to_dict()}.',
        f'Unmatched Combine-only players: {scope.loc[scope.join_status.eq("left_only"),"display_name"].tolist()}.',
        f'Unmatched NFL-only players: {scope.loc[scope.join_status.eq("right_only"),"display_name"].tolist()}.','',
        '## Primary results','',
        '| Combine score | Receivers | Spearman rho | 95% CI | Permutation p | Adjusted p, six | Adjusted p, planned 12 |',
        '| --- | ---: | ---: | --- | ---: | ---: | ---: |']
    for score,label in zip(SCORES,LABELS):
        r=primary.loc[score]
        lines.append(f'| {label} | {r.n_players} | {r.spearman_rho:+.3f} | [{r.ci95_low:+.3f}, {r.ci95_high:+.3f}] | {r.permutation_p_two_sided:.4f} | {r.p_fdr_bh_6_separation_tests:.4f} | {r.p_fdr_bh_12_planned_tests_conservative:.4f} |')
    n6=int(primary.p_fdr_bh_6_separation_tests.lt(.05).sum())
    n12=int(primary.p_fdr_bh_12_planned_tests_conservative.lt(.05).sum())
    best=primary.loc[primary.spearman_rho.idxmax()]
    lines += ['',f'{n6} of six primary tests have adjusted p<0.05 across the six separation tests;',
        f'{n12} pass the conservative originally planned 12-test correction.',
        f'The largest positive association is {best.name}: rho={best.spearman_rho:+.3f},',
        f'pointwise 95% CI [{best.ci95_low:+.3f}, {best.ci95_high:+.3f}], unadjusted p={best.permutation_p_two_sided:.5f},',
        f'six-test adjusted p={best.p_fdr_bh_6_separation_tests:.5f}.',
        'Statistical significance after correction and a pointwise interval excluding zero are different criteria.','',
        '## Sensitivity results','',
        '| Scope | Minimum routes | Score | Receivers | rho | 95% CI |',
        '| --- | ---: | --- | ---: | ---: | --- |']
    for r in results.loc[results.analysis_role.ne('primary')].itertuples(index=False):
        lines.append(f'| {r.analysis_scope} | {r.min_routes} | {r.score} | {r.n_players} | {r.spearman_rho:+.3f} | [{r.ci95_low:+.3f}, {r.ci95_high:+.3f}] |')
    lines += ['', '## Interpretation and limits','',
        'These are raw between-receiver associations, not causal effects or held-out prediction accuracy.',
        'Route mix, cushion, coverage, alignment, team/QB, time to throw, draft class and unequal NFL exposure',
        'can influence separation. Pooling several seasons gives earlier classes longer exposure.',
        'Preseason and unusual alignments are included in the requested primary pool; compare the REG WR/slot sensitivity.',
        'The supplied Combine scores are automated/unreviewed, and some cut scores rely on one drill/attempt;',
        'their per-score counts and spread fields remain in the player export. Spreads are not treated as standard errors.',
        'The prior hitch-route correlation reported in the screenshot is not tested here: HITCH is outside this pool.',
        'NFL smoothing differences do not enter this stage because only the supplied separation outcome is used.',
        'A confidence interval crossing zero does not establish absence of a relationship.',
        'Any later adjustment/prediction stage must be reported separately rather than reinterpreting these raw tests.','',
        '## Outputs','',
        '- data/wr_combine_separation_results.csv: all 24 score/scope/threshold results, uncertainty, p-values and corrections.',
        '- data/wr_combine_separation_players.csv: complete outer-join coverage audit, aggregated outcomes and score inputs.',
        '- data/wr_combine_separation_primary_players.csv: one row for each primary included receiver.',
        '- figures/wr_combine_separation_scatterplots.png: all six primary scatterplots, colored by draft year.',
        '- figures/wr_combine_separation_correlations.png: 10-route versus 20-route interval comparison.','',
        'Methods references: [SciPy Spearman documentation](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.spearmanr.html)',
        'and [statsmodels multiple testing documentation](https://www.statsmodels.org/stable/generated/statsmodels.stats.multitest.multipletests.html).','',
        '```bash',
        f'.venv/bin/python old-research/exploratory_scripts/wr_combine_separation_correlations.py --combine-scores "{args.combine_scores}"',
        '```','']
    (ROOT/'figures/wr_combine_separation_correlations.md').write_text('\n'.join(lines))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--combine-scores',type=Path,required=True)
    parser.add_argument('--nfl-routes',type=Path,default=ACTIVE_DATA/'wr_breaking_route_metrics.csv')
    parser.add_argument('--bootstrap',type=int,default=5000)
    parser.add_argument('--permutations',type=int,default=99999)
    parser.add_argument('--seed',type=int,default=20271120)
    args=parser.parse_args()
    if args.bootstrap<1000 or args.permutations<9999:
        parser.error('Use at least 1,000 bootstrap and 9,999 permutation resamples')
    combine=pd.read_csv(args.combine_scores)
    if not np.isfinite(combine[SCORES]).all().all() or not combine[SCORES].ge(0).all().all() or not combine[SCORES].le(100).all().all():
        raise ValueError('Expected six finite percentile scores in [0,100]')
    routes=pd.read_csv(args.nfl_routes,low_memory=False)
    tables=[]
    for scope in SCOPES:
        table,_=aggregate_players(combine,routes,scope)
        tables.append(table)
    players=pd.concat(tables,ignore_index=True)
    results=run_tests(players,args)
    out=ROOT/'data'
    results.to_csv(out/'wr_combine_separation_results.csv',index=False)
    players.to_csv(out/'wr_combine_separation_players.csv',index=False)
    players.loc[players.analysis_scope.eq('all_available') & players.eligible_10].to_csv(
        out/'wr_combine_separation_primary_players.csv',index=False)
    write_report(players,results,args)
    figures(players,results)
    print('\nPRIMARY RESULTS\n'+results.loc[results.analysis_role.eq('primary'),
        ['score','n_players','n_separation_routes','spearman_rho','ci95_low','ci95_high',
         'permutation_p_two_sided','p_fdr_bh_6_separation_tests','p_fdr_bh_12_planned_tests_conservative']].to_string(index=False),flush=True)


if __name__=='__main__':
    main()
