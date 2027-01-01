"""Pair planning derives state from effective decisions, including neither and revision."""
from decimal import Decimal
import hashlib
import json
from . import candidates
from .dimensions import alternatives,directions,distance,widest
from .sessions import effective,locked,preferences,new_id

PLANNING_REVISION = 3


class _PixelValue(float):
    """Preserve theory's :g precision while spelling small pixel values as decimals."""
    def __format__(self,spec):
        text=super().__format__(spec)
        return format(Decimal(text),'f') if spec=='g' and 'e' in text else text

    def __mul__(self,factor):
        # Formality is scaled to letter spacing before formatting.
        return _PixelValue(float(self)*factor)


def render_values(values):
    return {d:_PixelValue(v) if d in ('shape','formality') and type(v) is float else v
            for d,v in values.items()}


def materialize(library,workspace,state,values):
    candidate=candidates.materialize(library,workspace,state,render_values(values))
    # The rendering type stays private: stored and returned values are ordinary floats.
    for d,v in candidate['values'].items():
        if isinstance(v,_PixelValue):candidate['values'][d]=float(v)
    return candidate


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
    return {'round':len(answered)+1,'dimensions':dims,'basis':[c['id'] for c in log],
            'planning_revision':PLANNING_REVISION,
            'standards_basis':hashlib.sha256(json.dumps(snapshot,sort_keys=True).encode()).hexdigest(),
            'starting_values':starting_values(state,prefs['settled'],priors),
            'exhausted':[d for d in prefs['unsettled'] if d not in remaining]}


def matches(offered,planned):
    return planned is not None and all(offered.get(key)==value for key,value in planned.items())


def pair(library,workspace,session):
    with locked(workspace,session,full_history=True) as (state,history,save):
        log=effective(history)
        planned=plan(state,log)
        # Keep every historical pair and at most one current unanswered offer.
        referenced={c['pair'] for c in history}
        current=None;stale=[]
        for key,offered in reversed(state['pairs'].items()):
            if key in referenced:continue
            if current is None and matches(offered,planned):current=offered
            else:stale.append(key)
        for key in stale:del state['pairs'][key]
        if current is not None or planned is None:
            if stale:save()
            return current or {'done':True}
        values=planned['starting_values'];dims=planned['dimensions']
        a=dict(values);b=dict(values)
        for d in dims:a[d],b[d]=alternatives(d,values[d],rejected(state,log,d))
        result={'pair':new_id('pair'),**planned,'variation':{d:variation(d,a[d],b[d]) for d in dims},
                'a':materialize(library,workspace,state,a),'b':materialize(library,workspace,state,b)}
        state['pairs'][result['pair']]=result;save()
        return result
