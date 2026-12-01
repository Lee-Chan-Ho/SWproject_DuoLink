import json,shutil
import pytest
from pydantic import ValidationError
from app.services.scenario_loader import ScenarioRegistry,ScenarioConfigError,fingerprint
from app.schemas.final_state import PlayerProfile
from app.config import get_scenario_path

@pytest.mark.parametrize('case',['duplicate_event','missing_field','bad_character','bad_location','bad_prerequisite','cycle','range','bad_status','wrong_chapter','chapter_gap','ending_future','bad_cg','unknown_cg','wrong_outfit','policy_mix','missing_policy','low_rewards','future_fact','event_outcome_mix','remote_scene','disconnected_place'])
def test_bad_final_data_never_silently_corrected(tmp_path,case):
 root=tmp_path/'scenarios';shutil.copytree(get_scenario_path(),root);v=root/'duolink_final/1'
 def read(name):return json.loads((v/(name+'.json')).read_text(encoding='utf-8'))
 def put(name,data):(v/(name+'.json')).write_text(json.dumps(data,ensure_ascii=False),encoding='utf-8')
 events=read('events');policy=read('story_policy');m=[k for c in policy['chapters'] for k in c['main_events']]
 if case=='duplicate_event':events.append(events[0]);put('events',events)
 elif case=='missing_field':del events[0]['title'];put('events',events)
 elif case=='bad_character':events[0]['character_id']='not_registered';put('events',events)
 elif case=='bad_location':events[0]['allowed_locations']=['not_registered'];put('events',events)
 elif case=='bad_prerequisite':events[2]['prerequisites']=['not_registered'];put('events',events)
 elif case=='cycle':events[1]['prerequisites']=[m[2]];put('events',events)
 elif case=='range':policy['dating_threshold']=101;put('story_policy',policy)
 elif case=='bad_status':policy['events'][m[13]]['outcomes']['parted']['statuses']=['MAGIC'];put('story_policy',policy)
 elif case=='wrong_chapter':policy['events'][m[2]]['chapter']=6;put('story_policy',policy)
 elif case=='chapter_gap':policy['chapters'][1]['main_events']=[];put('story_policy',policy)
 elif case=='ending_future':ends=read('endings');ends[0]['conditions']['completed_events']=[m[17]];put('endings',ends)
 elif case=='bad_cg':policy['cgs']['cg_confession']['events']=['not_registered'];put('story_policy',policy)
 elif case=='unknown_cg':policy['cgs']['invented_cg']=policy['cgs']['cg_confession'];put('story_policy',policy)
 elif case=='wrong_outfit':policy['outfits'][0]='unapproved_costume';put('story_policy',policy)
 elif case=='policy_mix':(root/'director_demo/2/story_policy.json').write_text(json.dumps(policy),encoding='utf-8')
 elif case=='missing_policy':(v/'story_policy.json').unlink()
 elif case=='low_rewards':
  for eid in m[:7]:policy['events'][eid]['outcomes'][policy['events'][eid]['positive']]['reward']={'affection':0,'trust':0}
  put('story_policy',policy)
 elif case=='future_fact':policy['events'][m[0]]['outcomes']['good_impression']['require']=['future_agreed'];put('story_policy',policy)
 elif case=='event_outcome_mix':del policy['events'][m[0]]['outcomes']['ordinary_impression'];put('story_policy',policy)
 elif case=='remote_scene':policy['events']['sub_10_night_chat']['remote']=False;put('story_policy',policy)
 elif case=='disconnected_place':
  places=read('locations')
  for l in places:
   if l['location_id']=='loc_office':l['neighbors']=['loc_campus']
   else:l['neighbors']=[n for n in l['neighbors'] if n!='loc_office']
  next(l for l in places if l['location_id']=='loc_campus')['neighbors'].append('loc_office');put('locations',places)
 with pytest.raises(ScenarioConfigError):ScenarioRegistry(root)

def test_policy_participates_in_digest_but_old_three_are_identical(tmp_path):
 root=tmp_path/'scenarios';shutil.copytree(get_scenario_path(),root);r=ScenarioRegistry(root);old={(k,v):fingerprint(r.get(k,v)) for k,v in r._bundles if k!='duolink_final'}
 file=root/'duolink_final/1/story_policy.json';p=json.loads(file.read_text(encoding='utf-8'));p['category_quota_per_chapter']=3;file.write_text(json.dumps(p),encoding='utf-8');changed=ScenarioRegistry(root)
 assert fingerprint(changed.get('duolink_final'))!=fingerprint(r.get('duolink_final'))
 assert all(fingerprint(changed.get(*k))==digest for k,digest in old.items())
@pytest.mark.parametrize('fields',[{}, {'name':''},{'name':'x'*31},{'name':'민준','age':17},{'name':'민준','age':121},{'name':'민준','age':'23'},{'name':'민준','year':3},{'name':'민준','semester':1},{'name':'민준','gender':'guess'},{'name':'민준','major':'x'*101},{'name':'민준','introduction':'x'*501},{'name':'민준','unknown':'value'}])
def test_profile_rejects_bad_input(fields):
 with pytest.raises(ValidationError):PlayerProfile.model_validate(fields)

def test_default_profile_preserves_optional_and_no_invented_appearance():
 p=PlayerProfile(name='민준');assert p.age==23 and p.year==4 and p.semester==2 and p.gender=='undisclosed' and p.major is None and p.career_goal is None and p.introduction is None

@pytest.mark.parametrize('case',['declined_confession','wrong_ending_cg'])
def test_semantically_wrong_but_existing_cg_refs_rejected(tmp_path,case):
 root=tmp_path/'scenarios';shutil.copytree(get_scenario_path(),root);file=root/'duolink_final/1/story_policy.json';p=json.loads(file.read_text(encoding='utf-8'))
 if case=='declined_confession':p['cgs']['cg_confession']['outcomes']=['declined']
 else:p['cgs']['cg_happy_ending']['ending']='BAD'
 file.write_text(json.dumps(p),encoding='utf-8')
 with pytest.raises(ScenarioConfigError):ScenarioRegistry(root)
