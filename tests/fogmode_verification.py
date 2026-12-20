#!/usr/bin/env python3
"""FogMode end-to-end verifier. Stdlib only; no journey deletion."""
import argparse, json, random, string, sys, urllib.request, urllib.error
from datetime import date, timedelta, datetime
from pathlib import Path

class Test:
    def __init__(self, base):
        self.base=base.rstrip('/'); self.checks=[]; self.jid=None
        self.day=(date.today()+timedelta(days=2)).isoformat()
        self.first=str(random.randint(70000,72999)); self.conn=str(random.randint(73000,75999))
    def req(self, method, path, body=None, expected=(200,201)):
        data=None if body is None else json.dumps(body).encode()
        r=urllib.request.Request(self.base+path,data=data,method=method,headers={'Content-Type':'application/json','Accept':'application/json'})
        try:
            with urllib.request.urlopen(r,timeout=15) as x: code=x.status; raw=x.read().decode()
        except urllib.error.HTTPError as e: code=e.code; raw=e.read().decode()
        try: obj=json.loads(raw) if raw else {}
        except: obj={'raw':raw[:1000]}
        if code not in expected: raise RuntimeError(f'{method} {path}: HTTP {code}: {obj}')
        return obj
    def get(self,o,*keys):
        for k in keys:
            v=o
            try:
                for p in k.split('.'): v=v[p]
                if v is not None:return v
            except: pass
        return None
    def add(self,name,ok,detail,warning=False):
        self.checks.append({'check':name,'result':'PASS' if ok else ('WARN' if warning else 'FAIL'),'detail':str(detail)[:1400]})
    def run(self):
        self.add('API health',True,self.req('GET','/'))
        journey={'journey_date':self.day,'first_train':{'train_number':self.first,'name':'FogMode isolated first','scheduled_arrival':'10:00','delay_minutes':0},'connecting_train':{'train_number':self.conn,'name':'FogMode isolated connection','scheduled_departure':'11:00','delay_minutes':0},'transfer_minutes':20,'uncertainty_minutes':5}
        c=self.req('POST','/check-connection',journey); s=self.get(c,'status','connection_status','result.status')
        self.add('Baseline connection check',s in ('safe','at_risk','likely_missed'),{'status':s,'response':c})
        made=self.req('POST','/journeys/monitor',journey); self.jid=self.get(made,'journey_id','id','journey.id')
        self.add('Create monitored journey',bool(self.jid),made)
        if not self.jid: raise RuntimeError('Monitor endpoint returned no journey_id; stopping to avoid unsafe follow-up calls.')
        j=self.jid
        st=self.req('GET',f'/journeys/{j}/status'); hist=self.get(st,'history') or []
        ev=self.req('GET',f'/journeys/{j}/events'); events=self.get(ev,'events','items') or (ev if isinstance(ev,list) else [])
        initial=any(self.get(x,'event_type','type') in ('initial_assessment','initial_check') for x in events if isinstance(x,dict))
        status=self.get(st,'status','latest_status')
        self.add('Immediate initial assessment',status in ('safe','at_risk','likely_missed'),{'status':status,'history_count':len(hist)})
        self.add('Initial history and event',len(hist)>0 and initial,{'history_count':len(hist),'initial_event':initial,'events':events})
        candidates=[{'train_number':str(int(self.conn)+101+i),'name':f'Alternative {i+1}','scheduled_departure':t,'delay_minutes':0} for i,t in enumerate(('10:30','11:30','12:00'))]
        saved=self.req('POST',f'/journeys/{j}/alternatives',{'candidates':candidates})
        alts=self.req('GET',f'/journeys/{j}/alternatives'); rows=self.get(alts,'alternatives','candidates','ranked_alternatives') or []
        labels=[self.get(x,'recommendation','action') for x in rows if isinstance(x,dict)]
        self.add('Alternatives saved and ranked',len(rows)>0,{'save':saved,'count':len(rows),'labels':labels})
        self.add('recommend/warn/reject labels',{'recommend','warn','reject'}.issubset(set(labels)),labels,warning=True)
        upd={'journey_date':self.day,'train_type':'first','estimated_time':'11:15','delay_minutes':75}
        ur=self.req('PATCH',f'/trains/{self.first}/update',upd); after=self.req('GET',f'/journeys/{j}/status'); ds=self.get(after,'status','latest_status')
        self.add('First-train delay recalculates risk',ds=='likely_missed',{'status':ds,'update':ur,'status_response':after})
        ns=self.req('GET',f'/notifications?journey_id={j}&unread_only=false'); nr=self.get(ns,'notifications','items') or (ns if isinstance(ns,list) else [])
        ids=[self.get(n,'notification_id','id') for n in nr if isinstance(n,dict)]; ids=[x for x in ids if x]
        self.add('Disruption notification generated',bool(ids),ns)
        if ids:
            rr=self.req('POST',f'/notifications/{ids[0]}/read',{}); self.add('Notification mark-read',bool(rr),rr)
        else:self.add('Notification mark-read',False,'Skipped: no notification ID.',True)
        stop=self.req('POST',f'/journeys/{j}/stop',{}); self.add('Stop monitoring',bool(stop),stop)
        resume=self.req('POST',f'/journeys/{j}/resume',{}); self.add('Resume monitoring',bool(resume),resume)
        cu={'journey_date':self.day,'train_type':'connecting','estimated_time':'12:00','delay_minutes':60}
        cr=self.req('PATCH',f'/trains/{self.conn}/update',cu); cs=self.req('GET',f'/journeys/{j}/status'); cstat=self.get(cs,'status','latest_status')
        self.add('Connecting-train update recalculates',cstat in ('safe','at_risk','likely_missed'),{'status':cstat,'update':cr})
        final_events=self.req('GET',f'/journeys/{j}/events'); detail=self.req('GET',f'/journeys/{j}')
        self.add('Event timeline retrieval',bool(final_events),final_events); self.add('Journey detail retrieval',bool(detail),detail)
        end=self.req('POST',f'/journeys/{j}/stop',{}); self.add('Leave test journey stopped',bool(end),end,True)
    def report(self):
        counts={k:sum(x['result']==k for x in self.checks) for k in ('PASS','FAIL','WARN')}
        todo=[]
        tasks={'Immediate initial assessment':'Run initial risk calculation when monitoring starts.','Initial history and event':'Persist initial history and initial_assessment event.','Alternatives saved and ranked':'Fix alternative saving/ranking.','recommend/warn/reject labels':'Expose consistent recommendation labels in API and UI.','First-train delay recalculates risk':'Fix first-train update propagation and risk calculation.','Disruption notification generated':'Fix risk-triggered notification creation/association.','Notification mark-read':'Complete notification read-state handling.','Stop monitoring':'Fix stop-monitoring lifecycle.','Resume monitoring':'Fix resume-monitoring lifecycle.','Connecting-train update recalculates':'Fix connecting-train update propagation.','Event timeline retrieval':'Fix event timeline retrieval.','Journey detail retrieval':'Fix journey detail retrieval.'}
        for x in self.checks:
            if x['result']!='PASS' and x['check'] in tasks: todo.append(tasks[x['check']])
        todo += ['Live railway data integration (this test uses user-provided updates).','Real seat availability and booking/rebooking (not validated by this API test).','Dashboard usability review using the actual frontend file or screenshot.']
        return {'generated_at':datetime.now().astimezone().isoformat(),'base_url':self.base,'journey_date':self.day,'test_journey_id':self.jid,'isolated_train_numbers':[self.first,self.conn],'summary':counts,'checks':self.checks,'remaining_updates':list(dict.fromkeys(todo))}

def main():
    p=argparse.ArgumentParser(); p.add_argument('--base-url',default='http://127.0.0.1:8000'); a=p.parse_args(); t=Test(a.base_url)
    try:t.run()
    except Exception as e:t.add('Test execution',False,repr(e))
    report=t.report(); tag=datetime.now().strftime('%Y%m%d_%H%M%S')
    jp=Path(f'fogmode_verification_{tag}.json'); mp=Path(f'fogmode_verification_{tag}.md')
    jp.write_text(json.dumps(report,indent=2),encoding='utf-8')
    lines=['# FogMode Verification Report','',f"Generated: {report['generated_at']}",f"API: {report['base_url']}",f"Test journey: {report['test_journey_id']}",f"Isolated train numbers: {', '.join(report['isolated_train_numbers'])}",f"Result: {report['summary']}",'','## Checks','']
    lines += [f"- **{x['result']}** — {x['check']}: {x['detail'][:450]}" for x in report['checks']]
    lines += ['','## Remaining updates','']+[f'{i}. {x}' for i,x in enumerate(report['remaining_updates'],1)]+['','Test journey retained for inspection; monitoring stopped. No journey deleted.']
    mp.write_text('\n'.join(lines),encoding='utf-8')
    print(json.dumps(report,indent=2)); print(f'\nSaved: {jp.resolve()}\nSaved: {mp.resolve()}')
    if report['summary']['FAIL']: sys.exit(1)
if __name__=='__main__':main()
