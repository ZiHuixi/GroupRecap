"""Remove known identities from user-authored presentation text at export."""
from copy import deepcopy
import re
from ..ingest.privacy import build_alias_map


def redact_plan(plan, original, hidden):
    if not isinstance(plan, dict):
        return plan
    hide=set(hidden.get('privacy',{}).get('hide',[]))
    replacements={}
    if hide & {'uin','nickname'}:
        aliases=build_alias_map([{'key':r['pid'],'uin':r.get('address',''),'message_count':r.get('messages',0)} for r in original['roster']])
        for row in original['roster']:
            pseudo=aliases[row['pid']]
            if 'uin' in hide:
                for key in (row['pid'],row.get('address')):
                    if key: replacements.setdefault(key,pseudo)
            if 'nickname' in hide:
                for name in (row['name'],*row.get('aliases',[])):
                    if name:replacements.setdefault(name,pseudo)
    for field,key in [('group_name','name'),('group_id','id')]:
        if field in hide and original['group'].get(key):
            replacements[str(original['group'][key])]='本群' if key=='name' else ''
    pattern=re.compile('|'.join(re.escape(key) for key in sorted(replacements,key=len,reverse=True))) if replacements else None
    def walk(value,field=''):
        if isinstance(value,str):
            if field in {'title','subtitle','edition','text','story','intro','outro','caption','label','description','content','name'} and pattern:
                return pattern.sub(lambda match:replacements[match.group()],value)
            if field in {'drop','keys','member','person','pid'}:
                return replacements.get(value,value)
            return value
        if isinstance(value,list):return [walk(v,field) for v in value]
        if isinstance(value,dict):return {replacements.get(k,k) if field=='_aiCopy' else k:walk(v, 'drop' if field == 'inputDrops' else k) for k,v in value.items()}
        return value
    return walk(deepcopy(plan))
