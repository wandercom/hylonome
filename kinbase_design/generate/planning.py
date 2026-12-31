"""Pair planning derives state from effective decisions, including neither and revision."""
import hashlib
import json
from ..language.tokens import DIMENSION
from .dimensions import alternatives,directions,distance,widest
from .sessions import locked,preferences,new_id
from .candidates import materialize

PLANNING_REVISION = 3


def suggestions(snapshot):
    from ..kinbase import machine_statement
    proposed={}
    for fact in snapshot.get('facts',[]):
        current=fact.get('current')
        if (fact.get('kind')!='standards' or fact.get('trusted') is not True or fact.get('state')!='current'
                or not isinstance(current,dict) or not fact.get('scope') or current.get('scope')!=fact['scope']
                or current.get('standing') not in ('prevalent','present')):continue
        parsed=machine_statement(current.get('statement'))
        if parsed is None:continue
        for d,value in parsed['dimensions'].items():proposed.setdefault(d,set()).add(value)
    # A disagreement excludes only that dimension, regardless of fact order.
    return {d:next(iter(values)) for d,values in proposed.items() if len(values)==1}


def starting_values(state,settled,priors=None):
    values=dict(state['seeds'])
    if priors:
        explicit=directions(state['brief'],state['resources'])
        values.update({d:v for d,v in priors.items() if d not in explicit})
    values.update(state['interview'])
    for item in state['moodboard']:
        if item['pinned'] and not item['removed']:values.update(item.get('values',{}))
    values.update({d:v['value'] for d,v in settled.items()})
    return values


def baseline(workspace,session):
    with locked(workspace,session) as (state,log,_):
        return starting_values(state,preferences(state,log)['settled'])


def rejected(state,log,d):
    return [(state['pairs'][c['pair']]['a']['values'][d],state['pairs'][c['pair']]['b']['values'][d])
            for c in log if c['choice']=='neither' and d in c['dimensions']]


def variation(d,a,b):
    return {'distance':distance(d,a,b),'widest':widest(d,a,b)}


def offered_variation(offered,dimension):
    if offered.get('planning_revision')==PLANNING_REVISION:
        return offered['variation'][dimension]
    # The earliest sessions used category exploration rather than distance to name
    # their limit. Upgrade that interpretation without rewriting choice history.
    return variation(dimension,offered['a']['values'][dimension],offered['b']['values'][dimension])


def at_limit(state,log,dimension):
    return any(c['choice']=='neither' and dimension in c['dimensions']
               and offered_variation(state['pairs'][c['pair']],dimension)['widest']
               for c in log)


def plan(state,log):
    """Describe the next offer without rendering or modifying the session."""
    answered={c['pair'] for c in log}
    if len(answered)>=state['settings']['round_cap']:return None
    prefs=preferences(state,log)
    remaining=[d for d in prefs['unsettled'] if not at_limit(state,log,d)]
    retry=[]
    if log and log[-1]['choice']=='neither':
        retry=[d for d in log[-1]['dimensions'] if d in remaining]
    dims=retry or remaining[:2]
    if not dims:return None
    snapshot=state['resources'].get('kinbase',{})
    priors=suggestions(snapshot)
    # theory.language formats radius and tracking with :g. Ignore a suggestion
    # if either candidate would have an invalid exponent-form pixel token.
    for d,scale in (('shape',1),('formality',.6)):
        if d not in priors:continue
        samples=alternatives(d,priors[d],rejected(state,log,d)) if d in dims else [priors[d]]
        if any(not DIMENSION.fullmatch(f'{v*scale:g}px') for v in samples):del priors[d]
    return {'round':len(answered)+1,'dimensions':dims,'basis':[c['id'] for c in log],
            'planning_revision':PLANNING_REVISION,
            'standards_basis':hashlib.sha256(json.dumps(snapshot,sort_keys=True).encode()).hexdigest(),
            'starting_values':starting_values(state,prefs['settled'],priors),
            'exhausted':[d for d in prefs['unsettled'] if d not in remaining]}


def matches(offered,planned):
    return planned is not None and all(offered.get(key)==value for key,value in planned.items())


def pair(library,workspace,session):
    with locked(workspace,session) as (state,log,save):
        planned=plan(state,log)
        if planned is None:return {'done':True}
        answered={c['pair'] for c in log}
        for key,offered in reversed(state['pairs'].items()):
            if key not in answered and matches(offered,planned):return offered
        values=planned['starting_values'];dims=planned['dimensions']
        a=dict(values);b=dict(values)
        for d in dims:a[d],b[d]=alternatives(d,values[d],rejected(state,log,d))
        result={'pair':new_id('pair'),**planned,'variation':{d:variation(d,a[d],b[d]) for d in dims},
                'a':materialize(library,workspace,state,a),'b':materialize(library,workspace,state,b)}
        state['pairs'][result['pair']]=result;save()
        return result
