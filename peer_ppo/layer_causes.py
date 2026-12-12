from layer_report import xs,avg,Counter
for n in [20,50]:
    moves=[]
    for x in xs:
        if x['n']!=n: continue
        b=cur=x['rows'][0]['candidate']
        for r in x['rows'][1:]:
            c=r['candidate']
            moves.append((r['action'].split('+')[1],c['trucks']-cur['trucks'],c['drones']-cur['drones'],c['trucks']-b['trucks'],c['drones']-b['drones'],r['accepted'],r['df'],r['dd'],c['waiting_cost'],r['action'].split('+')[0],r['removed']))
            if r['accepted']:cur=c
        if x['result']['final']['objective']<b['objective']-1e-7:
            print('win',n,x['p'],x['seed'],[(r['iteration'],round(r['best_feasible_objective'],5)) for i,r in enumerate(x['rows'][1:]) if r['best_feasible_objective']<x['rows'][i].get('best_feasible_objective',b['objective'])-1e-7])
    if not moves:continue
    print('scale',n,'extra vehicles',sum(m[3]>0 for m in moves),sum(m[4]>0 for m in moves),'mean deltas',*[avg(m[i] for m in moves) for i in (6,7,8)])
    for op in ['greedy','drone_first','regret2','local_greedy']:
        g=[m for m in moves if m[0]==op]
        if g:print(op,'van +, -, drone +, -, accepted extra van',*[sum(m[i]*s>0 for m in g) for i in (1,2) for s in (1,-1)],sum(m[1]>0 and m[5] for m in g))
    print('removed',[(op,avg(m[-1] for m in moves if m[-2]==op)) for op in sorted(set(m[-2] for m in moves))])
