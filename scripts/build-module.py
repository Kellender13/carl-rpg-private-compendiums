import json, pathlib, re, shutil, hashlib, html

ROOT = pathlib.Path(__file__).resolve().parents[1]
SOURCE = ROOT.parent / 'v1.5.7-audit'
OUT = ROOT / 'packs'
MODULE_ID = 'carl-rpg-private-compendiums'
OUT.mkdir(parents=True, exist_ok=True)

def read_pack(name):
    p = SOURCE / 'packs' / f'{name}.db'
    if not p.exists(): return []
    out=[]
    for line in p.read_text(encoding='utf-8-sig').splitlines():
        if line.strip():
            try: out.append(json.loads(line))
            except Exception as e: raise ValueError(f'{p.name}: {e}')
    return out

def badge_grade(d):
    raw = str(d.get('flags',{}).get('dcc-private-compendiums',{}).get('lootTier','')).lower()
    if raw in {'bronze','silver','gold','platinum','legendary','celestial'}: return raw
    s = d.get('system',{})
    raw = str(s.get('grade') or s.get('tier') or 'bronze').lower()
    for g in ['celestial','legendary','platinum','gold','silver','bronze']:
        if g in raw: return g
    return 'bronze'

def image_path(img):
    if not img: return 'icons/svg/mystery-man.svg'
    return img.replace('modules/dcc-private-compendiums/', f'modules/{MODULE_ID}/')

def damage_type(value):
    raw=str(value or '').strip().lower()
    return {'electricity':'electric','lightning':'electric','cold':'ice','frost':'ice','radiant':'holy','holy':'holy','necrotic':'necrotic','physical':'bludgeoning','fire':'fire','acid':'acid','force':'force','sonic':'sonic','psychic':'psychic','poison':'poison','piercing':'piercing','slashing':'slashing','bludgeoning':'bludgeoning'}.get(raw,'')

def base_item(d, typ):
    old=d.get('system',{}); description=old.get('description','') or old.get('effectDescription','')
    if old.get('description') and old.get('effectDescription'):
        description += '<hr><p><strong>Effect</strong></p>'+str(old['effectDescription'])
    if old.get('notes'): description += '<hr><p><strong>Source notes</strong></p>'+str(old['notes'])
    if old.get('modifiers'):
        bits=[]
        for m in old.get('modifiers',[]):
            if isinstance(m,dict) and m.get('target') and m.get('value') is not None:
                bits.append(f"{m['value']} {m['target']}")
        if bits: description += '<hr><p><strong>Mechanical bonuses</strong>: '+html.escape('; '.join(bits))+'</p>'
    sys={'description':description, 'changes':[]}
    flags={'carl-rpg-private-compendiums': {'sourcePack':d.get('_sourcePack',''), 'sourceType':d.get('type',''), 'sourceSystem':old}}
    flags['dcc-source'] = d.get('flags',{})
    if typ == 'achievement':
        grade=badge_grade(d)
        reward=str(old.get('reward','') or '')
        hasbox=bool(old.get('contents')) or bool(re.search(r'\b(box|lootbox|loot box)\b',reward,re.I))
        return {'_id':d['_id'],'name':d.get('name','Achievement'),'type':'achievement','img':f'systems/carl-rpg/assets/achievements/{grade}-achievement.svg','system':{'description':description,'reward':reward,'grade':grade,'lootBox':hasbox,'category':str(old.get('category') or d.get('flags',{}).get('dcc-private-compendiums',{}).get('category') or 'General'),'awardedFloor':None,'seen':True,'rewarded':False},'effects':[],'flags':flags,'sort':d.get('sort',0),'ownership':d.get('ownership',{'default':0})}
    if typ=='skill':
        stat=str(old.get('stat') or old.get('governingStat') or 'dexterity').lower()
        stat={'strength':'str','dexterity':'dex','constitution':'con','intelligence':'int','charisma':'cha'}.get(stat,stat)
        cat='attack' if old.get('isAttack') or old.get('attackType') else 'utility'
        return {'_id':d['_id'],'name':d.get('name','Skill'),'type':'skill','img':image_path(d.get('img')),'system':{'description':description,'changes':[],'governingStat':stat,'rank':int(old.get('rank',0) or 0),'marked':False,'isPassive':False,'advancementGate':'normal','category':cat,'attackType':'melee' if cat=='attack' else '', 'range':str(old.get('range','') or ''),'areaOverride':'','isHandToHand':False,'noWeapon':False,'noDamageEffects':False,'commandsPets':d.get('name','').casefold()=='animal handling','mounted':False,'aiFavor':0,'cooldown':str(old.get('cooldown','') or ''),'limitations':str(old.get('limitations','') or ''),'damageEffectsExpanded':False,'detailsExpanded':False},'effects':[],'flags':flags,'sort':d.get('sort',0),'ownership':d.get('ownership',{'default':0})}
    if typ=='spell':
        return {'_id':d['_id'],'name':d.get('name','Spell'),'type':'spell','img':image_path(d.get('img')),'system':{'description':description,'changes':[],'governingStat':'int','rank':int(old.get('rank',0) or 0),'marked':False,'isPassive':False,'advancementGate':'normal','manaCost':int(old.get('manaCost',1) or 1),'range':str(old.get('range','') or ''),'areaOverride':'','duration':str(old.get('duration','') or ''),'cooldown':str(old.get('cooldown','') or ''),'aiFavor':0,'castingKeywords':[],'favoredClasses':[],'manaCostVariants':[],'isMagicDamage':True,'isToggled':False,'active':False,'detailsExpanded':False,'damageEffectsExpanded':False},'effects':[],'flags':flags,'sort':d.get('sort',0),'ownership':d.get('ownership',{'default':0})}
    if typ=='class':
        return {'_id':d['_id'],'name':d.get('name','Class'),'type':'class','img':image_path(d.get('img')),'system':{'description':description,'changes':[],'classTypes':[],'prerequisites':'','isEarthBased':False,'skillChoiceGrants':[]},'effects':[],'flags':flags,'sort':d.get('sort',0),'ownership':d.get('ownership',{'default':0})}
    if typ=='race':
        return {'_id':d['_id'],'name':d.get('name','Race'),'type':'race','img':image_path(d.get('img')),'system':{'description':description,'changes':[],'isEarthBased':False,'isAlien':False,'size':'','prerequisites':'','skillChoiceGrants':[]},'effects':[],'flags':flags,'sort':d.get('sort',0),'ownership':d.get('ownership',{'default':0})}
    # Gear, weapons, armor, supplies, potions, scrolls, and other entries all use Carl-RPG's Item sheet.
    lower=d.get('name','').lower()
    ckind='potion' if any(x in lower for x in ['potion','draught','elixir']) else ('scroll' if 'scroll' in lower else ('other' if any(x in lower for x in ['bandage','tonic']) else ''))
    slots=old.get('slots',[]) if isinstance(old.get('slots'),list) else []
    if not slots:
        slot=str(old.get('slot','') or '')
        slotmap={'rightHand':'held','leftHand':'held','held':'held','head':'head','legs':'legs','feet':'feet','torso':'torso','arms':'arms','accessory':'accessory','body':'torso'}
        if slot=='any': slots=['head','torso','arms','held','gloves','legs','feet','accessory','tattoo']
        elif slot in slotmap: slots=[slotmap[slot]]
        elif slot=='worn':
            slots=['head' if 'hat' in lower or 'helmet' in lower else 'torso']
        elif slot=='pack': slots=[]
    valid={'head','torso','arms','held','gloves','legs','feet','accessory','tattoo'}
    slots=[x for x in slots if x in valid]
    return {'_id':d['_id'],'name':d.get('name','Item'),'type':'item','img':image_path(d.get('img')),'system':{'description':description,'changes':[],'quantity':int(old.get('quantity',1) or 1),'equipped':False,'weaponSkill':str(old.get('weaponSkill','') or ''),'slots':slots,'twoHanded':bool(old.get('twoHanded',False)),'accessoryKind':'','targetEffects':[],'armorPiercing':bool(old.get('armorPiercing',False)),'antiPiercing':bool(old.get('antiPiercing',False)),'shield':bool(old.get('shield',False)),'shieldDamage':0,'light':{'bright':0,'dim':0},'cooldown':str(old.get('cooldown','') or ''),'consumable':{'kind':ckind,'heal':{'slots':None,'full':False,'mend':''},'mana':{'amount':None,'full':False},'cures':[],'permanent':{'kind':'','target':'','value':1},'buff':{'label':'','duration':0,'unit':'minutes','changes':[],'perRound':{'hb':None,'mana':None}},'spell':{'name':'','uuid':'','rank':None}},'inherentSpell':{'name':'','uuid':'','rank':None,'cooldown':''}},'effects':[],'flags':flags,'sort':d.get('sort',0),'ownership':d.get('ownership',{'default':0})}

def attack(a):
    s=a.get('system',{}); damage=str(s.get('damage','') or '')
    if not damage:
        die=str(s.get('die','') or ''); bonus=int(s.get('damageBonus',0) or 0); damage=die+(f'+{bonus}' if bonus>0 else (str(bonus) if bonus<0 else ''))
    return {'_id':a.get('_id','attack'),'name':a.get('name','Attack'),'type':'mobAttack','img':image_path(a.get('img')),'system':{'description':s.get('description',''),'toHit':str(s.get('toHit') or s.get('mobToHitBase') or ''),'damage':damage,'damageType':damage_type(s.get('damageType')),'range':str(s.get('range','') or ''),'cooldown':'','isArea':False,'splash':False,'areaOverride':'','armorPiercing':bool(s.get('armorPiercing',False)),'evadeMode':'','targetEffects':[],'skill':'','stat':'dex'},'effects':[],'flags':{'carl-rpg-private-compendiums':{'sourceSystem':s}}}

def mob(d):
    s=d.get('system',{}); stats={}
    for old,new in [('strength','str'),('dexterity','dex'),('constitution','con'),('intelligence','int'),('charisma','cha')]:
        val=s.get('stats',{}).get(old,{})
        if isinstance(val,dict): val=val.get('base',val.get('value',1))
        stats[new]={'value':max(1,int(val or 1)),'bonus':0,'effective':max(1,int(val or 1)),'mod':0,'label':''}
    size=s.get('size'); smap={'T':'1','Tiny':'1','S':'2','Small':'2','M':'3','Medium':'3','L':'4','Large':'4','H':'5','Huge':'5','G':'6','Gargantuan':'6'}
    try: size=int(size)
    except:
        match=re.search(r'\((\d+)\)',str(size))
        size=int(match.group(1)) if match else int(smap.get(str(size),3)) if str(size) in smap else 3
    attacks=[attack(a) for a in d.get('items',[]) if a.get('type') in {'attack','mobAttack'}]
    health=max(1,int(s.get('healthBar',10) or 10))
    desc=str(s.get('notes','') or '')
    return {'_id':d['_id'],'name':d.get('name','Mob'),'type':'mob','img':image_path(d.get('img')),'system':{'level':max(1,int(s.get('level',1) or 1)),'size':size,'creatureType':str(s.get('descriptors','') or ''),'mobTier':'','move':str(s.get('moveBase','') or ''),'isElite':False,'actionsPerRound':None,'attacks':[],'stats':stats,'conditions':[],'aiText':desc,'biography':desc,'hb':{'value':health,'max':health,'bonusMax':0,'effectiveMax':health,'slotValue':0},'shield':{'value':0,'effectiveMax':0,'slotValue':0},'dr':max(0,int(s.get('armor',0) or 0)),'resistances':{'acid':'none','bludgeoning':'none','electric':'none','fire':'none','force':'none','holy':'none','ice':'none','necrotic':'none','piercing':'none','poison':'none','psychic':'none','slashing':'none','sonic':'none'},'uiState':{'skillsExpanded':True,'spellsExpanded':True,'attacksExpanded':True,'raceExpanded':True,'classExpanded':True,'itemsLocked':True}},'items':attacks,'effects':[],'prototypeToken':d.get('prototypeToken',{'width':1,'height':1}),'flags':{'carl-rpg-private-compendiums':{'sourceSystem':s,'sourceFlags':d.get('flags',{})}},'sort':d.get('sort',0),'ownership':d.get('ownership',{'default':0})}

def loot_actor(d):
    s=d.get('system',{}); tier=badge_grade(d)
    description=str(s.get('description','') or '')
    return {'_id':d['_id'],'name':d.get('name','Loot Box'),'type':'lootBox','img':image_path(d.get('img')),'system':{'tier':tier,'theme':'','crawlers':1,'opened':True,'gold':0,'contentsTier':tier,'entries':[],'description':description},'items':[],'effects':[],'flags':{'carl-rpg-private-compendiums':{'sourceSystem':s,'contents':s.get('contents',[]),'sourceFlags':d.get('flags',{})}},'sort':d.get('sort',0),'ownership':d.get('ownership',{'default':0})}

# All item and actor packs in the source module. Reference-only roll tables are excluded.
packs=sorted((SOURCE/'packs').glob('*.db'))
groups={'achievements':[],'lootboxes':[],'mobs':[],'skills-spells':[],'classes-races':[],'gear-consumables':[]}
counts={'mobs':0,'attacks':0,'items':0,'achievements':0,'lootboxes':0}
for p in packs:
    if 'rolltable' in p.name or 'loot-tables' in p.name or 'loot-samples' in p.name or 'customization-backgrounds' in p.name: continue
    if p.name.endswith('_folders.json'): continue
    for d in read_pack(p.stem):
        d['_sourcePack']=p.stem
        typ=d.get('type','')
        if typ=='mob':
            groups['mobs'].append(mob(d)); counts['mobs']+=1; counts['attacks']+=len(groups['mobs'][-1].get('items',[]))
        elif typ=='lootBox':
            groups['lootboxes'].append(loot_actor(d)); counts['lootboxes']+=1
        elif typ=='achievement':
            groups['achievements'].append(base_item(d,'achievement')); counts['achievements']+=1
        elif typ in {'skill','spell'}:
            groups['skills-spells'].append(base_item(d,typ)); counts['items']+=1
        elif typ in {'class','race'}:
            groups['classes-races'].append(base_item(d,typ)); counts['items']+=1
        elif typ in {'weapon','armor','gear','supply','consumable','item','patch','attack','feature','damageEffect','box'}:
            groups['gear-consumables'].append(base_item(d,'item')); counts['items']+=1

for name,docs in groups.items():
    # prevent duplicate ids within a pack while keeping every distinct source record
    seen={}; fixed=[]
    for d in docs:
        i=d['_id']; seen[i]=seen.get(i,0)+1
        if seen[i]>1: d['_id']=hashlib.sha1((d.get('name','')+i+str(seen[i])).encode()).hexdigest()[:16]
        fixed.append(d)
    (OUT/f'{name}.db').write_text('\n'.join(json.dumps(d,ensure_ascii=False,separators=(',',':')) for d in fixed)+'\n',encoding='utf-8')
    print(name,len(fixed))
print('COUNTS',counts)
