"""Pair planning derives state from effective decisions, including neither and revision."""
from copy import deepcopy
import fcntl
import hashlib
import json
import re
from ..checks.math import color
from ..language.tokens import DIMENSION
from ..storage import inside
from .dimensions import DEFAULTS,seeds,alternatives,distance,widest
from .sessions import folder,read,write,choices,effective,settled,new_id
from .candidates import materialize

PLANNING_REVISION = 2


def suggestions(state):
    """Use agreed suggestions only where the brief and supplied inputs leave a default."""
    from ..kinbase import machine_statement
    resources=state['resources'];options={}
    for fact in resources.get('kinbase',{}).get('facts',[]):
        if (fact.get('kind')!='standards' or fact.get('state')!='current'
                or fact.get('trusted') is not True or fact.get('fixed')):continue
        current=fact.get('current')
        if (not isinstance(current,dict) or current.get('standing') not in ('present','prevalent')
                or not fact.get('scope') or current.get('scope')!=fact['scope']):continue
        parsed=machine_statement(current.get('statement'))
        if parsed is None:continue
        for d,value in parsed['dimensions'].items():
            if state['seeds'][d]==DEFAULTS[d]:options.setdefault(d,set()).add(value)
    result={d:next(iter(values)) for d,values in options.items() if len(values)==1}
    # A supplied colour or a blend of brief hues (e.g. blue and teal) can
    # coincide with a default. Preserve that direction just as start() does.
    if 'hue-family' in result or 'saturation' in result:
        if any((rgba:=color(raw)) and max(rgba[:3])-min(rgba[:3])>.1 for raw in resources.get('colors',[])):
            result.pop('hue-family',None)
            result.pop('saturation',None)
    if 'hue-family' in result:
        briefs=[state['brief'],*(item['text'] for item in resources.get('briefs',[]))]
        words={word for brief in briefs for word in re.findall(r'[a-z]+',brief.lower())}
        if any(seeds(word)['hue-family']!=DEFAULTS['hue-family'] for word in words):del result['hue-family']
    # Theory formats radius and tracking with :g. Tiny seeds or alternatives
    # can produce exponents, which the dimension token grammar rejects.
    for d,scale in (('shape',1),('formality',.6)):
        if d not in result:continue
        samples=[result[d],*alternatives(d,result[d])]
        if not all(DIMENSION.fullmatch(f'{v*scale:g}px') for v in samples):del result[d]
    return result


def starting_values(state,preferences):
    values={**state['seeds'],**suggestions(state),**state['interview']}
    for item in state['moodboard']:
        if item['pinned'] and not item['removed']:values.update(item.get('values',{}))
    values.update({d:v['value'] for d,v in preferences['settled'].items()})
    return values


def baseline(workspace,session):
    return starting_values(read(workspace,session),settled(workspace,session))


def rejected(state,log,d):
    return [(state['pairs'][c['pair']]['a']['values'][d],state['pairs'][c['pair']]['b']['values'][d])
            for c in log if c['choice']=='neither' and d in c['dimensions']]


def variation(d,a,b):
    return {'distance':distance(d,a,b),'widest':widest(d,a,b)}


def offered_variation(offered,dimension):
    if offered.get('planning_revision')==PLANNING_REVISION:
        return offered['variation'][dimension]
    # Older sessions used category exploration rather than distance to name
    # their limit. Upgrade that interpretation without rewriting choice history.
    return variation(dimension,offered['a']['values'][dimension],offered['b']['values'][dimension])


def at_limit(state,log,dimension):
    return any(c['choice']=='neither' and dimension in c['dimensions']
               and offered_variation(state['pairs'][c['pair']],dimension)['widest']
               for c in log)


def pair(library,workspace,session):
    read(workspace,session)  # Validate the session before creating its lock file.
    # A pending pair must not be retired while choose() is recording its answer.
    with inside(folder(workspace,session),'choices.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        log=effective(choices(workspace,session));answered={c['pair'] for c in log}
        while True:
            state=read(workspace,session)
            result=plan_pair(library,workspace,state,log,answered,settled(workspace,session))
            if result.get('done') or result['pair'] in state['pairs']:return result
            # Interview answers and pins can change while the previews render.
            if read(workspace,session)==state:break
        state['pairs']={key:p for key,p in state['pairs'].items() if key in answered}
        state['pairs'][result['pair']]=result;write(workspace,state)
        return result


def plan_pair(library,workspace,state,log,answered,preferences):
    if len(answered)>=state['settings']['round_cap'] or not preferences['unsettled']:return {'done':True}
    remaining=[d for d in preferences['unsettled'] if not at_limit(state,log,d)]
    retry=[]
    if log and log[-1]['choice']=='neither':
        retry=[d for d in log[-1]['dimensions'] if d in remaining]
    dims=retry or remaining[:2]
    if not dims:return {'done':True}
    values=starting_values(state,preferences);a=deepcopy(values);b=deepcopy(values)
    for d in dims:a[d],b[d]=alternatives(d,values[d],rejected(state,log,d))
    # Reuse only an offer that still reflects all the current preferences.
    basis=[c['id'] for c in log]
    standards_basis=hashlib.sha256(json.dumps(state['resources'].get('kinbase',{}),sort_keys=True).encode()).hexdigest()
    for key,p in reversed(state['pairs'].items()):
        if (key not in answered and p.get('basis')==basis and p.get('planning_revision')==PLANNING_REVISION
                and p.get('standards_basis')==standards_basis and p['dimensions']==dims
                and p['a']['values']==a and p['b']['values']==b):return p
    return {'pair':new_id('pair'),'round':len(answered)+1,'dimensions':dims,
            'basis':basis,'planning_revision':PLANNING_REVISION,'standards_basis':standards_basis,
            'variation':{d:variation(d,a[d],b[d]) for d in dims},
            'exhausted':[d for d in preferences['unsettled'] if at_limit(state,log,d)],
            'a':materialize(library,workspace,state,a),'b':materialize(library,workspace,state,b)}
